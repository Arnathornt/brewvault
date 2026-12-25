"""The shared layout and the readable values of the design slice."""

from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Copy, Location

pytestmark = pytest.mark.django_db


def card(number: int, collector_number: str) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name="Same Name",
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=collector_number,
        price_usd=Decimal("2.00"),
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=Decimal("1.00"),
        price_eur_foil=None,
    )


def own(*numbers: str) -> None:
    load_cards([card(index, number) for index, number in enumerate(numbers, start=1)])
    location = Location.objects.create(name="Box")
    Copy.objects.bulk_create(
        Copy(
            card_id=UUID(int=index),
            location=location,
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for index in range(1, len(numbers) + 1)
    )


@pytest.mark.parametrize(
    ("url", "section"),
    [
        ("/copies/", "/copies/"),
        ("/locations/", "/locations/"),
        ("/history/", "/history/"),
        ("/imports/new/", "/imports/new/"),
    ],
)
def test_every_page_has_the_style_and_marks_its_section(
    client: Client, url: str, section: str
) -> None:
    body = client.get(url).content.decode()

    assert 'href="/static/app.css"' in body
    assert body.count('aria-current="page"') == 1
    assert f'href="{section}" aria-current="page"' in body


def test_a_card_page_belongs_to_the_copies_section(client: Client) -> None:
    own("1")

    body = client.get(f"/cards/{UUID(int=1)}/").content.decode()

    assert 'href="/copies/" aria-current="page"' in body


def test_the_copy_list_writes_values_in_words(client: Client) -> None:
    own("1")

    body = client.get("/copies/").content.decode()

    assert "Near mint" in body
    assert "€1.00" in body
    assert "$2.00" in body


def test_collector_numbers_sort_as_numbers(client: Client) -> None:
    own("100", "9", "10")

    body = client.get("/copies/").content.decode()

    positions = [body.index(f">{number}</td>") for number in ("9", "10", "100")]
    assert positions == sorted(positions)


def test_the_home_page_goes_to_the_copies(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/copies/"


def test_each_colour_filter_has_its_mana_symbol(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    for symbol in "WUBRGC":
        assert f'src="https://svgs.scryfall.io/card-symbols/{symbol}.svg" alt=""' in body
