"""The query object of the card filters: a list of conditions that must all match.

A condition says what is wanted, not where it comes from. Today a web form builds them; a parser
of Scryfall's search syntax could build the same ones. Only `to_q` knows the database.

Each lookup goes from `Copy` through its foreign key to `Card`, the join that ADR 0001 allows.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import assert_never
from uuid import UUID

from django.db.models import Q

from catalog.services import cards_with_tag
from collection.models import Finish

# The column of `Card` with the price of each finish (ADR 0010). A finish that is not listed
# has no price in that currency. The price shown and the price filtered both come from here.
PRICE_COLUMNS: dict[str, dict[Finish, str]] = {
    "eur": {Finish.NORMAL: "price_eur", Finish.FOIL: "price_eur_foil"},
    "usd": {
        Finish.NORMAL: "price_usd",
        Finish.FOIL: "price_usd_foil",
        Finish.ETCHED: "price_usd_etched",
    },
}


class ColorMode(StrEnum):
    """How the chosen colours compare with the colours of a card, as in Scryfall."""

    EXACT = "exact"
    INCLUDING = "including"
    AT_MOST = "at_most"


@dataclass(frozen=True)
class CardIs:
    card_id: UUID


@dataclass(frozen=True)
class CopyIn:
    copy_ids: tuple[int, ...]


@dataclass(frozen=True)
class NameContains:
    text: str


@dataclass(frozen=True)
class ColorsMatch:
    colors: frozenset[str]  # letters of WUBRG; empty means colourless, in every mode
    mode: ColorMode


@dataclass(frozen=True)
class CommanderColors:
    # Letters of WUBRG. The colour identity of a card must be inside them; empty means colourless.
    colors: frozenset[str]


@dataclass(frozen=True)
class PriceBetween:
    currency: str  # a key of `PRICE_COLUMNS`
    minimum: Decimal | None  # both ends are included
    maximum: Decimal | None


@dataclass(frozen=True)
class TypeHasWords:
    words: tuple[str, ...]  # whole words of the type line, in any order, ignoring case


@dataclass(frozen=True)
class RulesTextHas:
    parts: tuple[str, ...]  # words or phrases, each somewhere in the rules text, ignoring case


@dataclass(frozen=True)
class HasTags:
    tag_ids: tuple[UUID, ...]  # oracle tags; the card has all of them


@dataclass(frozen=True)
class RarityIn:
    rarities: tuple[str, ...]


@dataclass(frozen=True)
class SetIs:
    code: str


@dataclass(frozen=True)
class ManaValueBetween:
    minimum: Decimal | None  # both ends are included
    maximum: Decimal | None


@dataclass(frozen=True)
class LocationIs:
    location_id: int


Condition = (
    CardIs
    | CopyIn
    | NameContains
    | ColorsMatch
    | CommanderColors
    | PriceBetween
    | TypeHasWords
    | RulesTextHas
    | HasTags
    | RarityIn
    | SetIs
    | ManaValueBetween
    | LocationIs
)


def to_q(condition: Condition) -> Q:
    """The condition as a filter on `Copy`."""
    match condition:
        case CardIs(card_id):
            return Q(card_id=card_id)
        case CopyIn(copy_ids):
            return Q(pk__in=copy_ids)
        case NameContains(text):
            return Q(card__name__icontains=text)
        case RarityIn(rarities):
            return Q(card__rarity__in=rarities)
        case SetIs(code):
            return Q(card__set_code=code)
        case LocationIs(location_id):
            return Q(location_id=location_id)
        case ManaValueBetween(minimum, maximum):
            q = Q()
            if minimum is not None:
                q &= Q(card__mana_value__gte=minimum)
            if maximum is not None:
                q &= Q(card__mana_value__lte=maximum)
            return q
        case ColorsMatch(colors, mode):
            color_list = list(colors)
            if not color_list:
                return Q(card__colors__contained_by=[])
            q = Q()
            if mode == ColorMode.AT_MOST:
                q &= Q(card__colors__contained_by=color_list)
            if mode == ColorMode.INCLUDING:
                q &= Q(card__colors__contains=color_list)
            if mode == ColorMode.EXACT:
                q &= Q(card__colors__contained_by=color_list) & Q(card__colors__contains=color_list)
            return q
        case CommanderColors(colors):
            return Q(card__color_identity__contained_by=list(colors))
        case PriceBetween(currency, minimum, maximum):
            # A copy without a price matches nothing: no comparison with NULL is true in SQL.
            any_finish = Q()
            for finish, column in PRICE_COLUMNS[currency].items():
                in_range = Q(finish=finish)
                if minimum is not None:
                    in_range &= Q(**{f"card__{column}__gte": minimum})
                if maximum is not None:
                    in_range &= Q(**{f"card__{column}__lte": maximum})
                any_finish |= in_range
            return any_finish
        case TypeHasWords(words):
            q = Q()
            for word in words:
                q &= Q(card__type_line__iregex=rf"\y{re.escape(word)}\y")
            return q
        case RulesTextHas(parts):
            q = Q()
            for part in parts:
                # Scryfall writes loyalty costs with a minus sign (U+2212), which is hard to type.
                q &= Q(card__rules_text__icontains=part) | Q(
                    card__rules_text__icontains=part.replace("-", "\u2212")
                )
            return q
        case HasTags(tag_ids):
            q = Q()
            for tag_id in tag_ids:
                q &= Q(card__oracle_id__in=cards_with_tag(tag_id))
            return q
        case _:
            assert_never(condition)
