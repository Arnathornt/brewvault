import threading
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import replace
from decimal import Decimal
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test import Client

from catalog.services import CardData, load_cards, missing_cards
from collection.models import Copy, Import, Location
from collection.services import (
    BoxChoice,
    BoxError,
    BoxesChanged,
    ImportResult,
    ImportRow,
    UnknownCards,
    add_copies,
    import_copies,
    preview_import,
    remove_copies,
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


def choices(rows: list[ImportRow], *binders: str, add_all: bool = False) -> list[BoxChoice]:
    """The named boxes, or all of them, each into the location with its name."""
    return [
        BoxChoice(box.binder, new_location=box.binder, add_all=add_all, seen=box.seen)
        for box in preview_import(rows)
        if not binders or box.binder in binders
    ]


def run(
    rows: list[ImportRow],
    sha256: str = "a" * 64,
    boxes: list[BoxChoice] | None = None,
    add_all: bool = False,
) -> ImportResult:
    return import_copies(
        rows,
        file_name="export.csv",
        sha256=sha256,
        boxes=choices(rows, add_all=add_all) if boxes is None else boxes,
    )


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


def test_the_same_file_again_adds_nothing(catalog: None) -> None:
    run([row(1)])

    result = run([row(1)])

    assert result.copies == 0
    assert stored() == (1, 1, 1)


def test_a_box_that_grew_adds_only_the_new_copies(catalog: None) -> None:
    run([row(1, quantity=3)])

    result = run([row(1, quantity=5), row(2)], sha256="b" * 64)

    assert result.copies == 3
    assert Copy.objects.filter(card_id=UUID(int=1)).count() == 5


def test_a_box_that_grew_can_add_everything(catalog: None) -> None:
    run([row(1)])

    result = run([row(1), row(2)], sha256="b" * 64, add_all=True)

    assert result.copies == 2
    assert Copy.objects.count() == 3


def test_identical_rows_are_counted_together(catalog: None) -> None:
    run([row(1, quantity=2)])

    result = run([row(1, quantity=2), row(1, quantity=2, line=3)], sha256="b" * 64)

    assert result.copies == 2


def test_a_moved_copy_counts_as_imported(catalog: None) -> None:
    run([row(1), row(2)])
    Copy.objects.update(location=Location.objects.create(name="Deck"))

    assert run([row(1), row(2)], sha256="b" * 64).copies == 0


def test_a_removed_copy_counts_as_imported(catalog: None) -> None:
    run([row(1)])
    remove_copies(Copy.objects.values_list("pk", flat=True), "sold")

    assert run([row(1)], sha256="b" * 64).copies == 0


def test_an_identical_card_in_another_box_is_added(catalog: None) -> None:
    run([row(1)])

    result = run([row(1, location="Box 2")], sha256="b" * 64)

    assert result.copies == 1
    assert Copy.objects.count() == 2


def test_the_destination_does_not_change_the_box(catalog: None) -> None:
    run([row(1)], boxes=[BoxChoice("Box 1", new_location="Shelf", seen=0)])

    assert Copy.objects.get().binder == "Box 1"
    assert run([row(1)], sha256="b" * 64).copies == 0


def test_a_copy_added_by_hand_has_no_box(catalog: None) -> None:
    add_copies(
        UUID(int=1),
        finish="normal",
        language="en",
        condition="near_mint",
        quantity=1,
        key=UUID(int=500),
        new_location="Box 1",
    )

    assert Copy.objects.get().binder == ""
    assert run([row(1)]).copies == 1


def test_a_card_corrected_in_both_apps_is_recognised(catalog: None) -> None:
    run([row(1)])
    Copy.objects.update(condition="played")

    assert run([replace(row(1), condition="played")], sha256="b" * 64).copies == 0


def test_a_card_corrected_only_here_is_added_again(catalog: None) -> None:
    run([row(1)])
    Copy.objects.update(condition="played")

    assert run([row(1)], sha256="b" * 64).copies == 1


def test_a_box_with_fewer_cards_removes_nothing(catalog: None) -> None:
    run([row(1, quantity=3)])

    result = run(
        [row(1, quantity=2)],
        sha256="b" * 64,
        boxes=[BoxChoice("Box 1", new_location="Elsewhere", seen=3)],
    )

    assert result == ImportResult(copies=0, new_locations=[])
    assert stored() == (3, 1, 1)


def test_only_the_chosen_boxes_are_added(catalog: None) -> None:
    rows = [row(1), row(2, location="Box 2"), row(3, location="Box 3")]

    result = run(rows, boxes=choices(rows, "Box 1", "Box 3"))

    assert result == ImportResult(copies=2, new_locations=["Box 1", "Box 3"])
    assert not Location.objects.filter(name="Box 2").exists()
    assert Import.objects.get().copy_count == 2


def test_a_box_can_go_to_an_existing_location(catalog: None) -> None:
    shelf = Location.objects.create(name="Shelf")

    result = run([row(1)], boxes=[BoxChoice("Box 1", location_id=shelf.pk, seen=0)])

    assert result.new_locations == []
    assert Copy.objects.get().location == shelf


def test_two_boxes_can_go_to_one_location(catalog: None) -> None:
    rows = [row(1), row(2, location="Box 2")]
    boxes = [BoxChoice(name, new_location="Shelf", seen=0) for name in ("Box 1", "Box 2")]

    result = run(rows, boxes=boxes)

    assert result.new_locations == ["Shelf"]
    assert Copy.objects.filter(location__name="Shelf").count() == 2


@pytest.mark.parametrize(
    "boxes",
    [
        [],
        [BoxChoice("No such box", new_location="Shelf", seen=0)],
        [BoxChoice("Box 1", seen=0)],
        [BoxChoice("Box 1", location_id=999_999, seen=0)],
        [BoxChoice("Box 1", location_id=1, new_location="Shelf", seen=0)],
        [
            BoxChoice("Box 1", new_location="Shelf", seen=0),
            BoxChoice("Box 2", location_id=999_999, seen=0),
        ],
    ],
)
def test_a_wrong_choice_stores_nothing(catalog: None, boxes: list[BoxChoice]) -> None:
    with pytest.raises(BoxError):
        run([row(1), row(2, location="Box 2")], boxes=boxes)

    assert stored() == (0, 0, 0)


def test_an_unknown_card_in_another_box_blocks_nothing(catalog: None) -> None:
    rows = [row(1), row(99, location="Box 2", line=3)]

    assert run(rows, boxes=choices(rows, "Box 1")).copies == 1


@pytest.mark.parametrize("add_all", [False, True])
def test_the_same_choices_sent_twice_add_once(catalog: None, add_all: bool) -> None:
    boxes = choices([row(1)], add_all=add_all)
    run([row(1)], boxes=boxes)

    with pytest.raises(BoxesChanged):
        run([row(1)], boxes=boxes)

    assert stored() == (1, 1, 1)


def test_the_preview_describes_each_box_and_stores_nothing(catalog: None) -> None:
    run([row(1, quantity=2)])
    before = stored()

    old, new = preview_import([row(1, quantity=2), row(2), row(3, location="Box 2", quantity=4)])

    assert (old.binder, old.copies, old.imported, old.new, old.seen) == ("Box 1", 3, 2, 1, 2)
    assert old.last_import_at == Import.objects.get().created_at
    assert old.warning
    assert (new.binder, new.copies, new.imported, new.new, new.seen) == ("Box 2", 4, 0, 4, 0)
    assert new.last_import_at is None
    assert not new.warning
    assert stored() == before


def test_a_new_box_that_is_half_owned_has_a_warning(catalog: None) -> None:
    run([row(1)])

    # Only one of the four normal copies is owned, and the foil one is a different copy.
    (few,) = preview_import([row(1, quantity=4, location="A"), row(1, finish="foil", location="A")])
    (half,) = preview_import([row(1, location="B"), row(2, location="B")])

    assert (few.owned, few.warning) == (1, False)
    assert (half.owned, half.warning) == (1, True)


def test_the_notices_count_only_the_added_copies(catalog: None) -> None:
    run([row(1)])
    rows = [
        replace(row(1, quantity=3), priced=True),
        replace(row(2, location="Box 2"), priced=True, marked=True),
    ]

    result = run(rows, sha256="b" * 64, boxes=choices(rows, "Box 1"))

    assert (result.priced_copies, result.marked_copies) == (2, 0)


@pytest.mark.django_db(transaction=True)
def test_two_imports_of_one_file_at_once_add_it_once(catalog: None) -> None:
    both_inside = threading.Barrier(2)

    def slow_missing_cards(ids: Iterable[UUID]) -> set[UUID]:
        # Without a lock both imports get here together. With it, the first one waits alone.
        with suppress(threading.BrokenBarrierError):
            both_inside.wait(timeout=2)
        return missing_cards(ids)

    outcomes: list[str] = []
    boxes = choices([row(1)])

    def attempt() -> None:
        try:
            run([row(1)], boxes=boxes)
            outcomes.append("imported")
        except BoxesChanged:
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


URL = "/imports/new/"


def boxes_file(*lines: tuple[str, int]) -> SimpleUploadedFile:
    """An export with one copy of a made-up card in each (binder, card number) line."""
    rows = [
        f"{binder},binder,Made-up Card {number},normal,1,{UUID(int=number)},near_mint,en,false"
        for binder, number in lines
    ]
    return SimpleUploadedFile("export.csv", "\n".join([HEADER, *rows]).encode(), "text/csv")


def form_data(response: Any) -> dict[str, Any]:
    """What a browser would send from the preview as it is."""
    formset = response.context["formset"]
    data: dict[str, Any] = {"sha256": response.context["sha256"]}
    for form in (formset.management_form, *formset):
        for field in form:
            value = field.value()
            if not (value is None or value is False or value == ""):
                data[field.html_name] = value
    return data


def send(client: Client, *numbers: int, **changes: Any) -> Any:
    """Preview a file and import it with what the page suggests, plus the changes."""
    data = form_data(client.post(URL, {"file": upload(*numbers)}))
    data.update({name.replace("__", "-"): value for name, value in changes.items()})
    return client.post(URL, {"file": upload(*numbers), **data})


def test_the_first_upload_adds_nothing(client: Client, catalog: None) -> None:
    response = client.post(URL, {"file": upload(1, 2)})

    assert response.status_code == 200
    body = response.content.decode()
    assert "Box &lt;1&gt;" in body
    assert 'name="box-0-ticked"' in body
    assert stored() == (0, 0, 0)


def test_the_page_imports_the_file_and_reports(client: Client, catalog: None) -> None:
    response = send(client, 1, 2)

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
    response = send(client, 99)

    assert response.status_code == 422
    body = response.content.decode()
    assert str(UUID(int=99)) in body
    assert "make refresh-catalog" in body


def test_a_box_imported_before_is_not_ticked(client: Client, catalog: None) -> None:
    send(client, 1)

    response = client.post(URL, {"file": upload(1)})

    assert "box-0-ticked" not in form_data(response)
    assert "Imported before" in response.content.decode()


def test_ticking_a_box_imported_before_can_add_it_all(client: Client, catalog: None) -> None:
    send(client, 1)

    response = send(client, 1, box__0__ticked="on", box__0__add="all")

    assert response.status_code == 200
    assert stored() == (4, 1, 2)


def test_ticking_nothing_is_an_error(client: Client, catalog: None) -> None:
    response = send(client, 1, box__0__ticked="")

    assert response.status_code == 422
    assert "Tick at least one box" in response.content.decode()
    assert stored() == (0, 0, 0)


def test_only_the_ticked_box_is_imported(client: Client, catalog: None) -> None:
    lines = ("Red", 1), ("Blue", 2)
    data = form_data(client.post(URL, {"file": boxes_file(*lines)}))
    del data["box-0-ticked"]

    client.post(URL, {"file": boxes_file(*lines), **data})

    assert list(Copy.objects.values_list("location__name", flat=True)) == ["Blue"]


def test_an_existing_location_replaces_the_suggested_name(client: Client, catalog: None) -> None:
    shelf = Location.objects.create(name="Shelf")

    send(client, 1, box__0__location=str(shelf.pk))

    assert set(Copy.objects.values_list("location__name", flat=True)) == {"Shelf"}
    assert Location.objects.count() == 1


def test_a_typed_name_replaces_the_suggested_location(client: Client, catalog: None) -> None:
    # The location with the name of the box is preselected.
    Location.objects.create(name="Box <1>")

    send(client, 1, box__0__new_location="Shelf")

    assert set(Copy.objects.values_list("location__name", flat=True)) == {"Shelf"}


def test_a_box_without_a_destination_is_an_error(client: Client, catalog: None) -> None:
    response = send(client, 1, box__0__new_location="")

    assert response.status_code == 422
    assert "Choose a location or type a new one" in response.content.decode()
    assert stored() == (0, 0, 0)


def test_another_file_is_previewed_and_not_imported(client: Client, catalog: None) -> None:
    data = form_data(client.post(URL, {"file": upload(1)}))

    response = client.post(URL, {"file": upload(2), **data})

    assert response.status_code == 200
    assert "different file" in response.content.decode()
    assert response.context["sha256"] != data["sha256"]
    assert stored() == (0, 0, 0)


def test_the_page_rejects_a_post_without_a_csrf_token() -> None:
    client = Client(enforce_csrf_checks=True)

    response = client.post("/imports/new/", {"file": upload(1)})

    assert response.status_code == 403


def test_an_import_sent_twice_adds_once(client: Client, catalog: None) -> None:
    data = form_data(client.post(URL, {"file": upload(1)}))

    first = client.post(URL, {"file": upload(1), **data})
    second = client.post(URL, {"file": upload(1), **data})

    assert (first.status_code, second.status_code) == (200, 422)
    assert "Nothing was added" in second.content.decode()
    assert stored() == (2, 1, 1)


def test_an_absurd_number_is_refused(client: Client, catalog: None) -> None:
    response = send(client, 1, box__0__seen="9" * 5000)

    assert response.status_code == 422
    assert stored() == (0, 0, 0)


def test_a_file_with_many_boxes_can_be_imported(client: Client, catalog: None) -> None:
    lines = [(f"Box {number}", 1) for number in range(300)]
    data = form_data(client.post(URL, {"file": boxes_file(*lines)}))

    response = client.post(URL, {"file": boxes_file(*lines), **data})

    assert response.status_code == 200
    assert Copy.objects.count() == 300


def test_adding_all_of_an_unticked_box_is_an_error(client: Client, catalog: None) -> None:
    send(client, 1)

    response = send(client, 1, box__0__add="all")

    assert response.status_code == 422
    assert "Tick the box to add its copies" in response.content.decode()
    assert stored() == (2, 1, 1)
