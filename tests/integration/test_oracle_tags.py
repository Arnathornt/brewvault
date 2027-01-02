"""Oracle tags: how they are loaded, filtered and shown (ADR 0027, ADR 0028)."""

import gzip
import json
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from django.core.management import CommandError, call_command
from django.test import Client, override_settings

from catalog.models import Card
from catalog.scryfall import ScryfallError
from catalog.services import CardData, TagLoadResult, find_tags, load_cards, load_tags
from catalog.tags import TagData
from collection.models import Copy, Location, Removal

pytestmark = pytest.mark.django_db

REMOVAL, SPOT, DRAW, UNOWNED = (UUID(int=number) for number in range(1, 5))


def card(number: int, name: str, oracle: int) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=oracle),
        name=name,
        lang="en",
        type_line="Instant",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=str(number),
        price_usd=None,
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=None,
        price_eur_foil=None,
    )


def tag(tag_id: UUID, name: str, *oracles: int, parent: UUID | None = None) -> TagData:
    return TagData(
        id=tag_id,
        name=name,
        slug=name.replace(" ", "-"),
        parent_ids=(parent,) if parent else (),
        oracle_ids=tuple(UUID(int=oracle) for oracle in oracles),
    )


TAGS = [
    tag(REMOVAL, "removal"),
    tag(SPOT, "spot removal", 101, 102, parent=REMOVAL),
    tag(DRAW, "draw", 102, 103),
    tag(UNOWNED, "lifegain", 104),
]


def add(card_number: int) -> Copy:
    place, _ = Location.objects.get_or_create(name="Box")
    return Copy.objects.create(
        card_id=UUID(int=card_number),
        location=place,
        finish="normal",
        language="en",
        condition="near_mint",
    )


@pytest.fixture(autouse=True)
def collection() -> None:
    load_cards(
        [
            card(1, "Made-up Bolt", 101),
            card(2, "Made-up Charm", 102),
            # Another printing of the same card by rules.
            card(3, "Made-up Charm", 102),
            card(4, "Made-up Study", 103),
            card(5, "Made-up Balm", 104),
        ]
    )
    load_tags(TAGS)
    for number in (1, 2, 3, 4):
        add(number)


def listed(client: Client, *tags: UUID) -> list[int]:
    response = client.get("/copies/", {"tag": [str(tag_id) for tag_id in tags]})
    assert response.status_code == 200
    return sorted(row["card_id"].int for row in response.context["rows"])


def offered(client: Client, query: str = "") -> list[str]:
    form = client.get(f"/copies/{query}").context["form"]
    return [name for _, name in form.fields["tag"].choices]


def test_a_tag_finds_every_printing_of_its_cards(client: Client) -> None:
    assert listed(client, SPOT) == [1, 2, 3]


def test_a_parent_tag_finds_the_cards_of_its_children(client: Client) -> None:
    assert listed(client, REMOVAL) == [1, 2, 3]


def test_with_two_tags_a_card_needs_both(client: Client) -> None:
    assert listed(client, REMOVAL, DRAW) == [2, 3]


def test_the_list_offers_only_the_tags_of_owned_cards(client: Client) -> None:
    assert offered(client) == ["draw", "removal", "spot removal"]


def test_removed_copies_do_not_offer_their_tags(client: Client) -> None:
    removal = Removal.objects.create(reason="sold")
    Copy.objects.filter(card_id=UUID(int=4)).update(removal=removal)
    Copy.objects.filter(card_id__in=[UUID(int=2), UUID(int=3)]).update(removal=removal)

    assert offered(client) == ["removal", "spot removal"]


def test_a_tag_of_no_owned_card_in_the_address_finds_nothing(client: Client) -> None:
    assert listed(client, UNOWNED) == []
    assert "lifegain" in offered(client, f"?tag={UNOWNED}")


@pytest.mark.parametrize("value", [str(UUID(int=99)), "ramp"])
def test_an_unknown_tag_is_an_error(client: Client, value: str) -> None:
    assert client.get("/copies/", {"tag": value}).status_code == 422


def test_a_second_load_replaces_tags_and_links(client: Client) -> None:
    result = load_tags([tag(DRAW, "card draw", 101)])

    assert result == TagLoadResult(tags=1, links=1)
    assert offered(client) == ["card draw"]
    assert listed(client, DRAW) == [1]
    assert client.get("/copies/", {"tag": str(SPOT)}).status_code == 422


def test_the_card_page_shows_its_own_tags_with_links(client: Client) -> None:
    body = client.get(f"/cards/{UUID(int=1)}/").content.decode()

    assert "Oracle tags" in body
    assert f"/copies/?tag={SPOT}" in body
    # Inherited from `spot removal`, so not shown.
    assert f"/copies/?tag={REMOVAL}" not in body


def test_a_card_without_tags_has_no_section_for_them(client: Client) -> None:
    load_tags([tag(DRAW, "draw", 103)])

    assert "Oracle tags" not in client.get(f"/cards/{UUID(int=1)}/").content.decode()


@contextmanager
def scryfall(tags: str | ScryfallError) -> Iterator[None]:
    """The command with made-up downloads: one card, and these tag lines or a failure."""
    line = {
        "id": str(UUID(int=50)),
        "oracle_id": str(UUID(int=150)),
        "name": "New card",
        "lang": "en",
        "games": ["paper"],
        "type_line": "Instant",
        "colors": [],
        "cmc": 1,
        "rarity": "common",
        "set": "tst",
        "set_name": "Test Set",
        "collector_number": "50",
        "prices": {},
    }

    def cards(destination: Path) -> None:
        destination.write_bytes(gzip.compress(json.dumps(line).encode()))

    def oracle_tags(destination: Path) -> None:
        if isinstance(tags, ScryfallError):
            raise tags
        destination.write_bytes(gzip.compress(tags.encode()))

    command = "catalog.management.commands.refresh_catalog"
    with (
        patch(f"{command}.download_default_cards", side_effect=cards),
        patch(f"{command}.download_oracle_tags", side_effect=oracle_tags),
    ):
        yield


def test_the_command_loads_cards_and_tags(
    client: Client, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = {
        "id": str(DRAW),
        "label": "draw",
        "slug": "draw",
        "parent_ids": [],
        "taggings": [{"oracle_id": str(UUID(int=101))}],
    }

    with scryfall(json.dumps(raw)):
        call_command("refresh_catalog")

    assert "1 oracle tags, 1 card links" in capsys.readouterr().out
    assert listed(client, DRAW) == [1]


@pytest.mark.parametrize("tags", [ScryfallError("Scryfall is down"), "not json\n", ""])
def test_when_the_tags_fail_the_cards_are_loaded_and_the_old_tags_stay(
    client: Client, tags: str | ScryfallError
) -> None:
    with scryfall(tags), pytest.raises(CommandError, match="not the oracle tags"):
        call_command("refresh_catalog")

    assert Card.objects.filter(pk=UUID(int=50)).exists()
    assert offered(client) == ["draw", "removal", "spot removal"]


@override_settings(DEBUG=True)
def test_the_sample_catalog_does_not_replace_loaded_tags(client: Client) -> None:
    call_command("load_sample_catalog")

    assert offered(client) == ["draw", "removal", "spot removal"]


@override_settings(DEBUG=True)
def test_the_sample_catalog_loads_its_tags_twice_without_other_ones() -> None:
    load_tags([])

    call_command("load_sample_catalog")
    call_command("load_sample_catalog")

    assert [name for _, name in find_tags([UUID("00000000-0000-4000-a000-000000000002")])] == [
        "spot removal"
    ]
