"""How stored values are written on the pages."""

from decimal import Decimal

import pytest

from collection.templatetags.display import eur, label, mana, usd


@pytest.mark.parametrize(
    ("code", "text"),
    [("near_mint", "Near mint"), ("foil", "Foil"), ("light_played", "Light played")],
)
def test_a_stored_code_is_written_in_words(code: str, text: str) -> None:
    assert label(code) == text


def test_a_price_has_its_currency() -> None:
    assert eur(Decimal("4.00")) == "€4.00"
    assert usd(Decimal("0.10")) == "$0.10"


def test_no_price_is_a_dash() -> None:
    assert eur(None) == "—"
    assert usd(None) == "—"


def test_a_mana_cost_is_drawn_as_symbols_with_their_names() -> None:
    drawn = mana("{2}{W/U} // {G/P}")

    assert 'card-symbols/2.svg" alt="2"' in drawn
    assert 'card-symbols/WU.svg" alt="White or Blue"' in drawn
    assert " // " in drawn
    assert 'card-symbols/GP.svg" alt="Green or Phyrexian"' in drawn


def test_text_that_is_not_a_mana_symbol_is_left_out() -> None:
    assert mana('{"><script>}') == ""
    assert mana("") == ""
