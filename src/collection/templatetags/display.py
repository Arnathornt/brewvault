"""How stored values are written on the pages."""

from decimal import Decimal

from django import template

register = template.Library()

_NO_PRICE = "—"


@register.filter
def label(code: str) -> str:
    """A stored code such as `near_mint`, in words."""
    return code.replace("_", " ").capitalize()


@register.filter
def eur(price: Decimal | None) -> str:
    return _NO_PRICE if price is None else f"€{price}"


@register.filter
def usd(price: Decimal | None) -> str:
    return _NO_PRICE if price is None else f"${price}"
