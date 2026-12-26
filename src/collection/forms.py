from decimal import Decimal
from typing import Any

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils.datastructures import MultiValueDict
from django.utils.html import format_html
from django.utils.safestring import SafeString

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
    SetIs,
    TypeHasWords,
)
from collection.manabox import MAX_BYTES, MAX_NAME_LENGTH
from collection.services import all_locations, owned_sets
from collection.templatetags.display import SYMBOL_URL
from collection.widgets import PopoverChoiceField, PopoverSelect

_COLORLESS = "C"


def _color(letter: str, name: str) -> tuple[str, SafeString]:
    # The name is next to the symbol, so the image has no text of its own.
    symbol = SYMBOL_URL.format(letter)
    return letter, format_html('<img src="{}" alt="" class="mana"> {}', symbol, name)


_COLORS = [
    _color("W", "White"),
    _color("U", "Blue"),
    _color("B", "Black"),
    _color("R", "Red"),
    _color("G", "Green"),
    _color(_COLORLESS, "Colourless"),
]
_COLOR_MODES = [
    (ColorMode.EXACT.value, "Exactly these colours"),
    (ColorMode.INCLUDING.value, "Including these colours"),
    (ColorMode.AT_MOST.value, "At most these colours"),
]
# They separate the parts of a type line and are not words of it.
_TYPE_SEPARATORS = {"—", "-", "//"}
_COLOR_MODE_NOTES = {
    ColorMode.EXACT.value: "No other colour",
    ColorMode.INCLUDING.value: "These and maybe more",
    ColorMode.AT_MOST.value: "Nothing outside these",
}
_CURRENCY_SIGNS = {"eur": "€", "usd": "$"}
_RARITIES = ["common", "uncommon", "rare", "mythic", "special", "bonus"]


class ImportForm(forms.Form):
    file = forms.FileField(
        label="ManaBox CSV file",
        widget=forms.FileInput(attrs={"accept": ".csv"}),
    )

    def clean_file(self) -> UploadedFile[Any]:
        file: UploadedFile[Any] = self.cleaned_data["file"]
        # Checked before reading it into memory.
        if file.size is None or file.size > MAX_BYTES:
            raise forms.ValidationError("The file is larger than 5 MB")
        return file


def _set_choices(form: forms.Form, field: str, empty: str, choices: list[tuple[Any, str]]) -> None:
    choice_field = form.fields[field]
    assert isinstance(choice_field, forms.ChoiceField)
    choice_field.choices = [("", empty), *choices]


def _notes(form: forms.Form, field: str, notes: dict[str, str]) -> None:
    widget = form.fields[field].widget
    assert isinstance(widget, PopoverSelect)
    widget.notes = notes


class LocationForm(forms.Form):
    name = forms.CharField(max_length=MAX_NAME_LENGTH)


class MoveForm(forms.Form):
    """Where the ticked rows of the copy list go.

    The rows are not fields: each sends `row` with the IDs of its copies, such as "4,5,6",
    `quantity-4` with how many of them to move and `from-4` with the location it was listed in.
    """

    location = PopoverChoiceField(label="Move to", required=False)
    new_location = forms.CharField(
        label="Or to a new location", required=False, max_length=MAX_NAME_LENGTH
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # The filter form of the same page also has a `location` field.
        kwargs.setdefault("auto_id", "move_%s")
        super().__init__(*args, **kwargs)
        _set_choices(self, "location", "Choose a location", all_locations())

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        assert isinstance(self.data, MultiValueDict)
        copy_ids: list[int] = []
        origins: dict[int, int] = {}
        for row in self.data.getlist("row"):
            ids = _copy_ids(row)
            if not ids:
                raise forms.ValidationError("The ticked rows are not valid. Reload the list.")
            quantity = _positive(self.data.get(f"quantity-{ids[0]}", ""))
            if quantity is None or quantity > len(ids):
                raise forms.ValidationError(
                    f"A ticked row has a wrong quantity: choose between 1 and {len(ids)}."
                )
            copy_ids.extend(ids[:quantity])
            origin = _positive(self.data.get(f"from-{ids[0]}", ""))
            if origin is not None:
                origins.update(dict.fromkeys(ids, origin))
        data["copy_ids"] = copy_ids
        data["origins"] = origins
        return data


def _positive(value: str) -> int | None:
    # The length is checked first: the IDs are bigint, and int() refuses very long numbers.
    if value.isascii() and value.isdigit() and len(value) <= 18:
        return int(value) or None
    return None


def _copy_ids(row: str) -> list[int]:
    """The IDs in the value of a row, or nothing if any of them is not one."""
    ids = [_positive(part) for part in row.split(",")]
    return [] if None in ids else [copy_id for copy_id in ids if copy_id is not None]


class FilterForm(forms.Form):
    """The filters of the collection list, as they appear in its URL."""

    name = forms.CharField(required=False, max_length=200)
    color = forms.MultipleChoiceField(
        label="Colours",
        required=False,
        choices=_COLORS,
        widget=forms.CheckboxSelectMultiple,
    )
    color_mode = PopoverChoiceField(label="Colour match", required=False, choices=_COLOR_MODES)
    commander = forms.MultipleChoiceField(
        label="Commander colours",
        required=False,
        choices=_COLORS,
        widget=forms.CheckboxSelectMultiple,
    )
    type = forms.CharField(label="Type and subtype", required=False, max_length=200)
    rarity = forms.MultipleChoiceField(
        required=False,
        choices=[(rarity, rarity.capitalize()) for rarity in _RARITIES],
        widget=forms.CheckboxSelectMultiple,
    )
    set = PopoverChoiceField(required=False)
    mv_min = forms.DecimalField(
        label="Minimum mana value", required=False, min_value=0, max_digits=9, decimal_places=1
    )
    mv_max = forms.DecimalField(
        label="Maximum mana value", required=False, min_value=0, max_digits=9, decimal_places=1
    )
    price_min = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2)
    price_max = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2)
    location = PopoverChoiceField(required=False)

    def __init__(self, *args: Any, currency: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The range is in the currency that the list shows.
        self.currency = currency
        sign = _CURRENCY_SIGNS[currency]
        self.fields["price_min"].label = f"Minimum price ({sign})"
        self.fields["price_max"].label = f"Maximum price ({sign})"
        # Read when the form is built, not when the module is imported: they change with imports.
        sets = owned_sets()
        _set_choices(self, "set", "Any set", sets)
        _set_choices(self, "location", "Any location", all_locations())
        _notes(self, "color_mode", _COLOR_MODE_NOTES)
        _notes(self, "set", {code: code.upper() for code, _ in sets})

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        for name in ("mv", "price"):
            minimum: Decimal | None = data.get(f"{name}_min")
            maximum: Decimal | None = data.get(f"{name}_max")
            if minimum is not None and maximum is not None and minimum > maximum:
                self.add_error(f"{name}_max", "The maximum is lower than the minimum.")

        colors: list[str] = data.get("color", [])
        at_most = data.get("color_mode") == ColorMode.AT_MOST
        if _COLORLESS in colors and len(colors) > 1 and not at_most:
            self.add_error("color", "No card is both colourless and of a colour.")
        return data

    def conditions(self) -> list[Condition]:
        """What the filled fields ask for. Only for a valid form."""
        data = self.cleaned_data
        conditions: list[Condition] = []
        if data["name"]:
            conditions.append(NameContains(data["name"]))
        if data["color"]:
            conditions.append(
                ColorsMatch(
                    frozenset(data["color"]) - {_COLORLESS},
                    ColorMode(data["color_mode"] or ColorMode.EXACT),
                )
            )
        if data["commander"]:
            conditions.append(CommanderColors(frozenset(data["commander"]) - {_COLORLESS}))
        words = tuple(word for word in data["type"].split() if word not in _TYPE_SEPARATORS)
        if words:
            conditions.append(TypeHasWords(words))
        if data["rarity"]:
            conditions.append(RarityIn(tuple(data["rarity"])))
        if data["set"]:
            conditions.append(SetIs(data["set"]))
        if data["mv_min"] is not None or data["mv_max"] is not None:
            conditions.append(ManaValueBetween(data["mv_min"], data["mv_max"]))
        if data["price_min"] is not None or data["price_max"] is not None:
            conditions.append(PriceBetween(self.currency, data["price_min"], data["price_max"]))
        if data["location"]:
            conditions.append(LocationIs(int(data["location"])))
        return conditions
