"""Correcting copies: the service and the page that opens from the copy list."""

from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards, printings
from collection.models import Copy, Location
from collection.services import EditError, edit_copies, remove_copies

pytestmark = pytest.mark.django_db

GRIFFIN = UUID(int=1)
GRIFFIN_OTHER_SET = UUID(int=2)
GOBLIN = UUID(int=3)


def card(number: int, name: str, set_code: str, finishes: list[str]) -> CardData:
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
        set_name=f"Set {set_code}",
        collector_number=str(number),
        price_usd=None,
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=None,
        price_eur_foil=None,
        finishes=finishes,
    )


@pytest.fixture(autouse=True)
def catalog() -> None:
    load_cards(
        [
            card(1, "Made-up Griffin", "aaa", ["normal", "foil"]),
            card(2, "Made-up Griffin", "bbb", ["normal"]),
            card(3, "Invented Goblin", "aaa", ["normal", "foil"]),
        ]
    )


def add(card_id: UUID = GRIFFIN, quantity: int = 1, finish: str = "normal") -> list[int]:
    box = Location.objects.get_or_create(name="Box")[0]
    copies = Copy.objects.bulk_create(
        Copy(card_id=card_id, location=box, finish=finish, language="en", condition="near_mint")
        for _ in range(quantity)
    )
    return [copy.pk for copy in copies]


def values(copy_ids: list[int]) -> list[tuple[UUID, str, str, str]]:
    copies = Copy.objects.filter(pk__in=copy_ids).order_by("pk")
    return list(copies.values_list("card_id", "finish", "language", "condition"))


# The service


def test_only_the_filled_fields_change() -> None:
    copies = add(quantity=2)

    assert edit_copies(copies, condition="played") == 2

    assert values(copies) == [(GRIFFIN, "normal", "en", "played")] * 2


def test_part_of_a_group_can_be_edited() -> None:
    first, second = add(quantity=2)

    edit_copies([first], finish="foil", language="es")

    assert values([first, second]) == [
        (GRIFFIN, "foil", "es", "near_mint"),
        (GRIFFIN, "normal", "en", "near_mint"),
    ]


def test_the_printing_changes_to_another_of_the_same_name() -> None:
    copies = add()

    edit_copies(copies, card_id=GRIFFIN_OTHER_SET)

    assert values(copies) == [(GRIFFIN_OTHER_SET, "normal", "en", "near_mint")]


def test_printings_are_the_cards_with_exactly_that_name() -> None:
    assert [match.pk for match in printings("Made-up Griffin")] == [GRIFFIN, GRIFFIN_OTHER_SET]


def test_two_names_cannot_get_one_printing() -> None:
    copies = add() + add(GOBLIN)
    before = values(copies)

    with pytest.raises(EditError, match="same name"):
        edit_copies(copies, card_id=GRIFFIN_OTHER_SET)

    assert values(copies) == before


def test_a_printing_of_another_name_is_refused() -> None:
    copies = add()

    with pytest.raises(EditError, match="same name"):
        edit_copies(copies, card_id=GOBLIN)

    assert values(copies)[0][0] == GRIFFIN


@pytest.mark.parametrize(
    ("finish", "card_id", "copy_finish"),
    [("etched", None, "normal"), ("", GRIFFIN_OTHER_SET, "foil")],
)
def test_a_finish_the_printing_does_not_have_changes_nothing(
    finish: str, card_id: UUID | None, copy_finish: str
) -> None:
    copies = add(finish=copy_finish)
    before = values(copies)

    with pytest.raises(EditError, match="Made-up Griffin"):
        edit_copies(copies, finish=finish, card_id=card_id, condition="played")

    assert values(copies) == before


def test_the_finish_is_not_checked_when_it_does_not_change() -> None:
    # An import does not check it, so such a copy can exist.
    copies = add(GRIFFIN_OTHER_SET, finish="foil")

    edit_copies(copies, condition="played")

    assert values(copies) == [(GRIFFIN_OTHER_SET, "foil", "en", "played")]


def test_an_edit_needs_something_to_change() -> None:
    with pytest.raises(EditError, match="something to change"):
        edit_copies(add())


def test_an_edit_needs_copies() -> None:
    with pytest.raises(EditError, match="No copies"):
        edit_copies([], condition="played")


def test_an_unknown_copy_changes_nothing() -> None:
    (known,) = add()

    with pytest.raises(EditError, match="no longer"):
        edit_copies([known, known + 1000], condition="played")

    assert values([known])[0][3] == "near_mint"


# The pages


def selected(client: Client, copy_ids: list[int], quantity: int, query: str = "") -> str:
    """Tick one row of the list and ask to edit or remove it."""
    data = {
        "row": ",".join(str(copy_id) for copy_id in copy_ids),
        f"quantity-{copy_ids[0]}": str(quantity),
    }
    response = client.post(f"/copies/selected/{query}", data)
    assert response.status_code == 200
    return response.content.decode()


def test_the_list_offers_to_edit_after_the_move_button(client: Client) -> None:
    add()

    body = client.get("/copies/").content.decode()

    assert 'formaction="/copies/selected/' in body
    # Enter sends the first button of the form.
    assert body.index(">Move</button>") < body.index("Edit or remove")


def test_the_edit_page_holds_the_chosen_copies(client: Client) -> None:
    copies = add(quantity=3)

    body = selected(client, copies, quantity=2, query="?name=Griffin")

    assert f'name="copies" value="{copies[0]},{copies[1]}"' in body
    assert 'action="/copies/edit/?name=Griffin"' in body
    assert 'action="/copies/remove/?name=Griffin"' in body
    assert "Do not change" in body
    # The other printing can be chosen.
    assert str(GRIFFIN_OTHER_SET) in body


def test_two_names_offer_no_printing(client: Client) -> None:
    griffin, goblin = add(), add(GOBLIN)
    data = {
        "row": [str(griffin[0]), str(goblin[0])],
        f"quantity-{griffin[0]}": "1",
        f"quantity-{goblin[0]}": "1",
    }

    body = client.post("/copies/selected/", data).content.decode()

    assert 'name="card"' not in body


def test_no_ticked_row_shows_the_error_on_the_list(client: Client) -> None:
    add()

    response = client.post("/copies/selected/", {})

    assert response.status_code == 422
    assert "No copies are selected" in response.content.decode()


def test_saving_returns_to_the_filtered_list(client: Client) -> None:
    copies = add(quantity=2)

    response = client.post(
        "/copies/edit/?name=Griffin",
        {"copies": f"{copies[0]},{copies[1]}", "condition": "played"},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/copies/?name=Griffin"
    assert "2 copies changed" in client.get(response.headers["Location"]).content.decode()
    assert [row[3] for row in values(copies)] == ["played", "played"]


@pytest.mark.parametrize(
    ("fields", "error"),
    [({}, "something to change"), ({"finish": "etched"}, "Made-up Griffin")],
)
def test_an_invalid_edit_keeps_the_page(client: Client, fields: dict[str, str], error: str) -> None:
    copies = add()

    response = client.post("/copies/edit/", {"copies": str(copies[0])} | fields)

    assert response.status_code == 422
    body = response.content.decode()
    assert error in body
    assert f'name="copies" value="{copies[0]}"' in body


@pytest.mark.parametrize("url", ["/copies/selected/", "/copies/edit/"])
def test_editing_only_accepts_posts(client: Client, url: str) -> None:
    assert client.get(url).status_code == 405


def test_an_old_selection_stays_on_the_list(client: Client) -> None:
    copies = add(quantity=2)
    remove_copies(copies[1:], "sold")
    data = {"row": f"{copies[0]},{copies[1]}", f"quantity-{copies[0]}": "2"}

    response = client.post("/copies/selected/", data)

    assert response.status_code == 422
    assert "no longer in the collection" in response.content.decode()
