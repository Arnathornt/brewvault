"""Rules and transactions of the collection (ADR 0006)."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from django.contrib.postgres.aggregates import ArrayAgg
from django.db import connection, transaction
from django.db.models import (
    BooleanField,
    Case,
    Count,
    Exists,
    ExpressionWrapper,
    F,
    Max,
    OuterRef,
    Q,
    QuerySet,
    When,
)
from django.db.models.functions import Collate
from django.utils import timezone

from catalog.services import (
    CardPrices,
    current_prices,
    find_card,
    last_load_at,
    missing_cards,
    tags_of_cards,
)
from collection.filters import PRICE_COLUMNS, Condition, to_q
from collection.models import (
    Addition,
    Copy,
    Finish,
    Import,
    Location,
    MovedCopy,
    Movement,
    PriceSnapshot,
    Removal,
    RemovalReason,
)

# The import asks for confirmation when this share of the file is already owned (ADR 0011).
_OVERLAP_WARNING = 0.5
# A snapshot of prices loaded longer ago than this is refused (ADR 0018).
_MAX_PRICE_AGE = timedelta(hours=24)
# Copies added by hand in one action.
MAX_QUANTITY = 100
_LAST_ADDITIONS = 10


@dataclass(frozen=True)
class ImportRow:
    """Identical copies in one location, as read from an export."""

    line: int
    name: str  # only to report problems: the card comes from the catalog
    scryfall_id: UUID
    finish: str
    language: str
    condition: str
    location: str  # the binder in the file, suggested as the location
    quantity: int
    priced: bool = False  # it had a purchase price, which is not stored (ADR 0012)
    marked: bool = False  # misprint or altered, which is not stored either


@dataclass(frozen=True)
class ImportResult:
    copies: int
    new_locations: list[str]
    priced_copies: int = 0  # of the added copies
    marked_copies: int = 0


@dataclass(frozen=True)
class BoxPreview:
    """What importing one binder of a file would do (ADR 0025)."""

    binder: str
    copies: int  # in the file
    new: int  # never imported from this binder
    seen: int  # copies that ever came from this binder, removed ones included
    last_import_at: datetime | None
    owned: int  # copies of the file that match owned copies

    @property
    def imported(self) -> int:
        return self.copies - self.new

    @property
    def warning(self) -> bool:
        """Whether importing it needs the user to say so."""
        return self.seen > 0 or self.owned >= self.copies * _OVERLAP_WARNING


@dataclass(frozen=True)
class BoxChoice:
    """A binder to import, and where to."""

    binder: str
    location_id: int | None = None
    new_location: str = ""
    add_all: bool = False  # also the copies that were imported before
    seen: int = 0  # as in the preview, so that a choice made on old numbers adds nothing


@dataclass(frozen=True)
class AddResult:
    added: int
    card_name: str
    location_id: int
    location_name: str


@dataclass(frozen=True)
class MoveResult:
    moved: int
    location_name: str


@dataclass(frozen=True)
class MovementRoute:
    """The copies of one movement that went from one location to another."""

    copies: int
    from_name: str
    to_name: str


@dataclass(frozen=True)
class LocationSummary:
    id: int
    name: str
    copies: int


@dataclass(frozen=True)
class SnapshotResult:
    day: date
    cards: int  # owned cards whose prices were stored
    missing: int  # owned cards skipped because their prices are old (ADR 0016)


class SnapshotError(Exception):
    """The snapshot cannot be taken. The message is shown to the user."""


class AddError(Exception):
    """The copies cannot be added. The message is shown to the user."""


class AlreadyAdded(AddError):
    """This form was already sent (ADR 0023)."""


class MoveError(Exception):
    """The move cannot be made. The message is shown to the user."""


class EditError(Exception):
    """The copies cannot be edited. The message is shown to the user."""


class RemoveError(Exception):
    """The copies cannot be removed or brought back. The message is shown to the user."""


class UndoError(Exception):
    """The movement cannot be undone. The message is shown to the user."""


class LocationNameError(Exception):
    """The name cannot be given to a location. The message is shown to the user."""


class UnknownCards(Exception):
    def __init__(self, rows: list[ImportRow]) -> None:
        super().__init__(f"{len(rows)} rows have cards that are not in the catalog")
        self.rows = rows


class BoxError(Exception):
    """The chosen boxes cannot be imported. The message is shown to the user."""


class BoxesChanged(BoxError):
    """A box has more copies than when it was previewed, such as after sending a form twice."""


def preview_import(rows: list[ImportRow]) -> list[BoxPreview]:
    """One preview per binder of the file, in the order of the file. It stores nothing."""
    previews = []
    for binder, box in _boxes(rows).items():
        history = Copy.objects.filter(binder=binder).aggregate(
            seen=Count("id"), last=Max("origin__created_at")
        )
        previews.append(
            BoxPreview(
                binder=binder,
                copies=sum(row.quantity for row in box),
                new=sum(row.quantity for row in _new_rows(binder, box)),
                seen=history["seen"],
                last_import_at=history["last"],
                owned=_count_owned(box),
            )
        )
    return previews


def import_copies(
    rows: list[ImportRow], *, file_name: str, sha256: str, boxes: list[BoxChoice]
) -> ImportResult:
    """Add the copies of the chosen boxes, all or nothing. It never changes existing copies."""
    if not boxes:
        raise BoxError("Tick at least one box.")
    in_file = _boxes(rows)
    if len({choice.binder for choice in boxes}) != len(boxes) or any(
        choice.binder not in in_file for choice in boxes
    ):
        raise BoxError("Choose each box of the file once.")

    with transaction.atomic():
        # One import at a time, so that a double click cannot add a box twice. Reads go on.
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE collection_import IN SHARE ROW EXCLUSIVE MODE")

        chosen = []
        for choice in boxes:
            if Copy.objects.filter(binder=choice.binder).count() != choice.seen:
                raise BoxesChanged(
                    f"Nothing was added: {choice.binder} was imported in the meantime. "
                    "Check the boxes again."
                )
            box = in_file[choice.binder]
            chosen.append((choice, box if choice.add_all else _new_rows(choice.binder, box)))

        added = [row for _, box in chosen for row in box]
        missing = missing_cards(row.scryfall_id for row in added)
        if missing:
            raise UnknownCards([row for row in added if row.scryfall_id in missing])

        total = sum(row.quantity for row in added)
        origin = None
        if total:
            origin = Import.objects.create(file_name=file_name, sha256=sha256, copy_count=total)

        new_locations: list[str] = []
        copies: list[Copy] = []
        for choice, box in chosen:
            name = choice.new_location.strip()
            if (choice.location_id is None) == (not name):
                raise BoxError(f"{choice.binder}: choose an existing location or a new name.")
            if choice.location_id is not None:
                location = Location.objects.filter(pk=choice.location_id).first()
                if location is None:
                    raise BoxError(f"{choice.binder}: that location does not exist.")
            if not box:
                continue
            if name:
                location, created = Location.objects.get_or_create(name=name)
                if created:
                    new_locations.append(name)
            copies.extend(
                Copy(
                    card_id=row.scryfall_id,
                    location=location,
                    finish=row.finish,
                    language=row.language,
                    condition=row.condition,
                    origin=origin,
                    binder=choice.binder,
                )
                for row in box
                for _ in range(row.quantity)
            )
        Copy.objects.bulk_create(copies)
    return ImportResult(
        copies=total,
        new_locations=new_locations,
        priced_copies=sum(row.quantity for row in added if row.priced),
        marked_copies=sum(row.quantity for row in added if row.marked),
    )


def add_copies(
    card_id: UUID,
    *,
    finish: str,
    language: str,
    condition: str,
    quantity: int,
    key: UUID,
    location_id: int | None = None,
    new_location: str = "",
) -> AddResult:
    """Add identical copies by hand and record the addition (ADR 0023), all or nothing.

    The location is an existing one or a name, which is created if it is not in use. A `key`
    that was already used adds nothing.
    """
    new_location = new_location.strip()
    with transaction.atomic():
        # The unique key makes a second request wait here until the first one ends.
        addition, created = Addition.objects.get_or_create(key=key)
        if not created:
            raise AlreadyAdded("Those copies were already added. Nothing was added twice.")

        card = find_card(card_id)
        if card is None:
            raise AddError("That card is not in the catalog.")
        if finish not in (card.finishes or Finish.values):
            raise AddError(f"{card.name} does not exist in that finish.")
        if not 1 <= quantity <= MAX_QUANTITY:
            raise AddError(f"Add between 1 and {MAX_QUANTITY} copies at a time.")
        if (location_id is None) == (not new_location):
            raise AddError("Choose one location: an existing one or a new name.")
        location = _location(location_id, new_location)
        if location is None:
            raise AddError("That location does not exist.")

        Copy.objects.bulk_create(
            Copy(
                card_id=card_id,
                location=location,
                finish=finish,
                language=language,
                condition=condition,
                addition=addition,
            )
            for _ in range(quantity)
        )
    return AddResult(
        added=quantity, card_name=card.name, location_id=location.pk, location_name=location.name
    )


def last_additions() -> QuerySet[Copy, Any]:
    """The copies of the newest additions, grouped by addition and where they are now."""
    newest = Addition.objects.filter(Exists(_owned().filter(addition=OuterRef("pk")))).order_by(
        "-pk"
    )[:_LAST_ADDITIONS]
    return (
        _owned()
        .filter(addition__in=newest)
        .values(
            "addition_id",
            "card_id",
            "finish",
            "location_id",
            name=F("card__name"),
            set_code=F("card__set_code"),
            collector_number=F("card__collector_number"),
            location_name=F("location__name"),
        )
        .annotate(quantity=Count("id"))
        .order_by("-addition_id", "location_name")
    )


def move_copies(
    copy_ids: Iterable[int],
    *,
    location_id: int | None = None,
    new_location: str = "",
    expected_origins: Mapping[int, int] | None = None,
) -> MoveResult:
    """Move copies to one location and record the movement (ADR 0017), all or nothing.

    The destination is an existing location or a name, which is created if it is not in use.
    Copies that are already there are left out of the movement. `expected_origins` says where
    the user saw each copy: if one to be moved is somewhere else by now, nothing moves.
    """
    ids = set(copy_ids)
    new_location = new_location.strip()
    if not ids:
        raise MoveError("No copies are selected.")
    if (location_id is None) == (not new_location):
        raise MoveError("Choose one destination: an existing location or a new name.")

    with transaction.atomic():
        # Locked until the end, so the origins recorded are the ones replaced.
        copies = _lock(_owned().filter(pk__in=ids))
        if len(copies) != len(ids):
            raise MoveError(
                "Some of the copies no longer exist in the collection. Nothing was moved."
            )

        destination = _location(location_id, new_location)
        if destination is None:
            raise MoveError("That location does not exist.")

        moving = [copy for copy in copies if copy.location_id != destination.pk]
        if not moving:
            raise MoveError(f"The selected copies are already in {destination.name}.")
        expected = expected_origins or {}
        if any(expected.get(copy.pk, copy.location_id) != copy.location_id for copy in moving):
            raise MoveError(
                "Some copies are no longer where the list showed them. Nothing was moved."
            )

        movement = Movement.objects.create()
        MovedCopy.objects.bulk_create(
            MovedCopy(
                movement=movement,
                copy=copy,
                from_location_id=copy.location_id,
                to_location=destination,
            )
            for copy in moving
        )
        Copy.objects.filter(pk__in=[copy.pk for copy in moving]).update(location=destination)
    return MoveResult(moved=len(moving), location_name=destination.name)


def undo_movement(movement_id: int) -> int:
    """Record the movement that sends the copies back, and return how many there are.

    Only the last movement of all its copies can be undone. The undo is then the last one, so
    undoing it is a redo.
    """
    with transaction.atomic():
        lines = list(MovedCopy.objects.filter(movement_id=movement_id))
        if not lines:
            raise UndoError("That movement does not exist.")
        # The same lock, in the same order, as a move. The checks come after it: before it,
        # another move or undo of these copies could still be on its way.
        ids = [line.copy_id for line in lines]
        # Removed copies too: their last location goes back with the rest.
        _lock(Copy.objects.filter(pk__in=ids))

        if Movement.objects.filter(undoes_id=movement_id).exists():
            raise UndoError("That movement is already undone. Nothing was moved.")
        if MovedCopy.objects.filter(_moved_since(movement_id), movement_id=movement_id).exists():
            raise UndoError("Some of the copies have moved since. Nothing was moved.")

        undo = Movement.objects.create(undoes_id=movement_id)
        MovedCopy.objects.bulk_create(
            MovedCopy(
                movement=undo,
                copy_id=line.copy_id,
                from_location_id=line.to_location_id,
                to_location_id=line.from_location_id,
            )
            for line in lines
        )
        # One update for each location the copies go back to.
        origins: dict[int, list[int]] = {}
        for line in lines:
            origins.setdefault(line.from_location_id, []).append(line.copy_id)
        for location_id, copy_ids in origins.items():
            Copy.objects.filter(pk__in=copy_ids).update(location_id=location_id)
    return len(lines)


def edit_copies(
    copy_ids: Iterable[int],
    *,
    card_id: UUID | None = None,
    finish: str = "",
    language: str = "",
    condition: str = "",
) -> int:
    """Correct copies, all or nothing, and return how many. An empty value stays as it is.

    There is no history: the old value was a mistake.
    """
    ids = set(copy_ids)
    values = {"finish": finish, "language": language, "condition": condition}
    changes: dict[str, Any] = {field: value for field, value in values.items() if value}
    if card_id is not None:
        changes["card_id"] = card_id
    if not ids:
        raise EditError("No copies are selected.")
    if not changes:
        raise EditError("Choose something to change.")

    with transaction.atomic():
        copies = _lock(_owned().filter(pk__in=ids))
        if len(copies) != len(ids):
            raise EditError("Some of the copies are no longer in the collection.")
        if card_id is not None or finish:
            _check_printing(copies, card_id, finish)
        Copy.objects.filter(pk__in=ids).update(**changes)
    return len(ids)


def remove_copies(copy_ids: Iterable[int], reason: str) -> int:
    """Take copies out of the collection (ADR 0024), all or nothing, and return how many."""
    ids = set(copy_ids)
    if not ids:
        raise RemoveError("No copies are selected.")
    if reason not in RemovalReason.values:
        raise RemoveError("Choose why the copies leave the collection.")

    with transaction.atomic():
        if len(_lock(_owned().filter(pk__in=ids))) != len(ids):
            raise RemoveError("Some of the copies are no longer in the collection.")
        removal = Removal.objects.create(reason=reason)
        Copy.objects.filter(pk__in=ids).update(removal=removal)
    return len(ids)


def undo_addition(addition_id: int) -> int:
    """Remove as a mistake the copies of an addition that are still owned, and return how many."""
    with transaction.atomic():
        copies = _lock(_owned().filter(addition_id=addition_id))
        if copies:
            removal = Removal.objects.create(reason=RemovalReason.MISTAKE)
            Copy.objects.filter(pk__in=[copy.pk for copy in copies]).update(removal=removal)
    return len(copies)


def bring_back_copies(copy_ids: Iterable[int]) -> int:
    """Return removed copies to the collection, all or nothing, and return how many."""
    ids = set(copy_ids)
    if not ids:
        raise RemoveError("No copies are selected.")
    with transaction.atomic():
        copies = Copy.objects.filter(pk__in=ids, removal__isnull=False)
        if len(_lock(copies)) < len(ids):
            raise RemoveError("Some of the copies are not removed.")
        copies.update(removal=None)

    return len(ids)


def list_removed_copies() -> QuerySet[Copy, Any]:
    """The removed copies, newest removal first, with identical ones as one row."""
    return (
        Copy.objects.filter(removal__isnull=False)
        .values(
            "removal_id",
            "card_id",
            "finish",
            "language",
            "condition",
            "location_id",
            reason=F("removal__reason"),
            removed_at=F("removal__created_at"),
            name=F("card__name"),
            set_code=F("card__set_code"),
            collector_number=F("card__collector_number"),
            location_name=F("location__name"),
        )
        .annotate(quantity=Count("id"), copy_ids=ArrayAgg("id", order_by="id"))
        .order_by(
            "-removal_id",
            "name",
            "set_code",
            Collate("collector_number", "natural_numbers"),
            "card_id",
            "finish",
            "language",
            "condition",
            "location_name",
            "location_id",
        )
    )


def list_movements() -> QuerySet[Movement, Any]:
    """Every movement, newest first, with whether it is undone and whether it can be."""
    moved_since = MovedCopy.objects.filter(
        # Two levels out from the line: the movement of the history row.
        _moved_since(OuterRef(OuterRef("pk"))),
        movement=OuterRef("pk"),
    )
    return Movement.objects.annotate(
        undone=Exists(Movement.objects.filter(undoes=OuterRef("pk"))),
        can_undo=~Exists(moved_since),
    ).order_by("-pk")


def movement_routes(movement_ids: Iterable[int]) -> dict[int, list[MovementRoute]]:
    """Where the copies of each movement went from and to, with one query for all of them."""
    groups = (
        MovedCopy.objects.filter(movement_id__in=list(movement_ids))
        .values_list("movement_id", "from_location__name", "to_location__name")
        .annotate(copies=Count("id"))
        .order_by("movement_id", "from_location__name", "to_location__name")
    )
    routes: dict[int, list[MovementRoute]] = {}
    for movement_id, from_name, to_name, copies in groups:
        routes.setdefault(movement_id, []).append(MovementRoute(copies, from_name, to_name))
    return routes


def find_movement(movement_id: int) -> Movement | None:
    return Movement.objects.filter(pk=movement_id).first()


def list_moved_copies(movement_id: int) -> QuerySet[MovedCopy, Any]:
    """The cards of one movement, with identical copies on the same route as one row."""
    return (
        MovedCopy.objects.filter(movement_id=movement_id)
        .values(
            "copy__card_id",
            "copy__finish",
            "copy__language",
            "copy__condition",
            "from_location_id",
            "to_location_id",
            name=F("copy__card__name"),
            set_code=F("copy__card__set_code"),
            collector_number=F("copy__card__collector_number"),
            from_name=F("from_location__name"),
            to_name=F("to_location__name"),
        )
        .annotate(quantity=Count("id"))
        .order_by(
            "name",
            "set_code",
            Collate("collector_number", "natural_numbers"),
            "copy__card_id",
            "copy__finish",
            "copy__language",
            "copy__condition",
            "from_name",
            "from_location_id",
            # An undo can send identical copies from one location to several.
            "to_name",
            "to_location_id",
        )
    )


def list_locations() -> list[LocationSummary]:
    locations = Location.objects.annotate(
        copies=Count("copy", filter=Q(copy__removal__isnull=True))
    ).order_by("name")
    return [LocationSummary(*values) for values in locations.values_list("id", "name", "copies")]


def find_location(location_id: int) -> Location | None:
    return Location.objects.filter(pk=location_id).first()


def create_location(name: str) -> Location:
    name = _clean_location_name(name)
    location, created = Location.objects.get_or_create(name=name)
    if not created:
        raise _name_in_use(name)
    return location


def rename_location(location_id: int, name: str) -> None:
    name = _clean_location_name(name)
    if Location.objects.exclude(pk=location_id).filter(name=name).exists():
        raise _name_in_use(name)
    Location.objects.filter(pk=location_id).update(name=name)


def take_price_snapshot() -> SnapshotResult:
    """Store today's prices of every owned card. Running it again replaces them (ADR 0005)."""
    loaded_at = last_load_at()
    if loaded_at is None:
        raise SnapshotError("The catalog has never been loaded.")
    now = timezone.now()
    if now - loaded_at > _MAX_PRICE_AGE:
        raise SnapshotError(
            f"The prices were loaded more than 24 hours ago, on {loaded_at:%Y-%m-%d %H:%M} UTC."
        )

    owned = set(_owned().values_list("card_id", flat=True).distinct())
    prices = current_prices(owned)
    PriceSnapshot.objects.bulk_create(
        [
            PriceSnapshot(card_id=card_id, day=now.date(), **asdict(card_prices))
            for card_id, card_prices in prices.items()
        ],
        update_conflicts=True,
        unique_fields=["card", "day"],
        update_fields=[field.name for field in fields(CardPrices)],
    )
    return SnapshotResult(day=now.date(), cards=len(prices), missing=len(owned) - len(prices))


def price_history(card_id: UUID) -> QuerySet[PriceSnapshot]:
    """The snapshots of one card, newest first."""
    return PriceSnapshot.objects.filter(card_id=card_id).order_by("-day")


# What the list can be ordered by, and the field of the row that holds it.
SORT_COLUMNS = {
    "name": "name",
    "mana": "mana_value",
    "location": "location_name",
    "copies": "quantity",
    "price": "price_{currency}",
}


def list_copies(
    conditions: list[Condition],
    *,
    sort: str = "name",
    descending: bool = False,
    currency: str = "eur",
) -> QuerySet[Copy, Any]:
    """The copies that match every condition, with identical ones in a location as one row."""
    column = F(SORT_COLUMNS[sort].format(currency=currency))
    # Rows without a value, such as a missing price, are last in both directions.
    first = column.desc(nulls_last=True) if descending else column.asc(nulls_last=True)
    return (
        _matching(conditions)
        # The fields of `values` become the GROUP BY of the count.
        .values(
            "card_id",
            "finish",
            "language",
            "condition",
            "location_id",
            name=F("card__name"),
            set_code=F("card__set_code"),
            collector_number=F("card__collector_number"),
            mana_cost=F("card__mana_cost"),
            mana_value=F("card__mana_value"),
            color_identity=F("card__color_identity"),
            location_name=F("location__name"),
        )
        .annotate(
            quantity=Count("id"),
            # A move names the copies, so sending it twice cannot move more of them.
            copy_ids=ArrayAgg("id", order_by="id"),
            price_eur=_price("eur"),
            price_usd=_price("usd"),
            price_is_old=ExpressionWrapper(
                Q(card__missing_since__isnull=False), output_field=BooleanField()
            ),
        )
        # It ends with every grouping field: with ties, pages could repeat or skip rows.
        .order_by(
            first,
            "name",
            "set_code",
            Collate("collector_number", "natural_numbers"),
            "card_id",
            "finish",
            "language",
            "condition",
            "location_name",
            "location_id",
        )
    )


def count_copies(conditions: list[Condition]) -> int:
    return _matching(conditions).count()


def owned_sets() -> list[tuple[str, str]]:
    """Code and name of every set with at least one owned copy, ordered by name."""
    # One name per code: a card that is missing from the catalog can keep an old name (ADR 0016).
    sets = _owned().values_list("card__set_code").annotate(name=Max("card__set_name"))
    return list(sets.order_by("name", "card__set_code"))


def owned_tags() -> list[tuple[UUID, str]]:
    """The oracle tags of at least one owned copy, ordered by name."""
    return tags_of_cards(_owned().values("card__oracle_id"))


def all_locations() -> list[tuple[int, str]]:
    return list(Location.objects.values_list("id", "name").order_by("name"))


def _owned() -> QuerySet[Copy]:
    """The copies in the collection: every query of what is owned starts here (ADR 0024)."""
    return Copy.objects.filter(removal__isnull=True)


def _lock(copies: QuerySet[Copy]) -> list[Copy]:
    """Lock copies until the transaction ends.

    Always in ID order, so that two actions on the same copies cannot wait for each other for ever.
    """
    return list(copies.select_for_update().order_by("pk"))


def _check_printing(copies: list[Copy], card_id: UUID | None, finish: str) -> None:
    """Refuse a printing of another name, or a finish that a printing does not have."""
    ids = {copy.card_id for copy in copies}
    if card_id is not None:
        ids.add(card_id)
    cards = {pk: find_card(pk) for pk in ids}
    if card_id is not None:
        target = cards[card_id]
        if target is None:
            raise EditError("That card is not in the catalog.")
        if any(card is None or card.name != target.name for card in cards.values()):
            raise EditError("A printing can be chosen only for copies of the same name.")
    for copy in copies:
        card = cards[card_id or copy.card_id]
        assert card is not None  # a copy has a foreign key to its card
        if (finish or copy.finish) not in (card.finishes or Finish.values):
            raise EditError(f"{card.name} does not exist in that finish.")


def _moved_since(movement_id: int | OuterRef) -> Exists:
    """For a line of the movement: its copy is in a later movement.

    The undo and the history list both use it, so the button and the rule cannot disagree. A
    higher ID is a later movement, for one copy: each is created while the copy is locked.
    """
    return Exists(
        MovedCopy.objects.filter(copy_id=OuterRef("copy_id"), movement_id__gt=movement_id)
    )


def _location(location_id: int | None, name: str) -> Location | None:
    """The location with that ID, or else with that name, which is created if it is not in use."""
    if location_id is None:
        location, _ = Location.objects.get_or_create(name=name)
        return location
    return Location.objects.filter(pk=location_id).first()


def _clean_location_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise LocationNameError("A location needs a name.")
    return name


def _name_in_use(name: str) -> LocationNameError:
    return LocationNameError(f"There is already a location called {name}.")


def _price(currency: str) -> Case:
    """The price of a copy: the one of its finish, or nothing if the currency has none."""
    return Case(
        *(
            When(finish=finish, then=F(f"card__{column}"))
            for finish, column in PRICE_COLUMNS[currency].items()
        )
    )


def _matching(conditions: list[Condition]) -> QuerySet[Copy]:
    copies = _owned()
    for condition in conditions:
        copies = copies.filter(to_q(condition))
    return copies


def _boxes(rows: list[ImportRow]) -> dict[str, list[ImportRow]]:
    boxes: dict[str, list[ImportRow]] = {}
    for row in rows:
        boxes.setdefault(row.location, []).append(row)
    return boxes


def _new_rows(binder: str, rows: list[ImportRow]) -> list[ImportRow]:
    """What is left of the rows of one binder after taking away what was imported from it.

    Copies match on card, finish, language and condition. Removed copies count too, so this does
    not start from `_owned` (ADR 0025). A row that is partly imported keeps the rest of its
    quantity, and a row that is fully imported is left out.
    """
    imported: Counter[tuple[UUID, str, str, str]] = Counter(
        Copy.objects.filter(binder=binder).values_list("card", "finish", "language", "condition")
    )
    new = []
    for row in rows:
        kind = (row.scryfall_id, row.finish, row.language, row.condition)
        skipped = min(imported[kind], row.quantity)
        # Used up, so that a second row of the same kind does not count these copies again.
        imported[kind] -= skipped
        if row.quantity > skipped:
            new.append(replace(row, quantity=row.quantity - skipped))
    return new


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
        _owned()
        .filter(card_id__in=card_ids)
        .values_list("card", "finish", "language", "condition")
        .annotate(total=Count("id"))
    )
    owned = 0
    for card_id, finish, language, condition, total in groups:
        key = (card_id, finish, language, condition)
        owned += min(in_file[key], total)
    return owned
