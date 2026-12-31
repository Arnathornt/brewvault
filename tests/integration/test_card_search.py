"""Finding a printing by name, or by set code and collector number."""

from decimal import Decimal
from uuid import UUID

import pytest

from catalog.services import CardData, load_cards, search_cards

pytestmark = pytest.mark.django_db


def card(number: int, name: str, set_code: str, collector_number: str) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=name,
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code=set_code,
        set_name=f"Set {set_code}",
        collector_number=collector_number,
        price_usd=None,
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=None,
        price_eur_foil=None,
    )


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards(
        [
            card(1, "Made-up Griffin", "aaa", "10"),
            card(2, "Made-up Griffin", "aaa", "2"),
            card(3, "Made-up Griffin", "bbb", "7a"),
            card(4, "Invented Goblin", "bbb", "2"),
        ]
    )


def found(name: str = "", set_code: str = "", number: str = "") -> list[int]:
    return [match.scryfall_id.int for match in search_cards(name, set_code, number)]


def test_by_part_of_the_name_ignoring_case() -> None:
    assert found(name="goBLin") == [4]


def test_by_set_and_number_ignoring_case() -> None:
    assert found(set_code="BBB", number="7A") == [3]


def test_the_number_is_the_whole_number() -> None:
    assert found(number="1") == []


def test_the_set_narrows_a_name_search() -> None:
    assert found(name="griffin", set_code="bbb") == [3]


def test_a_number_without_a_set_finds_it_in_every_set() -> None:
    assert found(number="2") == [4, 2]


def test_results_are_ordered_by_name_set_and_number_as_numbers() -> None:
    assert found(name="griffin") == [2, 1, 3]


def test_nothing_to_search_for_finds_nothing() -> None:
    assert found() == []
    assert found(set_code="aaa") == []


def test_a_number_can_be_typed_with_the_zeros_printed_on_the_card() -> None:
    assert found(set_code="aaa", number="0002") == [2]
    assert found(set_code="bbb", number="007a") == [3]
