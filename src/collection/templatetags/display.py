"""How stored values are written on the pages."""

import re
from decimal import Decimal

from django import template
from django.utils.html import escape, format_html
from django.utils.safestring import SafeString, mark_safe

register = template.Library()

_NO_PRICE = "—"
# Mana symbols are linked from Scryfall, not copied: they belong to Wizards of the Coast.
SYMBOL_URL = "https://svgs.scryfall.io/card-symbols/{}.svg"
_COLOUR_NAMES = {"W": "White", "U": "Blue", "B": "Black", "R": "Red", "G": "Green"}
_SYMBOL_NAMES = _COLOUR_NAMES | {
    "C": "Colourless",
    "P": "Phyrexian",
    "S": "Snow",
    "T": "Tap",
    "Q": "Untap",
    "E": "Energy",
}
# A symbol such as {2} or {W/U}, or the mark between two faces.
_PART = re.compile(r"\{([A-Z0-9/]+)\}|(//)")
_IN_TEXT = re.compile(r"\{([A-Z0-9/]+)\}")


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


@register.filter
def mana(cost: str) -> SafeString:
    """A mana cost such as `{2}{U}`, as symbols."""
    parts = [
        format_html(" {} ", faces) if faces else _symbol(code)
        for code, faces in _PART.findall(cost)
    ]
    return mark_safe("".join(parts))


@register.filter
def rules(text: str) -> SafeString:
    """A rules text, with its symbols drawn."""
    # Splitting on a group gives text and symbol codes in turns.
    parts = [
        _symbol(part) if index % 2 else escape(part)
        for index, part in enumerate(_IN_TEXT.split(text))
    ]
    return mark_safe("".join(parts))


@register.filter
def identity_beyond(identity: list[str], cost: str) -> SafeString:
    """The colour identity as symbols, or nothing if the cost already shows exactly it."""
    in_cost = {letter for code, _ in _PART.findall(cost) for letter in code} & set(_COLOUR_NAMES)
    if set(identity) == in_cost:
        return mark_safe("")
    return mark_safe("".join(_symbol(letter) for letter in _COLOUR_NAMES if letter in identity))


def _symbol(code: str) -> SafeString:
    name = " or ".join(_SYMBOL_NAMES.get(part, part) for part in code.split("/"))
    return format_html(
        '<img src="{}" alt="{}" title="{}" class="mana">',
        SYMBOL_URL.format(code.replace("/", "")),
        name,
        name,
    )
