"""Price snapshots (ADR 0005, ADR 0018): the service and the command."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from catalog.models import CatalogLoad
from catalog.services import CardData, load_cards
from collection.models import Copy, Location, PriceSnapshot
from collection.services import SnapshotError, SnapshotResult, take_price_snapshot

pytestmark = pytest.mark.django_db

NOON = datetime(2026, 3, 15, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop the clock, so a test that runs across midnight does not see two different days."""
    monkeypatch.setattr(timezone, "now", lambda: NOON)


def card(number: int, *, eur: str | None = "1.00") -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=f"Card {number}",
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=str(number),
        price_usd=Decimal("2.00"),
        price_usd_foil=Decimal("3.00"),
        price_usd_etched=Decimal("4.00"),
        price_eur=None if eur is None else Decimal(eur),
        price_eur_foil=Decimal("5.00"),
    )


def add(number: int, quantity: int = 1) -> None:
    location, _ = Location.objects.get_or_create(name="Box")
    Copy.objects.bulk_create(
        Copy(
            card_id=UUID(int=number),
            location=location,
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for _ in range(quantity)
    )


def age_last_load(age: timedelta) -> None:
    CatalogLoad.objects.update(loaded_at=timezone.now() - age)


def test_it_stores_the_five_prices_of_each_owned_card_once() -> None:
    load_cards([card(1), card(2)])  # card 2 is not owned
    add(1, quantity=3)

    result = take_price_snapshot()

    today = timezone.now().date()
    assert result == SnapshotResult(day=today, cards=1, missing=0)
    snapshot = PriceSnapshot.objects.get()
    assert (snapshot.card_id, snapshot.day) == (UUID(int=1), today)
    assert snapshot.price_eur == Decimal("1.00")
    assert snapshot.price_eur_foil == Decimal("5.00")
    assert snapshot.price_usd == Decimal("2.00")
    assert snapshot.price_usd_foil == Decimal("3.00")
    assert snapshot.price_usd_etched == Decimal("4.00")


def test_a_card_without_a_price_still_gets_a_row() -> None:
    load_cards([card(1, eur=None)])
    add(1)

    take_price_snapshot()

    assert PriceSnapshot.objects.get().price_eur is None


def test_running_it_again_the_same_day_replaces_the_prices() -> None:
    load_cards([card(1)])
    add(1)
    take_price_snapshot()
    load_cards([card(1, eur="9.00")])

    take_price_snapshot()

    assert PriceSnapshot.objects.get().price_eur == Decimal("9.00")


def test_another_day_adds_a_row() -> None:
    load_cards([card(1)])
    add(1)
    take_price_snapshot()
    PriceSnapshot.objects.update(day=timezone.now().date() - timedelta(days=1))

    take_price_snapshot()

    assert PriceSnapshot.objects.count() == 2


def test_a_missing_card_is_skipped_and_counted() -> None:
    load_cards([card(1), card(2)])
    add(1)
    add(2)
    load_cards([card(1)])

    result = take_price_snapshot()

    assert (result.cards, result.missing) == (1, 1)
    assert PriceSnapshot.objects.get().card_id == UUID(int=1)


def test_it_refuses_when_the_catalog_was_never_loaded() -> None:
    with pytest.raises(SnapshotError, match="never been loaded"):
        take_price_snapshot()


def test_it_refuses_old_prices_and_stores_nothing() -> None:
    load_cards([card(1)])
    add(1)
    age_last_load(timedelta(hours=25))

    with pytest.raises(SnapshotError, match="more than 24 hours"):
        take_price_snapshot()

    assert not PriceSnapshot.objects.exists()


def test_it_accepts_a_load_of_less_than_a_day_ago() -> None:
    load_cards([card(1)])
    add(1)
    age_last_load(timedelta(hours=23))

    assert take_price_snapshot().cards == 1


def test_the_command_reports_what_it_stored(capsys: pytest.CaptureFixture[str]) -> None:
    load_cards([card(1), card(2)])
    add(1)
    add(2)
    load_cards([card(1)])

    call_command("take_price_snapshot")

    out = capsys.readouterr().out
    assert f"{timezone.now().date().isoformat()}: prices of 1 card stored" in out
    assert "1 skipped" in out


def test_the_command_reports_a_refusal_as_an_error() -> None:
    with pytest.raises(CommandError, match="refresh_catalog"):
        call_command("take_price_snapshot")
