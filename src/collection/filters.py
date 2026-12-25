"""The query object of the card filters: a list of conditions that must all match.

A condition says what is wanted, not where it comes from. Today a web form builds them; a parser
of Scryfall's search syntax could build the same ones. Only `to_q` knows the database.

Each lookup goes from `Copy` through its foreign key to `Card`, the join that ADR 0001 allows.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import assert_never

from django.db.models import Q


class ColorMode(StrEnum):
    """How the chosen colours compare with the colours of a card, as in Scryfall."""

    EXACT = "exact"
    INCLUDING = "including"
    AT_MOST = "at_most"


@dataclass(frozen=True)
class NameContains:
    text: str


@dataclass(frozen=True)
class ColorsMatch:
    colors: frozenset[str]  # letters of WUBRG; empty means colourless, in every mode
    mode: ColorMode


@dataclass(frozen=True)
class TypeHasWords:
    words: tuple[str, ...]  # whole words of the type line, in any order, ignoring case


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
    NameContains | ColorsMatch | TypeHasWords | RarityIn | SetIs | ManaValueBetween | LocationIs
)


def to_q(condition: Condition) -> Q:
    """The condition as a filter on `Copy`."""
    match condition:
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
            colorList = list(colors)
            q = Q()
            if not colorList:
                return Q(card__colors__contained_by=[])
            if mode == ColorMode.AT_MOST:
                q &= Q(card__colors__contained_by=colorList)
            if mode == ColorMode.INCLUDING:
                q &= Q(card__colors__contains=colorList)
            if mode == ColorMode.EXACT:
                q &= Q(card__colors__contained_by=colorList) & Q(card__colors__contains=colorList)
            return q
        case TypeHasWords():
            raise NotImplementedError("Exercise 3")
        case _:
            assert_never(condition)
