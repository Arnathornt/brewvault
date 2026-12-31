"""Adding copies by hand: the service and the page at /copies/add/."""

import re
import threading
from contextlib import suppress
from decimal import Decimal
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest
from django.db import IntegrityError, connection
from django.test import Client

from catalog.services import CardData, find_card, load_cards
from collection.models import Addition, Copy, Import, Location
from collection.services import AddError, AlreadyAdded, add_copies, last_additions

pytestmark = pytest.mark.django_db

URL = "/copies/add/"
GRIFFIN = UUID(int=1)
GOBLIN = UUID(int=2)


def card(number: int, name: str, finishes: list[str], set_code: str = "tst") -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name=name,
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code=set_code,
        set_name="Test Set",
        collector_number=str(number),
        price_usd=None,
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=Decimal("1.00"),
        price_eur_foil=Decimal("2.00"),
        finishes=finishes,
    )


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards(
        [
            card(1, "Made-up Griffin", ["normal", "foil"]),
            card(2, "Invented Goblin", ["foil"]),
            card(3, "Unknown Finishes", []),
        ]
    )


def add(card_id: UUID = GRIFFIN, **changes: Any) -> Any:
    values: dict[str, Any] = {
        "finish": "normal",
        "language": "en",
        "condition": "near_mint",
        "quantity": 1,
        "key": UUID(int=900),
        "new_location": "Box 1",
    }
    values.update(changes)
    return add_copies(card_id, **values)


def test_adds_the_copies_with_their_addition() -> None:
    result = add(quantity=3, finish="foil", language="es", condition="good")

    assert (result.added, result.card_name, result.location_name) == (3, "Made-up Griffin", "Box 1")
    copies = list(Copy.objects.all())
    assert len(copies) == 3
    assert {(c.card_id, c.finish, c.language, c.condition) for c in copies} == {
        (GRIFFIN, "foil", "es", "good")
    }
    assert {c.addition_id for c in copies} == {Addition.objects.get().pk}
    assert {c.origin_id for c in copies} == {None}


def test_adds_to_a_location_that_exists() -> None:
    box = Location.objects.create(name="Box 7")

    add(new_location="", location_id=box.pk)

    assert Copy.objects.get().location == box
    assert Location.objects.count() == 1


def test_a_new_name_that_is_in_use_is_that_location() -> None:
    Location.objects.create(name="Box 1")

    add(new_location="  Box 1 ")

    assert Location.objects.count() == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"finish": "etched"}, "finish"),
        ({"quantity": 0}, "between 1 and 100"),
        ({"quantity": 101}, "between 1 and 100"),
        ({"new_location": ""}, "location"),
        ({"new_location": "", "location_id": 999}, "location"),
    ],
)
def test_refuses_and_saves_nothing(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(AddError, match=message):
        add(**changes)

    assert not Copy.objects.exists()
    assert not Addition.objects.exists()
    assert not Location.objects.exists()


def test_refuses_a_card_that_is_not_in_the_catalog() -> None:
    with pytest.raises(AddError, match="catalog"):
        add(UUID(int=99))


def test_a_card_with_unknown_finishes_accepts_all_three() -> None:
    for number, finish in enumerate(["normal", "foil", "etched"]):
        add(UUID(int=3), finish=finish, key=UUID(int=number))

    assert Copy.objects.count() == 3


def test_the_same_key_adds_once() -> None:
    add()

    with pytest.raises(AlreadyAdded):
        add()

    assert Copy.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_the_same_form_sent_twice_at_once_adds_once() -> None:
    both_inside = threading.Barrier(2)

    def slow_find_card(card_id: UUID) -> Any:
        # Both requests get past the checks together.
        with suppress(threading.BrokenBarrierError):
            both_inside.wait(timeout=2)
        return find_card(card_id)

    outcomes: list[str] = []

    def attempt() -> None:
        try:
            add()
            outcomes.append("added")
        except AlreadyAdded:
            outcomes.append("repeated")
        finally:
            connection.close()

    with patch("collection.services.find_card", slow_find_card):
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

    assert sorted(outcomes) == ["added", "repeated"]
    assert Copy.objects.count() == 1


def test_a_copy_cannot_have_an_import_and_an_addition() -> None:
    add()
    origin = Import.objects.create(file_name="a.csv", sha256="0" * 64, copy_count=1)

    with pytest.raises(IntegrityError):
        Copy.objects.update(origin=origin)


def rows() -> list[tuple[str, str, int, str]]:
    return [
        (row["name"], row["finish"], row["quantity"], row["location_name"])
        for row in last_additions()
    ]


def test_the_last_additions_are_newest_first_and_at_most_ten() -> None:
    for number in range(11):
        add(key=UUID(int=number), quantity=number + 1)

    assert [quantity for _, _, quantity, _ in rows()] == list(range(11, 1, -1))


def test_an_addition_shows_where_its_copies_are_now() -> None:
    add(quantity=3)
    elsewhere = Location.objects.create(name="Shelf")
    Copy.objects.filter(pk=Copy.objects.order_by("pk")[0].pk).update(location=elsewhere)

    assert rows() == [
        ("Made-up Griffin", "normal", 2, "Box 1"),
        ("Made-up Griffin", "normal", 1, "Shelf"),
    ]


# The page.


def page(client: Client, **query: Any) -> str:
    response = client.get(URL, query)
    assert response.status_code == 200
    return response.content.decode()


def form_data(card_id: UUID = GRIFFIN, **changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "card": str(card_id),
        "key": str(UUID(int=900)),
        "finish": "foil",
        "quantity": "2",
        "language": "es",
        "condition": "good",
        "location": "",
        "new_location": "Box 1",
    }
    data.update(changes)
    return data


def offered_finishes(body: str) -> list[str]:
    return re.findall(r'name="finish" value="(\w+)"', body)


def test_without_a_search_it_shows_no_cards(client: Client) -> None:
    body = page(client)

    assert "Made-up Griffin" not in body
    assert 'name="finish"' not in body


def test_several_matches_are_listed_with_a_link_to_each(client: Client) -> None:
    body = page(client, name="n")

    for card_id in (1, 2, 3):
        assert f"card={UUID(int=card_id)}" in body
    assert 'name="finish"' not in body


def test_one_match_opens_its_form(client: Client) -> None:
    body = page(client, set="TST", number="1")

    assert offered_finishes(body) == ["normal", "foil"]
    assert 'name="key"' in body


def test_no_match_is_said(client: Client) -> None:
    assert "No cards match" in page(client, name="zzz")


@pytest.mark.parametrize(
    ("card_id", "finishes"), [(2, ["foil"]), (3, ["normal", "foil", "etched"])]
)
def test_only_the_finishes_of_the_card_are_offered(
    client: Client, card_id: int, finishes: list[str]
) -> None:
    assert offered_finishes(page(client, card=UUID(int=card_id))) == finishes


@pytest.mark.parametrize("value", ["nonsense", str(UUID(int=99))])
def test_a_card_that_does_not_exist_shows_no_form(client: Client, value: str) -> None:
    assert 'name="finish"' not in page(client, card=value)


def test_adding_saves_and_keeps_what_stays_for_the_next_card(client: Client) -> None:
    response = client.post(f"{URL}?set=tst&number=1", form_data())

    box = Location.objects.get()
    assert response.status_code == 302
    assert response["Location"] == f"{URL}?set=tst&location={box.pk}&language=es&condition=good"
    assert Copy.objects.count() == 2
    assert (
        "2 copies of Made-up Griffin added to Box 1."
        in client.get(response["Location"]).content.decode()
    )


def test_a_set_that_was_not_typed_is_not_kept(client: Client) -> None:
    response = client.post(f"{URL}?name=griffin&card={GRIFFIN}", form_data())

    assert "set=" not in response["Location"]
    assert "name=" not in response["Location"]


def test_the_next_form_starts_with_the_kept_values(client: Client) -> None:
    box = Location.objects.create(name="Box 7")

    body = page(client, card=GRIFFIN, location=box.pk, language="es", condition="good")

    for name, value in (("location", box.pk), ("language", "es"), ("condition", "good")):
        assert re.search(rf'name="{name}" value="{value}"[^>]*checked', body), name


def test_a_form_sent_twice_says_so(client: Client) -> None:
    client.post(URL, form_data())

    response = client.post(URL, form_data(), follow=True)

    assert "already added" in response.content.decode()
    assert Copy.objects.count() == 2


@pytest.mark.parametrize(
    "changes",
    [{"finish": "etched"}, {"quantity": "0"}, {"quantity": "x"}, {"new_location": ""}],
)
def test_an_invalid_form_is_shown_again_with_422(client: Client, changes: dict[str, Any]) -> None:
    response = client.post(URL, form_data(**changes))

    assert response.status_code == 422
    body = response.content.decode()
    assert "errorlist" in body
    assert offered_finishes(body) == ["normal", "foil"]
    assert not Copy.objects.exists()


def test_it_shows_the_last_additions(client: Client) -> None:
    add(quantity=4)

    body = page(client)

    for text in ("Last additions", "Made-up Griffin", "x4", "Box 1"):
        assert text in body


def test_the_card_page_links_to_the_form(client: Client) -> None:
    response = client.get(f"/cards/{GRIFFIN}/")

    assert f'href="{URL}?card={GRIFFIN}"' in response.content.decode()


def test_back_asks_for_the_form_again_so_that_it_has_a_new_key(client: Client) -> None:
    response = client.get(URL, {"card": str(GRIFFIN)})

    assert "no-store" in response["Cache-Control"]


def test_an_invalid_search_field_searches_nothing(client: Client) -> None:
    body = page(client, set="far too long to be a set code", number="1")

    assert offered_finishes(body) == []
    assert "errorlist" in body
