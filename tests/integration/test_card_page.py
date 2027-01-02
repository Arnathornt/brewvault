"""The card page at /cards/<id>/: current prices, owned copies and price history."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Copy, Location, PriceSnapshot

pytestmark = pytest.mark.django_db

CARD_ID = UUID(int=1)
URL = f"/cards/{CARD_ID}/"


def card(number: int = 1, name: str = "Aaa Sentinel") -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=name,
        lang="en",
        type_line="Creature — Human",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number="7",
        price_usd=Decimal("11.10"),
        price_usd_foil=Decimal("22.20"),
        price_usd_etched=None,
        price_eur=Decimal("33.30"),
        price_eur_foil=Decimal("44.40"),
    )


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards([card()])


def add(location: str, quantity: int = 1, card_id: UUID = CARD_ID) -> None:
    place, _ = Location.objects.get_or_create(name=location)
    Copy.objects.bulk_create(
        Copy(
            card_id=card_id,
            location=place,
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for _ in range(quantity)
    )


def snapshot(day: date, eur: str | None = "1.00") -> None:
    PriceSnapshot.objects.create(
        card_id=CARD_ID, day=day, price_eur=None if eur is None else Decimal(eur)
    )


def page(client: Client, query: str = "") -> str:
    response = client.get(f"{URL}{query}")
    assert response.status_code == 200
    return response.content.decode()


def test_it_shows_the_card_and_its_current_prices(client: Client) -> None:
    body = page(client)

    for text in ("Aaa Sentinel", "Test Set", "TST", "Creature — Human"):
        assert text in body
    for price in ("11.10", "22.20", "33.30", "44.40"):
        assert price in body
    assert "—" in body
    assert "old price" not in body


def test_it_shows_the_owned_copies_by_location(client: Client) -> None:
    add("Box A", quantity=3)
    add("Binder")
    load_cards([card(), card(2, "Bbb Tidecaller")])
    add("Elsewhere", card_id=UUID(int=2))

    body = page(client)

    assert "x3" in body
    assert body.count("Box A") == 1
    assert "Binder" in body
    assert "Elsewhere" not in body


def test_it_says_when_there_are_no_copies_or_snapshots(client: Client) -> None:
    body = page(client)

    assert "You own no copies of this card" in body
    assert "No price snapshots yet" in body


def test_the_history_is_newest_first(client: Client) -> None:
    snapshot(date(2026, 3, 1), eur="1.11")
    snapshot(date(2026, 3, 2), eur=None)

    body = page(client)

    assert body.index("2026-03-02") < body.index("2026-03-01")
    assert "1.11" in body
    assert "No price snapshots yet" not in body


def test_the_history_is_paginated(client: Client) -> None:
    for number in range(101):
        snapshot(date(2026, 1, 1) + timedelta(days=number))

    assert 'href="?page=2"' in page(client)
    assert "2026-01-01" in page(client, "?page=2")


def test_a_missing_card_has_an_old_price(client: Client) -> None:
    load_cards([card(2, "Bbb Tidecaller")])

    assert "old price" in page(client)


def test_the_name_is_escaped(client: Client) -> None:
    load_cards([card(name="<Odd> Sentinel")])

    body = page(client)

    assert "&lt;Odd&gt; Sentinel" in body
    assert "<Odd>" not in body


def test_an_unknown_card_is_not_found(client: Client) -> None:
    assert client.get(f"/cards/{UUID(int=999)}/").status_code == 404


def test_the_copy_list_links_to_the_card(client: Client) -> None:
    add("Box")

    assert f'<a href="{URL}">Aaa Sentinel</a>' in client.get("/copies/").content.decode()


def test_it_shows_the_rules_text_with_its_reminder_text_and_symbols(client: Client) -> None:
    load_cards([replace(card(), oracle_text="{T}: Draw a card. (Then think.)")])

    body = page(client)

    assert "Rules text" in body
    assert 'card-symbols/T.svg" alt="Tap"' in body
    assert ": Draw a card. (Then think.)" in body


def test_a_card_without_rules_text_has_no_section_for_it(client: Client) -> None:
    assert "Rules text" not in page(client)
