"""Bulk move: the service that records movements and the form on the copy list."""

import re
from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.models import Copy, Location, MovedCopy, Movement
from collection.services import MoveError, move_copies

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


def lines() -> list[tuple[int, str, str]]:
    return list(
        MovedCopy.objects.order_by("copy_id").values_list(
            "copy_id", "from_location__name", "to_location__name"
        )
    )


# The service


def test_copies_from_two_locations_make_one_movement() -> None:
    (first,) = add(1, "Box A")
    (second,) = add(2, "Box B")

    result = move_copies([first, second], location_id=place("Deck").pk)

    assert (result.moved, result.location_name) == (2, "Deck")
    assert where([first, second]) == ["Deck", "Deck"]
    assert Movement.objects.count() == 1
    assert lines() == [(first, "Box A", "Deck"), (second, "Box B", "Deck")]


def test_only_the_given_copies_move() -> None:
    copies = add(quantity=3)

    move_copies(copies[:1], new_location="Deck")

    assert where(copies) == ["Deck", "Box", "Box"]


def test_copies_already_there_are_skipped() -> None:
    (inside,) = add(location="Deck")
    (outside,) = add(location="Box")

    result = move_copies([inside, outside], location_id=place("Deck").pk)

    assert result.moved == 1
    assert lines() == [(outside, "Box", "Deck")]


def test_the_same_move_twice_is_recorded_once() -> None:
    copies = add(quantity=2)
    move_copies(copies, new_location="Deck")

    with pytest.raises(MoveError, match="already in Deck"):
        move_copies(copies, new_location="Deck")

    assert Movement.objects.count() == 1
    assert Location.objects.filter(name="Deck").count() == 1


def test_an_unknown_copy_moves_nothing() -> None:
    (known,) = add()

    with pytest.raises(MoveError, match="no longer exist"):
        move_copies([known, known + 1000], new_location="Deck")

    assert where([known]) == ["Box"]
    assert not Movement.objects.exists()
    assert not Location.objects.filter(name="Deck").exists()


def test_an_unknown_destination_moves_nothing() -> None:
    copies = add()

    with pytest.raises(MoveError, match="does not exist"):
        move_copies(copies, location_id=999_999)

    assert not Movement.objects.exists()


def test_a_new_name_is_trimmed_and_reuses_an_existing_location() -> None:
    copies = add()
    deck = place("Deck")

    move_copies(copies, new_location="  Deck ")

    assert Copy.objects.get(pk=copies[0]).location == deck


@pytest.mark.parametrize(("location_id", "new_location"), [(None, ""), (None, "   "), (1, "Deck")])
def test_exactly_one_destination_is_needed(location_id: int | None, new_location: str) -> None:
    copies = add()

    with pytest.raises(MoveError, match="destination"):
        move_copies(copies, location_id=location_id, new_location=new_location)

    assert not Movement.objects.exists()


def test_a_move_needs_copies() -> None:
    with pytest.raises(MoveError, match="No copies"):
        move_copies([], new_location="Deck")


# The form on the copy list


def row_value(copy_ids: list[int]) -> str:
    return ",".join(str(copy_id) for copy_id in copy_ids)


def move(client: Client, rows: list[list[int]], query: str = "", **fields: str) -> tuple[int, str]:
    """Submit the move form with whole rows ticked, unless a quantity says otherwise."""
    data: dict[str, str | list[str]] = {"row": [row_value(row) for row in rows]}
    for row in rows:
        data[f"quantity-{row[0]}"] = str(len(row))
    response = client.post(f"/movements/{query}", data | fields)
    return response.status_code, response.content.decode()


def test_each_row_sends_its_copies_and_starts_with_all_of_them(client: Client) -> None:
    copies = add(quantity=3)

    body = client.get("/copies/").content.decode()

    assert 'action="/movements/' in body
    assert f'value="{row_value(copies)}"' in body
    assert f'name="quantity-{copies[0]}"' in body
    assert 'value="3"' in body
    assert "csrfmiddlewaretoken" in body


def test_a_move_keeps_the_filters_and_says_what_moved_once(client: Client) -> None:
    copies = add(quantity=3)
    query = "?name=Sentinel&page=1"

    response = client.post(
        f"/movements/{query}",
        {"row": row_value(copies), f"quantity-{copies[0]}": "1", "new_location": "Deck"},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == f"/copies/{query}"
    assert where(copies) == ["Deck", "Box", "Box"]
    first = client.get(response.headers["Location"]).content.decode()
    assert "1 copy moved to Deck" in first
    assert 'role="status"' in first
    assert "1 copy moved to Deck" not in client.get("/copies/").content.decode()


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"new_location": ""}, "destination"),
        ({"new_location": "Deck", "location": "BOX"}, "destination"),
        ({"new_location": "Deck", "quantity": "0"}, "between 1 and 2"),
        ({"new_location": "Deck", "quantity": "3"}, "between 1 and 2"),
        ({"new_location": "Deck", "quantity": "x"}, "between 1 and 2"),
        ({"location": "BOX"}, "already in Box"),
    ],
)
def test_an_invalid_move_shows_an_error_and_moves_nothing(
    client: Client, fields: dict[str, str], error: str
) -> None:
    copies = add(quantity=2)
    box = str(place("Box").pk)
    data = {key: box if value == "BOX" else value for key, value in fields.items()}
    if "quantity" in data:
        data[f"quantity-{copies[0]}"] = data.pop("quantity")

    status, body = move(client, [copies], **data)

    assert status == 422
    assert error in body
    assert not Movement.objects.exists()
    assert not Location.objects.filter(name="Deck").exists()


@pytest.mark.parametrize("rows", [[], ["x"], ["1,,2"], ["9" * 30]])
def test_no_valid_row_is_an_error(client: Client, rows: list[str]) -> None:
    add()

    response = client.post("/movements/", {"row": rows, "new_location": "Deck"})

    assert response.status_code == 422
    assert not Movement.objects.exists()


def test_after_an_error_the_ticks_stay_and_links_point_to_the_list(client: Client) -> None:
    copies = add(quantity=3)

    response = client.post(
        "/movements/?name=Sentinel",
        {"row": row_value(copies), f"quantity-{copies[0]}": "2"},
    )
    body = response.content.decode()

    assert response.status_code == 422
    checkbox = re.search(rf'<input[^>]*value="{row_value(copies)}"[^>]*>', body)
    assert checkbox and "checked" in checkbox.group()
    assert 'value="2"' in body
    assert 'action="/copies/"' in body
    assert 'value="Sentinel"' in body


def test_page_links_after_an_error_point_to_the_list(client: Client) -> None:
    load_cards(card(number, f"Card {number:03}") for number in range(1, 102))
    for number in range(1, 102):
        add(number)

    body = client.post("/movements/", {}).content.decode()

    assert 'href="/copies/?page=2"' in body


def test_moving_only_accepts_posts(client: Client) -> None:
    assert client.get("/movements/").status_code == 405


def test_a_move_without_csrf_token_is_rejected() -> None:
    copies = add()
    client = Client(enforce_csrf_checks=True)

    response = client.post("/movements/", {"row": row_value(copies), "new_location": "Deck"})

    assert response.status_code == 403
    assert not Movement.objects.exists()


# A list that is out of date: Back, or a second tab


def test_a_copy_that_left_the_listed_location_is_not_moved() -> None:
    copies = add(quantity=2)
    box = place("Box").pk
    move_copies(copies, new_location="Deck")

    with pytest.raises(MoveError, match="no longer where"):
        move_copies(copies, new_location="Trade", expected_origins=dict.fromkeys(copies, box))

    assert where(copies) == ["Deck", "Deck"]
    assert Movement.objects.count() == 1
    assert not Location.objects.filter(name="Trade").exists()


def test_sending_a_move_twice_still_says_the_copies_are_there() -> None:
    copies = add()
    origins = dict.fromkeys(copies, place("Box").pk)
    move_copies(copies, new_location="Deck", expected_origins=origins)

    with pytest.raises(MoveError, match="already in Deck"):
        move_copies(copies, new_location="Deck", expected_origins=origins)


def test_the_form_rejects_a_row_from_an_old_list(client: Client) -> None:
    copies = add(quantity=2)
    box = str(place("Box").pk)
    listed = client.get("/copies/").content.decode()
    move_copies(copies, new_location="Deck")

    status, body = move(client, [copies], new_location="Trade", **{f"from-{copies[0]}": box})

    assert f'name="from-{copies[0]}" value="{box}"' in listed
    assert status == 422
    assert "no longer where" in body
    assert where(copies) == ["Deck", "Deck"]
    checkbox = re.search(rf'<input[^>]*value="{row_value(copies)}"[^>]*>', body)
    assert checkbox and "checked" not in checkbox.group()


def test_a_move_error_is_at_the_top_of_the_page(client: Client) -> None:
    add()

    _, body = move(client, [], new_location="Deck")

    # Below the filter form it was off screen, and the move looked like it did nothing.
    assert body.index("No copies are selected") < body.index('<form method="get"')
