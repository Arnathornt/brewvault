"""Ordering the copy list by its column headers."""

import re
from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Copy, Location

pytestmark = pytest.mark.django_db


def card(number: int, name: str, mana_value: str, eur: str | None, usd: str) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=name,
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal(mana_value),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=str(number),
        price_usd=Decimal(usd),
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=None if eur is None else Decimal(eur),
        price_eur_foil=None,
    )


@pytest.fixture(autouse=True)
def collection() -> None:
    load_cards(
        [
            card(1, "Ant", "3", "2.00", "1.00"),
            card(2, "Bee", "1", None, "3.00"),
            card(3, "Cat", "2", "1.00", "2.00"),
        ]
    )
    for number, location, quantity in [(1, "Zoo", 2), (2, "Box", 3), (3, "Den", 1)]:
        place, _ = Location.objects.get_or_create(name=location)
        Copy.objects.bulk_create(
            Copy(
                card_id=UUID(int=number),
                location=place,
                finish="normal",
                language="en",
                condition="near_mint",
            )
            for _ in range(quantity)
        )


def names(client: Client, **query: str) -> list[str]:
    response = client.get("/copies/", query)
    return [row["name"] for row in response.context["page"]]


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("name", ["Ant", "Bee", "Cat"]),
        ("-name", ["Cat", "Bee", "Ant"]),
        ("mana", ["Bee", "Cat", "Ant"]),
        ("-mana", ["Ant", "Cat", "Bee"]),
        ("location", ["Bee", "Cat", "Ant"]),
        ("-location", ["Ant", "Cat", "Bee"]),
        ("copies", ["Cat", "Ant", "Bee"]),
        ("-copies", ["Bee", "Ant", "Cat"]),
        # A card without a price is last in both directions.
        ("price", ["Cat", "Ant", "Bee"]),
        ("-price", ["Ant", "Cat", "Bee"]),
        ("nonsense", ["Ant", "Bee", "Cat"]),
    ],
)
def test_the_list_is_ordered_by_the_chosen_column(
    client: Client, sort: str, expected: list[str]
) -> None:
    assert names(client, sort=sort) == expected


def test_the_price_order_follows_the_currency_shown(client: Client) -> None:
    assert names(client, sort="price", currency="usd") == ["Ant", "Cat", "Bee"]


def header(body: str, text: str) -> str:
    [cell] = [c for c in re.findall(r"<th[^>]*>.*?</th>", body, re.DOTALL) if f">{text}</a>" in c]
    return str(cell)


def test_the_headers_say_the_order_and_offer_the_other_one(client: Client) -> None:
    first = client.get("/copies/").content.decode()
    by_mana = client.get("/copies/", {"sort": "mana", "page": "1"}).content.decode()

    assert 'aria-sort="ascending"' in header(first, "Card")
    assert 'href="/copies/?sort=-name"' in header(first, "Card")
    assert "aria-sort" not in header(first, "Mana")
    assert 'href="/copies/?sort=mana"' in header(first, "Mana")
    assert 'aria-sort="ascending"' in header(by_mana, "Mana")
    # A new order starts at the first page.
    assert 'href="/copies/?sort=-mana"' in header(by_mana, "Mana")


def test_a_search_and_the_clear_link_keep_the_order(client: Client) -> None:
    body = client.get("/copies/", {"sort": "-price", "name": "a"}).content.decode()

    assert '<input type="hidden" name="sort" value="-price">' in body
    assert 'href="/copies/?sort=-price"' in body


def test_a_new_currency_starts_at_page_1_only_when_it_changes_the_order(client: Client) -> None:
    by_price = client.get("/copies/", {"sort": "price", "page": "2"}).content.decode()
    by_name = client.get("/copies/", {"page": "2"}).content.decode()

    assert 'href="/copies/?sort=price&amp;currency=usd"' in by_price
    assert 'href="/copies/?page=2&amp;currency=usd"' in by_name
