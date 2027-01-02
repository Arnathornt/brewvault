import dataclasses
import gzip
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from django.core.management import CommandError, call_command
from django.db import DataError
from django.utils import timezone

from catalog.models import Card
from catalog.scryfall import ScryfallError
from catalog.services import CardData, LoadResult, last_load_at, load_cards

pytestmark = pytest.mark.django_db


def card(number: int = 1, price_usd: str | None = "1.00") -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=f"Made-up Card {number}",
        lang="en",
        type_line="Creature — Griffin",
        colors=["W", "U"],
        mana_value=Decimal("3.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=str(number),
        price_usd=None if price_usd is None else Decimal(price_usd),
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=None,
        price_eur_foil=None,
    )


def test_stores_the_cards() -> None:
    result = load_cards([card(1), card(2)])

    assert result == LoadResult(new=2, changed=0, missing=0)
    stored = Card.objects.get(scryfall_id=UUID(int=1))
    assert stored.name == "Made-up Card 1"
    assert stored.colors == ["W", "U"]
    assert stored.price_usd == Decimal("1.00")
    assert stored.price_eur is None


def test_loading_twice_changes_nothing() -> None:
    load_cards([card(1), card(2)])

    result = load_cards([card(1), card(2)])

    assert result == LoadResult(new=0, changed=0, missing=0)
    assert Card.objects.count() == 2


def test_counts_only_the_cards_that_changed() -> None:
    load_cards([card(1), card(2)])

    result = load_cards([card(1, price_usd="2.50"), card(2), card(3)])

    assert result == LoadResult(new=1, changed=1, missing=0)
    assert Card.objects.get(scryfall_id=UUID(int=1)).price_usd == Decimal("2.50")


def test_a_price_that_disappears_becomes_empty() -> None:
    load_cards([card(1)])

    result = load_cards([card(1, price_usd=None)])

    assert result == LoadResult(new=0, changed=1, missing=0)
    assert Card.objects.get().price_usd is None


def test_a_card_missing_from_the_file_is_kept_and_counted() -> None:
    load_cards([card(1), card(2)])

    result = load_cards([card(1)])

    assert result == LoadResult(new=0, changed=0, missing=1)
    assert Card.objects.count() == 2


def missing_since(number: int) -> datetime | None:
    return Card.objects.get(scryfall_id=UUID(int=number)).missing_since


# All loads of a test share one transaction, so now() never moves. A date set in the past shows
# whether a later load overwrites it.
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)


def lose_card_2() -> None:
    load_cards([card(1), card(2)])
    load_cards([card(1)])
    Card.objects.filter(scryfall_id=UUID(int=2)).update(missing_since=LONG_AGO)


def test_a_card_is_marked_the_first_time_it_is_missing() -> None:
    load_cards([card(1), card(2)])
    assert missing_since(2) is None

    load_cards([card(1)])

    assert missing_since(2) is not None
    assert missing_since(1) is None
    assert Card.objects.get(scryfall_id=UUID(int=2)).price_usd == Decimal("1.00")


def test_a_card_that_is_still_missing_keeps_its_date() -> None:
    lose_card_2()

    result = load_cards([card(1)])

    assert result == LoadResult(new=0, changed=0, missing=1)
    assert missing_since(2) == LONG_AGO


def test_a_card_that_returns_with_the_same_data_is_unmarked() -> None:
    lose_card_2()

    result = load_cards([card(1), card(2)])

    assert result == LoadResult(new=0, changed=1, missing=0)
    assert missing_since(2) is None


def test_a_card_that_returns_with_another_price_is_unmarked() -> None:
    lose_card_2()

    result = load_cards([card(1), card(2, price_usd="4.00")])

    assert result == LoadResult(new=0, changed=1, missing=0)
    assert missing_since(2) is None
    assert Card.objects.get(scryfall_id=UUID(int=2)).price_usd == Decimal("4.00")


def test_a_failed_load_marks_nothing() -> None:
    load_cards([card(1), card(2)])

    # The count runs after the mark, so this load fails with card 2 already marked.
    with (
        patch("catalog.services._COUNT_MISSING", "SELECT 1 / 0"),
        pytest.raises(DataError),
    ):
        load_cards([card(1)])

    assert missing_since(2) is None


def test_a_failure_halfway_leaves_the_catalog_as_it_was() -> None:
    load_cards([card(1)])

    def broken() -> Iterator[CardData]:
        yield card(1, price_usd="9.99")
        yield card(2)
        raise RuntimeError("the file ended early")

    with pytest.raises(RuntimeError):
        load_cards(broken())

    assert Card.objects.get().price_usd == Decimal("1.00")


def test_a_card_repeated_in_one_load_is_rejected() -> None:
    repeated = dataclasses.replace(card(1), name="Another name")

    with pytest.raises(Exception, match="second time"):
        load_cards([card(1), repeated])

    assert Card.objects.count() == 0


def test_the_command_downloads_loads_and_reports(capsys: pytest.CaptureFixture[str]) -> None:
    line = (
        '{"id": "00000000-0000-0000-0000-000000000001", '
        '"oracle_id": "00000000-0000-0000-0000-00000000000a", "name": "Made-up Griffin", '
        '"lang": "en", "games": ["paper"], "type_line": "Creature", "colors": [], "cmc": 1.0, '
        '"rarity": "common", "set": "tst", "set_name": "Test Set", "collector_number": "1", '
        '"prices": {}}\n'
    )

    def fake_download(destination: Path) -> None:
        destination.write_bytes(gzip.compress(line.encode()))

    def fake_tags(destination: Path) -> None:
        tag = {"id": str(UUID(int=1)), "label": "ramp", "slug": "ramp", "taggings": []}
        destination.write_bytes(gzip.compress(json.dumps(tag | {"parent_ids": []}).encode()))

    command = "catalog.management.commands.refresh_catalog"
    with (
        patch(f"{command}.download_default_cards", side_effect=fake_download),
        patch(f"{command}.download_oracle_tags", side_effect=fake_tags),
    ):
        call_command("refresh_catalog")

    assert "1 new, 0 changed, 0 no longer in the file" in capsys.readouterr().out
    assert Card.objects.count() == 1


def test_the_command_reports_a_failed_download() -> None:
    target = "catalog.management.commands.refresh_catalog.download_default_cards"
    with (
        patch(target, side_effect=ScryfallError("Scryfall is down")),
        pytest.raises(CommandError, match="Scryfall is down"),
    ):
        call_command("refresh_catalog")


def test_a_load_records_when_it_happened() -> None:
    assert last_load_at() is None

    before = timezone.now()
    load_cards([card(1)])

    loaded_at = last_load_at()
    assert loaded_at is not None
    assert before <= loaded_at <= timezone.now()


def test_a_failed_load_is_not_recorded() -> None:
    repeated = dataclasses.replace(card(1), name="Another name")

    with pytest.raises(Exception, match="second time"):
        load_cards([card(1), repeated])

    assert last_load_at() is None


def test_stores_and_updates_the_finishes() -> None:
    load_cards([card(1)])
    assert Card.objects.get().finishes == []

    result = load_cards([dataclasses.replace(card(1), finishes=["foil"])])

    assert result == LoadResult(new=0, changed=1, missing=0)
    assert Card.objects.get().finishes == ["foil"]


def test_stores_and_updates_the_rules_text() -> None:
    first = dataclasses.replace(card(1), oracle_text="Reach (It blocks flying.)\nDraw a card.")
    load_cards([first])
    stored = Card.objects.get()
    assert stored.oracle_text == "Reach (It blocks flying.)\nDraw a card."
    assert stored.rules_text == "Reach\nDraw a card."

    assert load_cards([first]) == LoadResult(new=0, changed=0, missing=0)
    result = load_cards([dataclasses.replace(card(1), oracle_text="Haste (It attacks.)")])

    assert result == LoadResult(new=0, changed=1, missing=0)
    assert Card.objects.get().rules_text == "Haste"
