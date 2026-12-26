"""The shared layout and the readable values of the design slice."""

import re
from dataclasses import replace
from decimal import Decimal
from uuid import UUID

import pytest
from django.test import Client
from django.utils.html import strip_tags

from catalog.services import CardData, load_cards
from collection.models import Copy, Location

pytestmark = pytest.mark.django_db


def card(number: int, collector_number: str) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=100 + number),
        name="Same Name",
        lang="en",
        type_line="Creature",
        colors=[],
        mana_value=Decimal("1.0"),
        rarity="common",
        set_code="tst",
        set_name="Test Set",
        collector_number=collector_number,
        price_usd=Decimal("2.00"),
        price_usd_foil=None,
        price_usd_etched=None,
        price_eur=Decimal("1.00"),
        price_eur_foil=None,
    )


def own(*numbers: str) -> None:
    load_cards([card(index, number) for index, number in enumerate(numbers, start=1)])
    location = Location.objects.create(name="Box")
    Copy.objects.bulk_create(
        Copy(
            card_id=UUID(int=index),
            location=location,
            finish="normal",
            language="en",
            condition="near_mint",
        )
        for index in range(1, len(numbers) + 1)
    )


@pytest.mark.parametrize(
    ("url", "section"),
    [
        ("/copies/", "/copies/"),
        ("/locations/", "/locations/"),
        ("/history/", "/history/"),
        ("/imports/new/", "/imports/new/"),
    ],
)
def test_every_page_has_the_style_and_marks_its_section(
    client: Client, url: str, section: str
) -> None:
    body = client.get(url).content.decode()

    assert 'href="/static/app.css' in body
    assert body.count('aria-current="page"') == 1
    assert f'href="{section}" aria-current="page"' in body


def test_a_card_page_belongs_to_the_copies_section(client: Client) -> None:
    own("1")

    body = client.get(f"/cards/{UUID(int=1)}/").content.decode()

    assert 'href="/copies/" aria-current="page"' in body


def test_the_copy_list_writes_values_in_words(client: Client) -> None:
    own("1")

    body = client.get("/copies/").content.decode()

    assert "Near mint" in body
    assert "€1.00" in body


def test_collector_numbers_sort_as_numbers(client: Client) -> None:
    own("100", "9", "10")

    body = client.get("/copies/").content.decode()

    positions = [body.index(f">{number}</span>") for number in ("9", "10", "100")]
    assert positions == sorted(positions)


def test_the_home_page_goes_to_the_copies(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == "/copies/"


def test_each_colour_filter_has_its_mana_symbol(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    for symbol in "WUBRGC":
        assert f'src="https://svgs.scryfall.io/card-symbols/{symbol}.svg" alt=""' in body


def test_the_copy_list_puts_each_card_in_few_columns(client: Client) -> None:
    own("7")

    body = client.get("/copies/").content.decode()

    head = body[body.index("<thead>") : body.index("</thead>")]
    cells = re.findall(r"<th[ >].*?</th>", head, re.DOTALL)
    headers = [" ".join(strip_tags(cell).split()) for cell in cells]
    assert headers == ["Move", "Card", "Mana", "Details", "Location", "Copies", "Price each"]
    card_cell = re.search(r'<th scope="row">(.*?)</th>', body, re.DOTALL)
    assert card_cell
    assert " ".join(strip_tags(card_cell[1]).split()) == "Same Name TST · 7"


def test_the_move_bar_stays_open_after_an_error(client: Client) -> None:
    own("1")

    listed = client.get("/copies/").content.decode()
    failed = client.post("/movements/", {}).content.decode()

    assert 'class="move-bar">' in listed
    assert 'class="move-bar" data-open>' in failed


def checked(body: str, field_id: str) -> list[str]:
    """The values of the ticked radios of a field."""
    return [
        match[1]
        for tag in re.findall(r"<input[^>]*>", body)
        if f'id="{field_id}_' in tag and " checked" in tag
        for match in re.finditer(r'value="([^"]*)"', tag)
    ]


def test_each_dropdown_is_a_panel_of_radios_showing_the_choice(client: Client) -> None:
    own("1")
    box = str(Location.objects.get().pk)

    body = client.get(
        "/copies/", {"set": "tst", "location": box, "color_mode": "including"}
    ).content.decode()

    assert "<select" not in body
    for field_id, value, text in [
        ("id_set", "tst", "Test Set"),
        ("id_location", box, "Box"),
        ("id_color_mode", "including", "Including these colours"),
        ("move_location", "", "Choose a location"),
    ]:
        assert f'popovertarget="{field_id}_panel"' in body
        assert f'<span id="{field_id}_value">{text}</span>' in body
        assert checked(body, field_id) == [value]


def test_a_clean_url_marks_the_first_colour_match(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    assert checked(body, "id_color_mode") == ["exact"]
    assert '<span id="id_color_mode_value">Exactly these colours</span>' in body


def test_the_copy_list_shows_one_price_in_the_chosen_currency(client: Client) -> None:
    own("1")

    euros = client.get("/copies/").content.decode()
    dollars = client.get("/copies/", {"currency": "usd"}).content.decode()

    assert "€1.00" in euros and "$2.00" not in euros
    assert "$2.00" in dollars and "€1.00" not in dollars
    # A new search keeps the currency.
    assert '<input type="hidden" name="currency" value="usd">' in dollars


def test_the_pages_are_named_brewvault_with_capitals(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    assert "<title>Copies · BrewVault</title>" in body
    assert "Brew<span" in body


def test_stylesheet_and_script_addresses_carry_a_version(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    assert re.search(r'src="/static/collection/controls\.js\?v=[0-9a-f]+"', body)
    assert re.search(r'href="/static/app\.css\?v=[0-9a-f]+"', body)


def mana_cell(client: Client, mana_cost: str, color_identity: list[str]) -> str:
    own("1")
    load_cards([replace(card(1, "1"), mana_cost=mana_cost, color_identity=color_identity)])
    body = client.get("/copies/").content.decode()
    cell = re.search(r'<td class="mana-cell">(.*?)</td>', body, re.DOTALL)
    assert cell
    return cell[1]


def test_the_copy_list_draws_the_mana_cost(client: Client) -> None:
    cell = mana_cell(client, mana_cost="{1}{G}", color_identity=["G"])

    assert 'alt="1"' in cell and 'alt="Green"' in cell
    # The cost already shows the whole identity.
    assert "Identity" not in cell


def test_the_identity_is_shown_when_the_cost_does_not_tell_it(client: Client) -> None:
    cell = mana_cell(client, mana_cost="", color_identity=["U", "R"])

    assert "Identity" in cell
    assert 'alt="Blue"' in cell and 'alt="Red"' in cell
