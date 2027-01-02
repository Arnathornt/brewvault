"""The collection list and its filters: the query object and the page at /copies/."""

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from django.test import Client

from catalog.services import CardData, load_cards
from collection.filters import (
    ColorMode,
    ColorsMatch,
    CommanderColors,
    Condition,
    LocationIs,
    ManaValueBetween,
    NameContains,
    PriceBetween,
    RarityIn,
    RulesTextHas,
    SetIs,
    TypeHasWords,
)
from collection.models import Copy, Location
from collection.services import count_copies, list_copies

pytestmark = pytest.mark.django_db


def card(
    number: int,
    name: str,
    *,
    type_line: str = "Creature — Human",
    colors: str = "",
    mana_value: str = "1.0",
    rarity: str = "common",
    set_code: str = "aaa",
) -> CardData:
    return CardData(
        scryfall_id=UUID(int=number),
        oracle_id=UUID(int=1000 + number),
        name=name,
        lang="en",
        type_line=type_line,
        colors=list(colors),
        mana_value=Decimal(mana_value),
        rarity=rarity,
        set_code=set_code,
        set_name=f"Set {set_code.upper()}",
        collector_number=str(number),
        price_usd=Decimal("1.00"),
        price_usd_foil=Decimal("2.00"),
        price_usd_etched=Decimal("3.00"),
        price_eur=Decimal("4.00"),
        price_eur_foil=Decimal("5.00"),
    )


# The two-colour cards keep their colours in different orders on purpose.
CARDS = [
    card(1, "White Knight", colors="W", mana_value="2.0"),
    card(2, "Blue Wizard", colors="U", mana_value="3.0", rarity="rare"),
    card(3, "Azorius Mage", colors="UW", mana_value="4.0", set_code="bbb"),
    card(4, "Selesnya Elf", colors="GW", type_line="Creature — Elf Cleric"),
    card(5, "Bant Angel", colors="GUW", mana_value="5.0", rarity="mythic"),
    card(6, "Grey Relic", type_line="Artifact — Equipment", mana_value="0.0"),
    card(7, "Pirate Captain", colors="R", type_line="Creature — Human Pirate"),
    card(8, "Sewer Rat", colors="B", type_line="Creature — Rat"),
    card(9, "100% <Odd> Name_", colors="R", type_line="Instant"),
]


def add(number: int, location: str = "Box", quantity: int = 1, **fields: str) -> None:
    place, _ = Location.objects.get_or_create(name=location)
    values = {"finish": "normal", "language": "en", "condition": "near_mint"} | fields
    Copy.objects.bulk_create(
        Copy(card_id=UUID(int=number), location=place, **values) for _ in range(quantity)
    )


@pytest.fixture
def collection() -> None:
    load_cards(CARDS)
    for data in CARDS:
        add(data.scryfall_id.int)


def rows(*conditions: Condition) -> list[dict[str, Any]]:
    return list(list_copies(list(conditions)))


def names(*conditions: Condition) -> set[str]:
    return {row["name"] for row in rows(*conditions)}


def test_no_conditions_lists_everything(collection: None) -> None:
    assert names() == {data.name for data in CARDS}


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("wizard", {"Blue Wizard"}),
        ("LE RE", set()),
        ("y Rel", {"Grey Relic"}),
        ("100%", {"100% <Odd> Name_"}),
        ("_", {"100% <Odd> Name_"}),
    ],
)
def test_name_contains_the_text(collection: None, text: str, found: set[str]) -> None:
    assert names(NameContains(text)) == found


def test_rarity_is_any_of_the_chosen_ones(collection: None) -> None:
    assert names(RarityIn(("rare", "mythic"))) == {"Blue Wizard", "Bant Angel"}


def test_set(collection: None) -> None:
    assert names(SetIs("bbb")) == {"Azorius Mage"}


def test_location(collection: None) -> None:
    add(1, location="Deck")

    assert names(LocationIs(Location.objects.get(name="Deck").pk)) == {"White Knight"}


@pytest.mark.parametrize(
    ("minimum", "maximum", "found"),
    [
        ("4", None, {"Azorius Mage", "Bant Angel"}),
        (None, "0", {"Grey Relic"}),
        ("2", "3", {"White Knight", "Blue Wizard"}),
    ],
)
def test_mana_value_between_includes_both_ends(
    collection: None, minimum: str | None, maximum: str | None, found: set[str]
) -> None:
    condition = ManaValueBetween(
        Decimal(minimum) if minimum else None, Decimal(maximum) if maximum else None
    )

    assert names(condition) == found


@pytest.mark.parametrize(
    ("colors", "mode", "found"),
    [
        ("W", ColorMode.EXACT, {"White Knight"}),
        ("WU", ColorMode.EXACT, {"Azorius Mage"}),
        ("WG", ColorMode.EXACT, {"Selesnya Elf"}),
        ("WU", ColorMode.INCLUDING, {"Azorius Mage", "Bant Angel"}),
        ("WU", ColorMode.AT_MOST, {"White Knight", "Blue Wizard", "Azorius Mage", "Grey Relic"}),
        # No colour means colourless, in every mode.
        ("", ColorMode.EXACT, {"Grey Relic"}),
        ("", ColorMode.INCLUDING, {"Grey Relic"}),
        ("", ColorMode.AT_MOST, {"Grey Relic"}),
    ],
)
def test_colors_match_by_mode(
    collection: None, colors: str, mode: ColorMode, found: set[str]
) -> None:
    assert names(ColorsMatch(frozenset(colors), mode)) == found


@pytest.mark.parametrize(
    ("words", "found"),
    [
        (("rat",), {"Sewer Rat"}),
        (("pirate",), {"Pirate Captain"}),
        (("cleric", "CREATURE"), {"Selesnya Elf"}),
        (("equipment",), {"Grey Relic"}),
        (("(",), set()),
        ((".*",), set()),
    ],
)
def test_type_words_match_whole_words_in_any_order(
    collection: None, words: tuple[str, ...], found: set[str]
) -> None:
    assert names(TypeHasWords(words)) == found


def test_different_conditions_must_all_match(collection: None) -> None:
    assert names(RarityIn(("common",)), SetIs("bbb")) == {"Azorius Mage"}
    assert names(RarityIn(("rare",)), SetIs("bbb")) == set()


def test_identical_copies_in_one_location_are_one_row() -> None:
    load_cards(CARDS)
    add(1, quantity=3)
    add(1, location="Deck", quantity=2)
    add(1, finish="foil")
    add(1, language="es")
    add(1, condition="played")

    found = {
        (row["location_name"], row["finish"], row["language"], row["condition"]): row["quantity"]
        for row in rows()
    }

    assert found == {
        ("Box", "normal", "en", "near_mint"): 3,
        ("Deck", "normal", "en", "near_mint"): 2,
        ("Box", "foil", "en", "near_mint"): 1,
        ("Box", "normal", "es", "near_mint"): 1,
        ("Box", "normal", "en", "played"): 1,
    }
    assert count_copies([]) == 8
    assert count_copies([NameContains("nothing")]) == 0


@pytest.mark.parametrize(
    ("finish", "eur", "usd"),
    [("normal", "4.00", "1.00"), ("foil", "5.00", "2.00"), ("etched", None, "3.00")],
)
def test_the_price_is_the_one_of_the_finish(finish: str, eur: str | None, usd: str) -> None:
    load_cards(CARDS)
    add(1, finish=finish)

    (row,) = rows()

    assert row["price_eur"] == (Decimal(eur) if eur else None)
    assert row["price_usd"] == Decimal(usd)
    assert not row["price_is_old"]


def test_a_card_missing_from_the_catalog_has_an_old_price(client: Client) -> None:
    load_cards(CARDS)
    add(1)
    load_cards(CARDS[1:])

    assert rows()[0]["price_is_old"]
    assert "old price" in client.get("/copies/").content.decode()


def get(client: Client, **query: str | Sequence[str]) -> tuple[int, str, set[str]]:
    """The status, the HTML and the card names listed."""
    response = client.get("/copies/", query)
    context = response.context
    page = context.get("page")
    listed = {row["name"] for row in page} if page else set()
    return response.status_code, response.content.decode(), listed


def test_the_page_lists_and_counts_the_copies(client: Client, collection: None) -> None:
    status, body, listed = get(client)

    assert status == 200
    assert "9 copies found" in body
    assert len(listed) == 9
    assert "100% &lt;Odd&gt; Name_" in body
    assert "<th scope=" in body


def test_the_page_applies_every_filter(client: Client, collection: None) -> None:
    location = str(Location.objects.get().pk)

    status, _, listed = get(
        client,
        name="a",
        color=["W", "U"],
        color_mode="including",
        type="creature",
        rarity=["common", "mythic"],
        set="bbb",
        mv_min="1",
        mv_max="4",
        location=location,
    )

    assert status == 200
    assert listed == {"Azorius Mage"}


def test_the_colour_mode_defaults_to_exact(client: Client, collection: None) -> None:
    assert get(client, color="W")[2] == {"White Knight"}


def test_colourless_adds_nothing_to_at_most(client: Client, collection: None) -> None:
    listed = get(client, color=["W", "C"], color_mode="at_most")[2]

    assert listed == {"White Knight", "Grey Relic"}


@pytest.mark.parametrize(
    "query",
    [
        {"mv_min": "5", "mv_max": "2"},
        {"mv_min": "-1"},
        {"color": ["W", "C"]},
        {"color": ["W", "C"], "color_mode": "including"},
        {"color": ["X"]},
        {"set": "zzz"},
        {"location": "999999"},
    ],
)
def test_an_invalid_filter_shows_an_error_and_no_rows(
    client: Client, collection: None, query: dict[str, str | list[str]]
) -> None:
    status, body, listed = get(client, **query)

    assert status == 422
    assert 'class="errorlist' in body
    assert listed == set()


def test_the_set_list_offers_only_owned_sets(client: Client) -> None:
    load_cards(CARDS)
    add(1)

    body = client.get("/copies/").content.decode()

    assert 'value="aaa"' in body
    assert 'value="bbb"' not in body


def test_the_page_says_when_there_are_no_copies(client: Client) -> None:
    body = client.get("/copies/").content.decode()

    assert "No copies yet" in body
    assert 'href="/imports/new/"' in body


def test_the_page_says_when_nothing_matches(client: Client, collection: None) -> None:
    body = client.get("/copies/", {"name": "nothing"}).content.decode()

    assert "No copies match" in body
    assert "No copies yet" not in body


def test_pages_hold_100_rows_and_their_links_keep_the_filters(client: Client) -> None:
    load_cards(card(number, f"Card {number:03}", colors="W") for number in range(1, 102))
    for number in range(1, 102):
        add(number)

    first = client.get("/copies/", {"color": ["W", "U"], "color_mode": "at_most"})
    second = client.get("/copies/", {"color": ["W", "U"], "color_mode": "at_most", "page": "2"})

    assert len(first.context["page"]) == 100
    assert len(second.context["page"]) == 1
    assert "?color=W&amp;color=U&amp;color_mode=at_most&amp;page=2" in first.content.decode()


def test_the_page_only_reads(client: Client) -> None:
    assert client.post("/copies/").status_code == 405


@pytest.mark.parametrize("text", ["Creature — Human", "creature // human"])
def test_a_pasted_type_line_can_be_searched(client: Client, collection: None, text: str) -> None:
    assert get(client, type=text)[2] == {
        "White Knight",
        "Blue Wizard",
        "Azorius Mage",
        "Bant Angel",
        "Pirate Captain",
    }


def test_a_renamed_set_is_offered_once(client: Client) -> None:
    renamed = card(2, "Blue Wizard")
    load_cards([card(1, "White Knight"), renamed])
    add(1)
    add(2)
    # The first card goes missing and keeps the old name; the other one gets the new name.
    load_cards([replace(renamed, set_name="New Name")])

    body = client.get("/copies/").content.decode()

    assert body.count('value="aaa"') == 1


def priced(number: int, name: str, eur: str, usd: str, identity: str = "") -> CardData:
    return replace(
        card(number, name),
        price_eur=Decimal(eur),
        price_usd=Decimal(usd),
        color_identity=list(identity),
    )


@pytest.fixture
def prices() -> None:
    load_cards(
        [
            priced(1, "Cheap", "1.00", "9.00"),
            priced(2, "Middle", "5.00", "5.00"),
            priced(3, "Dear", "9.00", "1.00"),
        ]
    )
    for number in (1, 2, 3):
        add(number)


@pytest.mark.parametrize(
    ("currency", "minimum", "maximum", "found"),
    [
        ("eur", "5", None, {"Middle", "Dear"}),
        ("eur", None, "5", {"Cheap", "Middle"}),
        ("eur", "5", "5", {"Middle"}),
        ("usd", "5", None, {"Cheap", "Middle"}),
    ],
)
def test_price_between_uses_the_currency_and_includes_both_ends(
    prices: None, currency: str, minimum: str | None, maximum: str | None, found: set[str]
) -> None:
    condition = PriceBetween(
        currency,
        Decimal(minimum) if minimum else None,
        Decimal(maximum) if maximum else None,
    )

    assert names(condition) == found
    assert count_copies([condition]) == len(found)


def test_the_price_filtered_is_the_one_of_the_finish() -> None:
    load_cards(CARDS)  # normal EUR 4, foil EUR 5
    add(1)
    add(1, finish="foil")

    found = rows(PriceBetween("eur", Decimal("5"), None))

    assert [row["finish"] for row in found] == ["foil"]


def test_a_copy_without_a_price_is_not_in_any_range() -> None:
    load_cards(CARDS)  # no EUR price for etched, USD 3
    add(1, finish="etched")

    assert rows(PriceBetween("eur", None, Decimal("1000"))) == []
    assert len(rows(PriceBetween("usd", None, Decimal("3")))) == 1


@pytest.fixture
def identities() -> None:
    load_cards(
        [
            priced(1, "Blue", "1", "1", "U"),
            priced(2, "Black", "1", "1", "B"),
            priced(3, "Dimir", "1", "1", "UB"),
            priced(4, "Izzet", "1", "1", "UR"),
            priced(5, "Colourless", "1", "1", ""),
            # No colour, but a blue symbol in its rules text.
            priced(6, "Blue Relic", "1", "1", "U"),
        ]
    )
    for number in range(1, 7):
        add(number)


@pytest.mark.parametrize(
    ("colors", "found"),
    [
        ("UB", {"Blue", "Black", "Dimir", "Colourless", "Blue Relic"}),
        ("W", {"Colourless"}),
        ("", {"Colourless"}),
    ],
)
def test_commander_colors_keep_the_identities_inside_them(
    identities: None, colors: str, found: set[str]
) -> None:
    assert names(CommanderColors(frozenset(colors))) == found


@pytest.mark.parametrize(
    ("ticked", "found"),
    [(["C"], {"Colourless"}), (["C", "B"], {"Black", "Colourless"})],
)
def test_the_page_filters_by_commander_colors(
    client: Client, identities: None, ticked: list[str], found: set[str]
) -> None:
    status, _, listed = get(client, commander=ticked)

    assert (status, listed) == (200, found)


def test_the_page_filters_by_price_in_the_currency_shown(client: Client, prices: None) -> None:
    status, euros, listed = get(client, price_min="5", price_max="9")
    _, dollars, listed_in_usd = get(client, price_min="5", price_max="9", currency="usd")

    assert status == 200
    assert listed == {"Middle", "Dear"}
    assert listed_in_usd == {"Cheap", "Middle"}
    assert "Minimum price (€)" in euros
    assert "Minimum price ($)" in dollars


@pytest.mark.parametrize(
    "query",
    [
        {"price_min": "5", "price_max": "2"},
        {"price_min": "-1"},
        {"price_max": "abc"},
        {"commander": ["X"]},
    ],
)
def test_an_invalid_price_or_commander_shows_an_error(
    client: Client, prices: None, query: dict[str, str | list[str]]
) -> None:
    status, body, listed = get(client, **query)

    assert status == 422
    assert 'class="errorlist' in body
    assert listed == set()


def test_a_new_currency_starts_at_page_1_with_a_price_range(client: Client, prices: None) -> None:
    body = client.get("/copies/", {"price_min": "1", "page": "2"}).content.decode()

    assert 'href="/copies/?price_min=1&amp;currency=usd"' in body


def test_the_results_area_names_the_invalid_filter(client: Client) -> None:
    # The filter panel scrolls, so the error next to its field can be out of sight.
    body = client.get("/copies/", {"price_min": "5", "price_max": "2"}).content.decode()

    assert "<li>Maximum price (€): The maximum is lower than the minimum.</li>" in body


def test_the_currency_can_be_changed_when_a_price_range_finds_nothing(client: Client) -> None:
    load_cards(CARDS)
    add(1, finish="etched")  # no EUR price

    body = client.get("/copies/", {"price_min": "1"}).content.decode()

    assert "No copies match" in body
    assert 'href="/copies/?price_min=1&amp;currency=usd"' in body


def worded(number: int, name: str, text: str) -> CardData:
    return replace(card(number, name), oracle_text=text)


@pytest.fixture
def texts() -> None:
    cards = [
        worded(1, "Flyer", "Flying"),
        worded(2, "Spider", "Reach (This creature can block creatures with flying.)"),
        worded(3, "Scholar", "When this enters, draw a card."),
        worded(4, "Diviner", "{T}: Draws two cards, then discard one."),
        worded(5, "Vanilla", ""),
        worded(6, "Percent", "Deals 100% of_it."),
        worded(7, "Maker", "Create a token (It's an artifact.) with haste."),
        worded(8, "Coward", "This creature can't block."),
    ]
    load_cards(cards)
    for data in cards:
        add(data.scryfall_id.int)


@pytest.mark.parametrize(
    ("parts", "found"),
    [
        (("card", "draw"), {"Scholar", "Diviner"}),
        (("draw a card",), {"Scholar"}),
        (("DRAW",), {"Scholar", "Diviner"}),
        (("flying",), {"Flyer"}),
        (("flying", "reach"), set()),
        (("token with haste",), {"Maker"}),
        (("100%",), {"Percent"}),
        (("_",), {"Percent"}),
    ],
)
def test_the_rules_text_has_every_part(
    texts: None, parts: tuple[str, ...], found: set[str]
) -> None:
    assert names(RulesTextHas(parts)) == found


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("card draw", {"Scholar", "Diviner"}),
        ('"draw a card"', {"Scholar"}),
        ('enters "a card" draw', {"Scholar"}),
        ("“draw a card”", {"Scholar"}),
        ('"card draw', {"Scholar", "Diviner"}),
        ("can’t", {"Coward"}),
    ],
)
def test_the_page_filters_by_rules_text(
    client: Client, texts: None, typed: str, found: set[str]
) -> None:
    status, _, listed = get(client, text=typed)

    assert (status, listed) == (200, found)


def test_empty_quotes_do_not_filter(client: Client, texts: None) -> None:
    assert len(get(client, text='""')[2]) == 8


def test_a_typed_hyphen_finds_the_minus_sign_of_a_loyalty_cost(client: Client) -> None:
    # Scryfall writes loyalty costs with a minus sign (U+2212), and "-2/-2" with a hyphen.
    load_cards([worded(1, "Walker", "−3: Draw."), worded(2, "Shrink", "Gets -3/-3.")])
    add(1)
    add(2)

    assert get(client, text="-3:")[2] == {"Walker"}
    assert get(client, text="-3/-3")[2] == {"Shrink"}


@pytest.mark.parametrize(("typed", "listed"), [('" "', 8), ('"draw a card "', 1)])
def test_the_spaces_at_the_ends_of_a_phrase_do_not_count(
    client: Client, texts: None, typed: str, listed: int
) -> None:
    assert len(get(client, text=typed)[2]) == listed
