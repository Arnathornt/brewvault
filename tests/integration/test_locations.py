"""Locations: their services and the pages at /locations/."""

from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Copy, Location
from collection.services import (
    LocationNameError,
    create_location,
    list_locations,
    rename_location,
)

pytestmark = pytest.mark.django_db


def put_copies(location: Location, quantity: int) -> None:
    load_cards(
        [
            CardData(
                scryfall_id=UUID(int=1),
                oracle_id=UUID(int=101),
                name="Made-up Card",
                lang="en",
                type_line="Creature",
                colors=[],
                mana_value=Decimal("1.0"),
                rarity="common",
                set_code="tst",
                set_name="Test Set",
                collector_number="1",
                price_usd=None,
                price_usd_foil=None,
                price_usd_etched=None,
                price_eur=None,
                price_eur_foil=None,
            )
        ]
    )
    Copy.objects.bulk_create(
        Copy(
            card_id=UUID(int=1),
            location=location,
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for _ in range(quantity)
    )


def names() -> list[str]:
    return [location.name for location in Location.objects.order_by("name")]


def test_locations_are_listed_by_name_with_their_copies() -> None:
    put_copies(create_location("Deck"), 2)
    create_location("Box")

    assert [(location.name, location.copies) for location in list_locations()] == [
        ("Box", 0),
        ("Deck", 2),
    ]


def test_a_created_name_is_trimmed() -> None:
    assert create_location("  Deck ").name == "Deck"


@pytest.mark.parametrize("name", ["", "   ", "Deck", " Deck "])
def test_an_empty_or_used_name_is_not_created(name: str) -> None:
    create_location("Deck")

    with pytest.raises(LocationNameError):
        create_location(name)

    assert names() == ["Deck"]


def test_rename() -> None:
    location = create_location("Decks")

    rename_location(location.pk, " Elves ")

    assert names() == ["Elves"]


def test_renaming_to_its_own_name_changes_nothing() -> None:
    location = create_location("Deck")

    rename_location(location.pk, "Deck")

    assert names() == ["Deck"]


@pytest.mark.parametrize("name", ["", "Box"])
def test_an_empty_or_used_name_is_not_taken(name: str) -> None:
    location = create_location("Deck")
    create_location("Box")

    with pytest.raises(LocationNameError):
        rename_location(location.pk, name)

    assert names() == ["Box", "Deck"]


def test_the_page_lists_locations_with_links(client: Client) -> None:
    location = create_location("<Box>")
    put_copies(location, 2)

    body = client.get("/locations/").content.decode()

    assert "&lt;Box&gt;" in body
    assert "<Box>" not in body
    assert f'href="/copies/?location={location.pk}"' in body
    assert f'href="/locations/{location.pk}/"' in body
    assert 'href="/locations/"' in body


def test_the_page_creates_a_location(client: Client) -> None:
    response = client.post("/locations/", {"name": "Deck"}, follow=True)

    assert response.redirect_chain == [("/locations/", 302)]
    assert "Location Deck created" in response.content.decode()
    assert names() == ["Deck"]


def test_the_page_renames_a_location(client: Client) -> None:
    location = create_location("Decks")
    url = f"/locations/{location.pk}/"

    assert 'value="Decks"' in client.get(url).content.decode()
    response = client.post(url, {"name": "Elves"}, follow=True)

    assert response.redirect_chain == [("/locations/", 302)]
    assert "Decks renamed to Elves" in response.content.decode()
    assert names() == ["Elves"]


@pytest.mark.parametrize("name", ["", "Box", "x" * 201])
def test_the_pages_show_why_a_name_is_rejected(client: Client, name: str) -> None:
    location = create_location("Box")
    other = create_location("Deck")

    for url in ("/locations/", f"/locations/{other.pk}/"):
        response = client.post(url, {"name": name})

        assert response.status_code == 422
        assert 'class="errorlist' in response.content.decode()

    assert names() == [location.name, other.name]


@pytest.mark.parametrize("method", ["get", "post"])
def test_an_unknown_location_is_not_found(client: Client, method: str) -> None:
    response = getattr(client, method)("/locations/999999/", {"name": "Deck"})

    assert response.status_code == 404
