"""Rules and transactions of the collection (ADR 0006)."""

from collections import Counter
from dataclasses import dataclass
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Count

from catalog.services import missing_cards
from collection.models import Copy, Import, Location

# The import asks for confirmation when this share of the file is already owned (ADR 0011).
_OVERLAP_WARNING = 0.5


@dataclass(frozen=True)
class ImportRow:
    """Identical copies in one location, as read from an export."""

    line: int
    name: str  # only to report problems: the card comes from the catalog
    scryfall_id: UUID
    finish: str
    language: str
    condition: str
    location: str
    quantity: int


@dataclass(frozen=True)
class ImportResult:
    copies: int
    new_locations: list[str]


class UnknownCards(Exception):
    def __init__(self, rows: list[ImportRow]) -> None:
        super().__init__(f"{len(rows)} rows have cards that are not in the catalog")
        self.rows = rows


class ConfirmationRequired(Exception):
    def __init__(
        self, *, imports_before: int, last_import: Import | None, owned: int, total: int
    ) -> None:
        super().__init__("The import needs confirmation")
        self.imports_before = imports_before  # earlier imports of this same file
        self.already_imported = imports_before > 0
        self.last_import = last_import  # of this same file
        self.owned = owned  # copies of the file that match copies already in the collection
        self.total = total


def import_copies(
    rows: list[ImportRow],
    *,
    file_name: str,
    sha256: str,
    confirmed: bool = False,
    imports_before: int | None = None,
) -> ImportResult:
    """Add one copy per unit of every row, all or nothing. It never changes existing copies."""
    total = sum(row.quantity for row in rows)
    with transaction.atomic():
        # One import at a time, so that a double click cannot add a file twice. Reads go on.
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE collection_import IN SHARE ROW EXCLUSIVE MODE")

        missing = missing_cards(row.scryfall_id for row in rows)
        if missing:
            raise UnknownCards([row for row in rows if row.scryfall_id in missing])

        previous = Import.objects.filter(sha256=sha256).count()
        # A confirmation is used up once the file is imported, so sending it twice adds it once.
        used_up = imports_before is not None and imports_before != previous
        if not confirmed or used_up:
            owned = _count_owned(rows)
            if previous or owned >= total * _OVERLAP_WARNING:
                raise ConfirmationRequired(
                    imports_before=previous,
                    last_import=Import.objects.filter(sha256=sha256).order_by("-id").first(),
                    owned=owned,
                    total=total,
                )

        names = list(dict.fromkeys(row.location for row in rows))
        locations = {
            location.name: location for location in Location.objects.filter(name__in=names)
        }
        new_names = [name for name in names if name not in locations]
        for location in Location.objects.bulk_create(Location(name=name) for name in new_names):
            locations[location.name] = location

        origin = Import.objects.create(file_name=file_name, sha256=sha256, copy_count=total)
        Copy.objects.bulk_create(
            Copy(
                card_id=row.scryfall_id,
                location=locations[row.location],
                finish=row.finish,
                language=row.language,
                condition=row.condition,
                origin=origin,
            )
            for row in rows
            for _ in range(row.quantity)
        )
    return ImportResult(copies=total, new_locations=new_names)


def _count_owned(rows: list[ImportRow]) -> int:
    """How many copies of the file match copies that are already owned.

    Copies match on card, finish, language and condition, whatever their location. Each owned copy
    matches at most one copy of the file: with 1 owned and 4 in the file, the answer is 1.
    """
    in_file: Counter[tuple[UUID, str, str, str]] = Counter()
    for row in rows:
        in_file[(row.scryfall_id, row.finish, row.language, row.condition)] += row.quantity

    card_ids = [row.scryfall_id for row in rows]
    groups = (
        Copy.objects.filter(card_id__in=card_ids)
        .values_list("card", "finish", "language", "condition")
        .annotate(total=Count("id"))
    )
    owned = 0
    for card_id, finish, language, condition, total in groups:
        key = (card_id, finish, language, condition)
        owned += min(in_file[key], total)
    return owned
