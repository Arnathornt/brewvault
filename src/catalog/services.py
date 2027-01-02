"""Public interface of the catalog (ADR 0001). Other modules import from here only."""

from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import connection, transaction
from django.db.models import Exists, Max, OuterRef, Q, QuerySet
from django.db.models.functions import Collate

from catalog.models import Card, CardTag, CatalogLoad, Tag
from catalog.tags import TagData, resolve


@dataclass(frozen=True)
class CardData:
    """A card as the catalog stores it. The field names are the column names of `Card`."""

    scryfall_id: UUID
    oracle_id: UUID
    name: str
    lang: str
    type_line: str
    colors: list[str]
    mana_value: Decimal
    rarity: str
    set_code: str
    set_name: str
    collector_number: str
    price_usd: Decimal | None
    price_usd_foil: Decimal | None
    price_usd_etched: Decimal | None
    price_eur: Decimal | None
    price_eur_foil: Decimal | None
    mana_cost: str = ""
    color_identity: list[str] = field(default_factory=list)
    finishes: list[str] = field(default_factory=list)
    # `Card.rules_text` is not here: PostgreSQL generates it from this one (ADR 0026).
    oracle_text: str = ""


@dataclass(frozen=True)
class CardPrices:
    """The current prices of a card. The field names are the column names of `Card`."""

    price_usd: Decimal | None
    price_usd_foil: Decimal | None
    price_usd_etched: Decimal | None
    price_eur: Decimal | None
    price_eur_foil: Decimal | None


@dataclass(frozen=True)
class LoadResult:
    new: int
    changed: int  # includes cards that returned after being missing
    missing: int  # stored cards that were not in this load; they are kept


@dataclass(frozen=True)
class TagLoadResult:
    tags: int
    links: int  # with the ones inherited from the tags below


_COLUMNS = [column.name for column in fields(CardData)]
_UPDATED = [column for column in _COLUMNS if column != "scryfall_id"]
_ALL = ", ".join(_COLUMNS)

# Rows that did not change are skipped, so PostgreSQL writes no new version of them (ADR 0010).
# A card that returns is updated even with the same data, to clear `missing_since` (ADR 0016).
# `old` is empty for inserted rows (RETURNING old, PostgreSQL 18).
_UPSERT = f"""
    WITH upserted AS (
        INSERT INTO catalog_card AS card ({_ALL})
        SELECT {_ALL} FROM staging_card
        ON CONFLICT (scryfall_id) DO UPDATE
        SET {", ".join(f"{column} = EXCLUDED.{column}" for column in _UPDATED)},
            missing_since = NULL
        WHERE card.missing_since IS NOT NULL
            OR ({", ".join(f"card.{column}" for column in _UPDATED)})
            IS DISTINCT FROM ({", ".join(f"EXCLUDED.{column}" for column in _UPDATED)})
        RETURNING old.scryfall_id IS NULL AS is_new
    )
    SELECT count(*) FILTER (WHERE is_new), count(*) FILTER (WHERE NOT is_new) FROM upserted
"""

_NOT_IN_LOAD = "NOT EXISTS (SELECT 1 FROM staging_card WHERE scryfall_id = card.scryfall_id)"

# Only the first time, so the date stays and the row is not rewritten on every load (ADR 0016).
_MARK_MISSING = f"""
    UPDATE catalog_card AS card SET missing_since = now()
    WHERE missing_since IS NULL AND {_NOT_IN_LOAD}
"""

_COUNT_MISSING = f"SELECT count(*) FROM catalog_card AS card WHERE {_NOT_IN_LOAD}"


def load_cards(cards: Iterable[CardData]) -> LoadResult:
    """Add new cards and update the changed ones, all or nothing. Cards are never deleted."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("CREATE TEMPORARY TABLE staging_card (LIKE catalog_card)")
        with cursor.copy(f"COPY staging_card ({_ALL}) FROM STDIN") as copy:
            for card in cards:
                copy.write_row([getattr(card, column) for column in _COLUMNS])
        cursor.execute(_UPSERT)
        new, changed = cursor.fetchone()
        cursor.execute(_MARK_MISSING)
        cursor.execute(_COUNT_MISSING)
        (missing,) = cursor.fetchone()
        cursor.execute("DROP TABLE staging_card")
        CatalogLoad.objects.create()
    return LoadResult(new=new, changed=changed, missing=missing)


def load_tags(tags: Iterable[TagData]) -> TagLoadResult:
    """Replace every tag and its links with these, all or nothing.

    The hierarchy is resolved here, so that a search only looks links up (ADR 0028).
    """
    resolved = resolve(tags)
    links = 0
    with transaction.atomic(), connection.cursor() as cursor:
        # DELETE and not TRUNCATE: pages read the old tags until the new ones are committed.
        cursor.execute("DELETE FROM catalog_cardtag")
        cursor.execute("DELETE FROM catalog_tag")
        with cursor.copy("COPY catalog_tag (id, name) FROM STDIN") as copy:
            for tag in resolved:
                copy.write_row((tag.id, tag.name))
        with cursor.copy("COPY catalog_cardtag (tag_id, oracle_id, direct) FROM STDIN") as copy:
            for tag in resolved:
                for direct, oracle_ids in ((True, tag.direct), (False, tag.inherited)):
                    for oracle_id in oracle_ids:
                        copy.write_row((tag.id, oracle_id, direct))
                    links += len(oracle_ids)
    return TagLoadResult(tags=len(resolved), links=links)


def cards_with_tag(tag_id: UUID) -> QuerySet[CardTag, Any]:
    """The `oracle_id`s of the cards with this tag, as a subquery to filter with."""
    return CardTag.objects.filter(tag_id=tag_id).values("oracle_id")


def tags_of_cards(oracle_ids: QuerySet[Any, Any]) -> list[tuple[UUID, str]]:
    """The tags that any of these cards has, ordered by name. `oracle_ids` is a subquery."""
    links = CardTag.objects.filter(tag=OuterRef("pk"), oracle_id__in=oracle_ids)
    return list(Tag.objects.filter(Exists(links)).order_by("name", "pk").values_list("pk", "name"))


def find_tags(ids: Iterable[UUID]) -> list[tuple[UUID, str]]:
    """The tags with these IDs that exist."""
    return list(Tag.objects.filter(pk__in=set(ids)).values_list("pk", "name"))


def direct_tags(oracle_id: UUID) -> list[tuple[UUID, str]]:
    """The tags given to this card itself, ordered by name."""
    links = CardTag.objects.filter(oracle_id=oracle_id, direct=True)
    return list(links.order_by("tag__name", "tag_id").values_list("tag_id", "tag__name"))


def last_load_at() -> datetime | None:
    """When the last load that finished was made, or None if there is none."""
    latest: datetime | None = CatalogLoad.objects.aggregate(latest=Max("loaded_at"))["latest"]
    return latest


def current_prices(ids: Iterable[UUID]) -> dict[UUID, CardPrices]:
    """The prices of the given cards. Cards with old prices are left out (ADR 0016)."""
    names = [column.name for column in fields(CardPrices)]
    cards = Card.objects.filter(pk__in=set(ids), missing_since__isnull=True)
    return {pk: CardPrices(*prices) for pk, *prices in cards.values_list("pk", *names)}


def find_card(scryfall_id: UUID) -> Card | None:
    return Card.objects.filter(pk=scryfall_id).first()


def search_cards(name: str = "", set_code: str = "", number: str = "") -> QuerySet[Card]:
    """The printings that match, ordered by name, set and collector number.

    `name` is part of the name; `set_code` and `number` are whole. All ignore case. Without a name
    or a number there is nothing to search for: a set alone only narrows.
    """
    if not name and not number:
        return Card.objects.none()
    matches = Card.objects.all()
    if name:
        matches = matches.filter(name__icontains=name)
    if set_code:
        matches = matches.filter(set_code__iexact=set_code)
    if number:
        # Cards print "0123" for what Scryfall stores as "123".
        matches = matches.filter(
            Q(collector_number__iexact=number) | Q(collector_number__iexact=number.lstrip("0"))
        )
    return matches.order_by("name", "set_code", Collate("collector_number", "card_numbers"), "pk")


def printings(name: str) -> QuerySet[Card]:
    """Every printing of the card with exactly this name, ordered like a search."""
    return Card.objects.filter(name=name).order_by(
        "set_code", Collate("collector_number", "card_numbers"), "pk"
    )


def missing_cards(ids: Iterable[UUID]) -> set[UUID]:
    """The given IDs that are not in the catalog."""
    wanted = set(ids)
    return wanted - set(Card.objects.filter(pk__in=wanted).values_list("pk", flat=True))
