"""Copies that leave the collection (ADR 0024), and how they come back."""

from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Addition, Copy, Location, Movement, Removal
from collection.services import (
    BoxChoice,
    EditError,
    ImportRow,
    MoveError,
    RemoveError,
    add_copies,
    bring_back_copies,
    count_copies,
    edit_copies,
    import_copies,
    last_additions,
    list_copies,
    list_locations,
    list_removed_copies,
    move_copies,
    owned_sets,
    remove_copies,
    take_price_snapshot,
    undo_addition,
    undo_movement,
)

pytestmark = pytest.mark.django_db

GRIFFIN = UUID(int=1)


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards(
        [
            CardData(
                scryfall_id=GRIFFIN,
                oracle_id=UUID(int=101),
                name="Made-up Griffin",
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
                price_eur=Decimal("1.00"),
                price_eur_foil=None,
            )
        ]
    )


def add(quantity: int = 1) -> list[int]:
    box = Location.objects.get_or_create(name="Box")[0]
    copies = Copy.objects.bulk_create(
        Copy(card_id=GRIFFIN, location=box, finish="normal", language="en", condition="near_mint")
        for _ in range(quantity)
    )
    return [copy.pk for copy in copies]


def owned() -> list[int]:
    return sorted(Copy.objects.filter(removal__isnull=True).values_list("pk", flat=True))


def where(copy_id: int) -> str:
    return Copy.objects.get(pk=copy_id).location.name


# Removing


def test_removing_records_the_reason_and_deletes_nothing() -> None:
    first, second, third = add(quantity=3)

    assert remove_copies([first], "sold") == 1

    assert Copy.objects.count() == 3
    assert owned() == [second, third]
    removal = Removal.objects.get()
    assert removal.reason == "sold"
    assert Copy.objects.get(pk=first).removal == removal


def test_a_copy_that_moved_can_be_removed_and_its_movement_still_shows_it(client: Client) -> None:
    copies = add()
    move_copies(copies, new_location="Deck")

    remove_copies(copies, "mistake")

    assert owned() == []
    assert (
        "Made-up Griffin" in client.get(f"/movements/{Movement.objects.get().pk}/").content.decode()
    )


def test_a_copy_is_removed_once() -> None:
    copies = add()
    remove_copies(copies, "sold")

    with pytest.raises(RemoveError, match="no longer"):
        remove_copies(copies, "lost")

    assert Removal.objects.get().reason == "sold"


@pytest.mark.parametrize(("copy_ids", "reason"), [([], "sold"), (None, "stolen")])
def test_a_removal_needs_copies_and_a_known_reason(copy_ids: list[int] | None, reason: str) -> None:
    ids = add() if copy_ids is None else copy_ids

    with pytest.raises(RemoveError):
        remove_copies(ids, reason)

    assert not Removal.objects.exists()


# A removed copy is not in any part of the collection


@pytest.fixture
def sold() -> list[int]:
    copies = add()
    remove_copies(copies, "sold")
    return copies


def test_not_in_the_list_or_its_total(sold: list[int]) -> None:
    assert list(list_copies([])) == []
    assert count_copies([]) == 0


def test_not_in_the_set_filter(sold: list[int]) -> None:
    assert owned_sets() == []


def test_not_in_the_location_counts(sold: list[int]) -> None:
    assert [location.copies for location in list_locations()] == [0]


def test_not_on_the_card_page(client: Client, sold: list[int]) -> None:
    assert "You own no copies" in client.get(f"/cards/{GRIFFIN}/").content.decode()


def test_not_in_the_price_snapshot(sold: list[int]) -> None:
    assert take_price_snapshot().cards == 0


def test_not_counted_as_owned_by_an_import(sold: list[int]) -> None:
    row = ImportRow(2, "Made-up Griffin", GRIFFIN, "normal", "en", "near_mint", "Box", 1)

    box = BoxChoice("Box", new_location="Box", seen=0)

    result = import_copies([row], file_name="x.csv", sha256="a" * 64, boxes=[box])

    assert result.copies == 1


def test_cannot_be_moved_or_edited(sold: list[int]) -> None:
    with pytest.raises(MoveError, match="no longer"):
        move_copies(sold, new_location="Deck")
    with pytest.raises(EditError, match="no longer"):
        edit_copies(sold, condition="played")


# Bringing back


def test_a_copy_comes_back_to_its_last_location() -> None:
    copies = add()
    move_copies(copies, new_location="Deck")
    remove_copies(copies, "lost")

    assert bring_back_copies(copies) == 1

    assert owned() == copies
    assert where(copies[0]) == "Deck"


def test_one_of_several_copies_can_come_back() -> None:
    first, second = add(quantity=2)
    remove_copies([first, second], "traded")

    bring_back_copies([second])

    assert owned() == [second]


def test_only_a_removed_copy_can_come_back() -> None:
    with pytest.raises(RemoveError, match="not removed"):
        bring_back_copies(add())


def test_bringing_back_needs_copies() -> None:
    with pytest.raises(RemoveError, match="No copies"):
        bring_back_copies([])


def test_undoing_the_last_movement_updates_a_removed_copy() -> None:
    copies = add()
    move_copies(copies, new_location="Deck")
    remove_copies(copies, "sold")

    undo_movement(Movement.objects.get().pk)
    bring_back_copies(copies)

    assert where(copies[0]) == "Box"


def test_the_removed_copies_are_grouped_with_their_reason() -> None:
    first, second, third = add(quantity=3)
    remove_copies([first, second], "sold")
    remove_copies([third], "lost")

    rows = list(list_removed_copies())

    assert [(row["reason"], row["quantity"], row["location_name"]) for row in rows] == [
        ("lost", 1, "Box"),
        ("sold", 2, "Box"),
    ]


# Undoing an addition


def added(quantity: int = 2) -> int:
    add_copies(
        GRIFFIN,
        finish="normal",
        language="en",
        condition="near_mint",
        quantity=quantity,
        key=UUID(int=900),
        new_location="Box",
    )
    return Addition.objects.get().pk


def test_undoing_an_addition_also_after_a_move_and_an_edit() -> None:
    addition_id = added()
    ids = owned()
    move_copies(ids, new_location="Deck")
    edit_copies(ids, condition="played")

    assert undo_addition(addition_id) == 2

    assert owned() == []
    assert Removal.objects.get().reason == "mistake"
    assert list(last_additions()) == []


def test_undoing_an_addition_leaves_a_sold_copy_sold() -> None:
    addition_id = added()
    first, _ = owned()
    remove_copies([first], "sold")

    assert undo_addition(addition_id) == 1
    assert undo_addition(addition_id) == 0

    assert Copy.objects.get(pk=first).removal is not None
    assert sorted(Removal.objects.values_list("reason", flat=True)) == ["mistake", "sold"]


# The pages


def test_removing_from_the_page_returns_to_the_list(client: Client) -> None:
    copies = add()

    response = client.post(
        "/copies/remove/?name=Griffin", {"copies": str(copies[0]), "reason": "sold"}
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/copies/?name=Griffin"
    assert "1 copy removed" in client.get(response.headers["Location"]).content.decode()


def test_a_removal_without_reason_keeps_the_page(client: Client) -> None:
    copies = add()

    response = client.post("/copies/remove/", {"copies": str(copies[0])})

    assert response.status_code == 422
    assert f'name="copies" value="{copies[0]}"' in response.content.decode()
    assert owned() == copies


def test_the_removed_page_lists_and_brings_back(client: Client) -> None:
    copies = add(quantity=2)
    remove_copies(copies, "sold")

    listed = client.get("/removals/").content.decode()
    response = client.post(
        "/removals/", {"row": f"{copies[0]},{copies[1]}", f"quantity-{copies[0]}": "1"}
    )

    assert "Made-up Griffin" in listed
    assert "Sold" in listed
    assert response.status_code == 302
    assert response.headers["Location"] == "/removals/"
    assert owned() == [copies[0]]


def test_bringing_back_nothing_is_an_error(client: Client) -> None:
    response = client.post("/removals/", {})

    assert response.status_code == 422
    assert "No copies are selected" in response.content.decode()


def test_the_add_page_undoes_an_addition(client: Client) -> None:
    addition_id = added()

    listed = client.get("/copies/add/").content.decode()
    response = client.post(f"/additions/{addition_id}/undo/")

    assert f'action="/additions/{addition_id}/undo/' in listed
    assert response.status_code == 302
    assert response.headers["Location"] == "/copies/add/"
    assert owned() == []


@pytest.mark.parametrize("url", ["/copies/remove/", "/additions/1/undo/"])
def test_removing_only_accepts_posts(client: Client, url: str) -> None:
    assert client.get(url).status_code == 405


def test_bringing_back_stays_on_the_same_page(client: Client) -> None:
    copies = add()
    remove_copies(copies, "sold")

    listed = client.get("/removals/?page=2").content.decode()
    response = client.post(
        "/removals/?page=2", {"row": str(copies[0]), f"quantity-{copies[0]}": "1"}
    )

    assert 'action="/removals/?page=2"' in listed
    assert response.headers["Location"] == "/removals/?page=2"
