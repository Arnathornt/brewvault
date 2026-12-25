import threading
from collections.abc import Iterable
from contextlib import suppress
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test import Client

from catalog.services import CardData, load_cards, missing_cards
from collection.models import Copy, Import, Location
from collection.services import (
    ConfirmationRequired,
    ImportResult,
    ImportRow,
    UnknownCards,
    import_copies,
)

pytestmark = pytest.mark.django_db


def card(number: int) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=f"Made-up Card {number}",
        lang="en",
        type_line="Creature",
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


def row(
    number: int = 1,
    quantity: int = 1,
    location: str = "Box 1",
    finish: str = "normal",
    line: int = 2,
) -> ImportRow:
    return ImportRow(
        line=line,
        name=f"Made-up Card {number}",
        scryfall_id=UUID(int=number),
        finish=finish,
        language="en",
        condition="near_mint",
        location=location,
        quantity=quantity,
    )


def run(rows: list[ImportRow], sha256: str = "a" * 64, confirmed: bool = False) -> ImportResult:
    return import_copies(rows, file_name="export.csv", sha256=sha256, confirmed=confirmed)


def stored() -> tuple[int, int, int]:
    return Copy.objects.count(), Location.objects.count(), Import.objects.count()


@pytest.fixture
def catalog() -> None:
    load_cards(card(number) for number in range(1, 11))


def test_missing_cards_names_the_ids_that_are_not_in_the_catalog(catalog: None) -> None:
    assert missing_cards([UUID(int=1), UUID(int=99), UUID(int=99)]) == {UUID(int=99)}


def test_adds_one_copy_per_unit_with_its_location_and_origin(catalog: None) -> None:
    result = run([row(1, quantity=3), row(1, location="Box 2", finish="foil")])

    assert result == ImportResult(copies=4, new_locations=["Box 1", "Box 2"])
    assert Copy.objects.filter(location__name="Box 1", finish="normal").count() == 3
    assert Copy.objects.get(location__name="Box 2").finish == "foil"
    imported = Import.objects.get()
    assert (imported.file_name, imported.sha256, imported.copy_count) == ("export.csv", "a" * 64, 4)
    assert Copy.objects.filter(origin=imported).count() == 4


def test_reuses_an_existing_location(catalog: None) -> None:
    run([row(1)])

    result = run([row(2)], sha256="b" * 64)

    assert result == ImportResult(copies=1, new_locations=[])
    assert Location.objects.count() == 1


def test_an_unknown_card_stores_nothing(catalog: None) -> None:
    with pytest.raises(UnknownCards) as error:
        run([row(1), row(99, line=3)])

    assert [unknown.line for unknown in error.value.rows] == [3]
    assert stored() == (0, 0, 0)


def test_a_database_error_stores_nothing(catalog: None) -> None:
    with pytest.raises(IntegrityError):
        run([row(1), row(2, location="Box 2", finish="shiny")])

    assert stored() == (0, 0, 0)


def test_the_same_file_asks_for_confirmation(catalog: None) -> None:
    run([row(1)])

    with pytest.raises(ConfirmationRequired) as warning:
        run([row(1)])

    assert warning.value.already_imported
    assert stored() == (1, 1, 1)

    run([row(1)], confirmed=True)

    assert stored() == (2, 1, 2)


def test_a_full_export_with_new_cards_asks_for_confirmation(catalog: None) -> None:
    run([row(1), row(2)])

    with pytest.raises(ConfirmationRequired) as warning:
        run([row(1), row(2), row(3), row(4)], sha256="b" * 64)

    assert not warning.value.already_imported
    assert (warning.value.owned, warning.value.total) == (2, 4)
    assert stored() == (2, 1, 1)


def test_copies_moved_to_another_location_still_overlap(catalog: None) -> None:
    run([row(1), row(2)])
    Copy.objects.update(location=Location.objects.create(name="Deck"))

    with pytest.raises(ConfirmationRequired):
        run([row(1), row(2)], sha256="b" * 64)


def test_a_new_box_with_few_matches_needs_no_confirmation(catalog: None) -> None:
    run([row(1), row(2)])

    result = run([row(1), row(3), row(4)], sha256="b" * 64)

    assert result.copies == 3


def test_the_overlap_counts_quantities_and_finishes(catalog: None) -> None:
    run([row(1)])

    # Only one of the four normal copies is owned, and the foil one is a different copy.
    result = run([row(1, quantity=4), row(1, finish="foil")], sha256="b" * 64)

    assert result.copies == 5


@pytest.mark.django_db(transaction=True)
def test_two_imports_of_one_file_at_once_add_it_once(catalog: None) -> None:
    both_inside = threading.Barrier(2)

    def slow_missing_cards(ids: Iterable[UUID]) -> set[UUID]:
        # Without a lock both imports get here together. With it, the first one waits alone.
        with suppress(threading.BrokenBarrierError):
            both_inside.wait(timeout=2)
        return missing_cards(ids)

    outcomes: list[str] = []

    def attempt() -> None:
        try:
            run([row(1)])
            outcomes.append("imported")
        except ConfirmationRequired:
            outcomes.append("warned")
        finally:
            connection.close()

    with patch("collection.services.missing_cards", slow_missing_cards):
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

    assert sorted(outcomes) == ["imported", "warned"]
    assert stored() == (1, 1, 1)


HEADER = "Binder Name,Binder Type,Name,Foil,Quantity,Scryfall ID,Condition,Language,Misprint"


def upload(*numbers: int, name: str = "export.csv") -> SimpleUploadedFile:
    lines = [
        f"Box <1>,binder,Made-up Card {number},normal,2,{UUID(int=number)},near_mint,en,true"
        for number in numbers
    ]
    return SimpleUploadedFile(name, "\n".join([HEADER, *lines]).encode(), "text/csv")


def test_the_page_shows_the_form(client: Client) -> None:
    response = client.get("/imports/new/")

    assert response.status_code == 200
    body = response.content.decode()
    assert 'type="file"' in body
    assert "csrfmiddlewaretoken" in body


def test_the_page_imports_the_file_and_reports(client: Client, catalog: None) -> None:
    response = client.post("/imports/new/", {"file": upload(1, 2)})

    assert response.status_code == 200
    body = response.content.decode()
    assert "4 copies added" in body
    assert "Box &lt;1&gt;" in body
    assert "4 copies were marked as misprint or altered" in body
    assert stored() == (4, 1, 1)


def test_the_page_rejects_an_invalid_file(client: Client) -> None:
    file = SimpleUploadedFile("export.csv", b"not,a,manabox,export\n1,2,3,4\n")

    response = client.post("/imports/new/", {"file": file})

    assert response.status_code == 422
    assert "Missing columns" in response.content.decode()
    assert stored() == (0, 0, 0)


def test_the_page_lists_unknown_cards(client: Client, catalog: None) -> None:
    response = client.post("/imports/new/", {"file": upload(99)})

    assert response.status_code == 422
    body = response.content.decode()
    assert str(UUID(int=99)) in body
    assert "make refresh-catalog" in body


def test_the_page_asks_before_importing_a_file_again(client: Client, catalog: None) -> None:
    client.post("/imports/new/", {"file": upload(1)})

    warning = client.post("/imports/new/", {"file": upload(1)})

    assert warning.status_code == 422
    assert "Import anyway" in warning.content.decode()
    sha256 = Import.objects.get().sha256
    assert f'value="{sha256}"' in warning.content.decode()

    confirmed = client.post("/imports/new/", {"file": upload(1), "confirm": sha256})

    assert confirmed.status_code == 200
    assert stored() == (4, 1, 2)


def test_a_confirmation_does_not_cover_another_file(client: Client, catalog: None) -> None:
    client.post("/imports/new/", {"file": upload(1)})
    client.post("/imports/new/", {"file": upload(2)})
    first_sha256 = Import.objects.earliest("id").sha256

    response = client.post("/imports/new/", {"file": upload(2), "confirm": first_sha256})

    assert response.status_code == 422
    assert stored() == (4, 1, 2)


def test_the_page_rejects_a_post_without_a_csrf_token() -> None:
    client = Client(enforce_csrf_checks=True)

    response = client.post("/imports/new/", {"file": upload(1)})

    assert response.status_code == 403


def test_a_confirmation_sent_twice_imports_once(client: Client, catalog: None) -> None:
    client.post("/imports/new/", {"file": upload(1)})
    warning = client.post("/imports/new/", {"file": upload(1)})
    data = {
        "confirm": warning.context["sha256"],
        "imports_before": str(warning.context["warning"].imports_before),
    }

    first = client.post("/imports/new/", {"file": upload(1), **data})
    second = client.post("/imports/new/", {"file": upload(1), **data})

    assert (first.status_code, second.status_code) == (200, 422)
    assert stored() == (4, 1, 2)
    assert 'name="imports_before" value="2"' in second.content.decode()


def test_the_repeated_file_warning_says_what_was_already_added(
    client: Client, catalog: None
) -> None:
    client.post("/imports/new/", {"file": upload(1)})

    body = client.post("/imports/new/", {"file": upload(1)}).content.decode()

    assert "This file was already imported: 2 copies were added on" in body
    assert "Nothing was imported yet" not in body


def test_an_absurd_import_number_is_ignored(client: Client, catalog: None) -> None:
    response = client.post("/imports/new/", {"file": upload(1), "imports_before": "9" * 5000})

    assert response.status_code == 200
