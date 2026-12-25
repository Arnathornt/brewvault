"""Public interface of the catalog (ADR 0001). Other modules import from here only."""

from collections.abc import Iterable
from dataclasses import dataclass, fields
from decimal import Decimal
from uuid import UUID

from django.db import connection, transaction

from catalog.models import Card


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


@dataclass(frozen=True)
class LoadResult:
    new: int
    changed: int
    missing: int  # stored cards that were not in this load; they are kept


_COLUMNS = [field.name for field in fields(CardData)]
_UPDATED = [column for column in _COLUMNS if column != "scryfall_id"]
_ALL = ", ".join(_COLUMNS)

# Rows that did not change are skipped, so PostgreSQL writes no new version of them (ADR 0010).
# `old` is empty for inserted rows (RETURNING old, PostgreSQL 18).
_UPSERT = f"""
    WITH upserted AS (
        INSERT INTO catalog_card AS card ({_ALL})
        SELECT {_ALL} FROM staging_card
        ON CONFLICT (scryfall_id) DO UPDATE
        SET {", ".join(f"{column} = EXCLUDED.{column}" for column in _UPDATED)}
        WHERE ({", ".join(f"card.{column}" for column in _UPDATED)})
            IS DISTINCT FROM ({", ".join(f"EXCLUDED.{column}" for column in _UPDATED)})
        RETURNING old.scryfall_id IS NULL AS is_new
    )
    SELECT count(*) FILTER (WHERE is_new), count(*) FILTER (WHERE NOT is_new) FROM upserted
"""

_MISSING = """
    SELECT count(*) FROM catalog_card AS card
    WHERE NOT EXISTS (SELECT 1 FROM staging_card WHERE scryfall_id = card.scryfall_id)
"""


def load_cards(cards: Iterable[CardData]) -> LoadResult:
    """Add new cards and update the changed ones, all or nothing. Cards are never deleted."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("CREATE TEMPORARY TABLE staging_card (LIKE catalog_card)")
        with cursor.copy(f"COPY staging_card ({_ALL}) FROM STDIN") as copy:
            for card in cards:
                copy.write_row([getattr(card, column) for column in _COLUMNS])
        cursor.execute(_UPSERT)
        new, changed = cursor.fetchone()
        cursor.execute(_MISSING)
        (missing,) = cursor.fetchone()
        cursor.execute("DROP TABLE staging_card")
    return LoadResult(new=new, changed=changed, missing=missing)


def missing_cards(ids: Iterable[UUID]) -> set[UUID]:
    """The given IDs that are not in the catalog."""
    wanted = set(ids)
    return wanted - set(Card.objects.filter(pk__in=wanted).values_list("pk", flat=True))
