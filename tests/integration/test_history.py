"""Movement history and undo: the services and the pages at /history/ and /movements/."""

from decimal import Decimal
from uuid import UUID

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from catalog.services import CardData, load_cards
from collection.models import Copy, Location, Movement
from collection.services import UndoError, move_copies, rename_location, undo_movement

pytestmark = pytest.mark.django_db


def card(number: int, name: str) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=name,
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


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards([card(1, "Aaa Sentinel"), card(2, "Bbb Tidecaller")])


def place(name: str) -> Location:
    return Location.objects.get_or_create(name=name)[0]


def add(number: int = 1, location: str = "Box", quantity: int = 1) -> list[int]:
    copies = Copy.objects.bulk_create(
        Copy(
            card_id=UUID(int=number),
            location=place(location),
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for _ in range(quantity)
    )
    return [copy.pk for copy in copies]


def where(copy_ids: list[int]) -> list[str]:
    copies = Copy.objects.filter(pk__in=copy_ids).order_by("pk")
    return list(copies.values_list("location__name", flat=True))


def move(copy_ids: list[int], to: str) -> int:
    """Move and return the ID of the movement."""
    move_copies(copy_ids, new_location=to)
    return Movement.objects.latest("pk").pk


def latest() -> Movement:
    return Movement.objects.latest("pk")


# The service


def test_undo_sends_each_copy_back_to_its_own_origin() -> None:
    (first,) = add(1, "Box A")
    (second,) = add(2, "Box B")
    movement = move([first, second], "Deck")

    moved = undo_movement(movement)

    assert moved == 2
    assert where([first, second]) == ["Box A", "Box B"]
    assert Movement.objects.count() == 2
    assert latest().undoes == Movement.objects.get(pk=movement)


def test_undoing_an_undo_is_a_redo() -> None:
    copies = add(quantity=2)
    move(copies, "Deck")
    undo_movement(latest().pk)

    undo_movement(latest().pk)

    assert where(copies) == ["Deck", "Deck"]
    assert Movement.objects.count() == 3


def test_a_movement_cannot_be_undone_if_one_of_its_copies_moved_since() -> None:
    copies = add(quantity=2)
    movement = move(copies, "Deck")
    move(copies[:1], "Trade")

    with pytest.raises(UndoError, match="moved since"):
        undo_movement(movement)

    assert where(copies) == ["Trade", "Deck"]
    assert Movement.objects.count() == 2


def test_a_copy_that_came_back_still_counts_as_moved() -> None:
    copies = add()
    first = move(copies, "Deck")
    second = move(copies, "Box")
    third = move(copies, "Deck")

    for older in (first, second):
        with pytest.raises(UndoError, match="moved since"):
            undo_movement(older)
    undo_movement(third)

    assert where(copies) == ["Box"]


def test_the_same_undo_twice_is_recorded_once() -> None:
    copies = add()
    movement = move(copies, "Deck")
    undo_movement(movement)

    with pytest.raises(UndoError, match="already undone"):
        undo_movement(movement)

    assert where(copies) == ["Box"]
    assert Movement.objects.count() == 2


def test_moving_other_copies_does_not_block_an_undo() -> None:
    (first,) = add(1)
    (second,) = add(2)
    movement = move([first], "Deck")
    move([second], "Trade")

    undo_movement(movement)

    assert where([first, second]) == ["Box", "Trade"]


def test_an_unknown_movement_cannot_be_undone() -> None:
    with pytest.raises(UndoError, match="does not exist"):
        undo_movement(999_999)


# The history page


def history(client: Client, query: str = "") -> str:
    response = client.get(f"/history/{query}")
    assert response.status_code == 200
    return response.content.decode()


def undo_action(movement_id: int) -> str:
    return f'action="/movements/{movement_id}/undo/"'


def test_the_history_is_empty_at_first(client: Client) -> None:
    assert "No movements yet" in history(client)


def test_every_page_links_to_the_history(client: Client) -> None:
    assert 'href="/history/"' in client.get("/locations/").content.decode()


def test_the_history_is_newest_first_with_a_summary_of_each_origin(client: Client) -> None:
    first = add(1, "Box A", quantity=2)
    second = add(2, "Box B")
    older = move(first + second, "Deck")
    newer = move(second, "Trade")

    body = history(client)

    assert "2 copies, Box A → Deck" in body
    assert "1 copy, Box B → Deck" in body
    assert "1 copy, Deck → Trade" in body
    assert body.index(f'href="/movements/{newer}/"') < body.index(f'href="/movements/{older}/"')


def test_undo_is_offered_only_where_it_works(client: Client) -> None:
    copies = add()
    older = move(copies, "Deck")
    newer = move(copies, "Trade")

    body = history(client)

    assert undo_action(newer) in body
    assert f'aria-label="Undo movement {newer}"' in body
    assert undo_action(older) not in body
    assert "Copies moved since" in body
    assert "csrfmiddlewaretoken" in body


def test_an_undone_movement_says_so_and_its_undo_links_to_it(client: Client) -> None:
    copies = add()
    movement = move(copies, "Deck")
    undo_movement(movement)
    undo = latest().pk

    body = history(client)

    assert "Undone" in body
    assert f'Undoes <a href="/movements/{movement}/">movement {movement}</a>' in body
    assert undo_action(undo) in body
    assert undo_action(movement) not in body


def test_the_history_shows_current_location_names_escaped(client: Client) -> None:
    move(add(), "Deck")
    rename_location(place("Deck").pk, "<Elves>")

    body = history(client)

    assert "Box → &lt;Elves&gt;" in body
    assert "<Elves>" not in body


def test_the_history_is_paginated(client: Client) -> None:
    copies = add()
    for number in range(51):
        move(copies, "Deck" if number % 2 == 0 else "Box")

    assert 'href="/history/?page=2"' in history(client)
    assert "Page 2 of 2" in history(client, "?page=2")


def test_the_history_uses_the_same_queries_for_one_movement_or_many(client: Client) -> None:
    copies = add()
    move(copies, "Deck")
    with CaptureQueriesContext(connection) as one:
        history(client)

    for number in range(9):
        move(copies, "Box" if number % 2 == 0 else "Deck")
    with CaptureQueriesContext(connection) as many:
        history(client)

    assert len(many) == len(one)


# The detail page


def test_the_detail_page_groups_identical_copies(client: Client) -> None:
    movement = move(add(1, "Box", quantity=3) + add(2, "Box"), "Deck")

    body = client.get(f"/movements/{movement}/").content.decode()

    assert body.count("Aaa Sentinel") == 1
    assert "x3" in body
    assert "Bbb Tidecaller" in body
    assert "Box" in body and "Deck" in body


def test_the_rows_of_an_undo_are_ordered_by_destination(client: Client) -> None:
    # Created in the opposite order of their names, so that IDs do not give the answer away.
    last = add(1, "Zzz box")
    first = add(1, "Aaa box")
    move(last + first, "Deck")
    undo_movement(latest().pk)

    body = client.get(f"/movements/{latest().pk}/").content.decode()

    assert body.index("Aaa box") < body.index("Zzz box")


def test_an_unknown_movement_is_not_found(client: Client) -> None:
    assert client.get("/movements/999999/").status_code == 404


# Undo from the page


def test_the_button_undoes_and_says_what_moved(client: Client) -> None:
    copies = add(quantity=3)
    movement = move(copies, "Deck")

    response = client.post(f"/movements/{movement}/undo/", follow=True)

    assert response.redirect_chain == [("/history/", 302)]
    assert "3 copies moved back." in response.content.decode()
    assert where(copies) == ["Box", "Box", "Box"]


def test_an_old_button_shows_why_nothing_moved(client: Client) -> None:
    copies = add()
    movement = move(copies, "Deck")
    move(copies, "Trade")

    response = client.post(f"/movements/{movement}/undo/")

    assert response.status_code == 422
    assert "moved since" in response.content.decode()
    assert where(copies) == ["Trade"]


def test_undoing_an_unknown_movement_is_not_found(client: Client) -> None:
    assert client.post("/movements/999999/undo/").status_code == 404


def test_undo_only_accepts_posts(client: Client) -> None:
    movement = move(add(), "Deck")

    assert client.get(f"/movements/{movement}/undo/").status_code == 405


def test_an_undo_without_csrf_token_is_rejected() -> None:
    movement = move(add(), "Deck")
    client = Client(enforce_csrf_checks=True)

    response = client.post(f"/movements/{movement}/undo/")

    assert response.status_code == 403
    assert Movement.objects.count() == 1
