"""How stored values are written on the pages."""

from decimal import Decimal

import pytest

from collection.templatetags.display import eur, label, usd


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
