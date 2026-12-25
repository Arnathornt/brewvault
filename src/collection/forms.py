from decimal import Decimal
from typing import Any

from django import forms
from django.core.files.uploadedfile import UploadedFile

from collection.filters import (
    ColorMode,
    ColorsMatch,
    Condition,
    LocationIs,
    ManaValueBetween,
    NameContains,
    RarityIn,
    SetIs,
    TypeHasWords,
)
from collection.manabox import MAX_BYTES
from collection.services import all_locations, owned_sets

_COLORLESS = "C"
_COLORS = [
    ("W", "White"),
    ("U", "Blue"),
    ("B", "Black"),
    ("R", "Red"),
    ("G", "Green"),
    (_COLORLESS, "Colourless"),
]
_COLOR_MODES = [
    (ColorMode.EXACT.value, "Exactly these colours"),
    (ColorMode.INCLUDING.value, "Including these colours"),
    (ColorMode.AT_MOST.value, "At most these colours"),
]
# They separate the parts of a type line and are not words of it.
_TYPE_SEPARATORS = {"—", "-", "//"}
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


class FilterForm(forms.Form):
    """The filters of the collection list, as they appear in its URL."""

    name = forms.CharField(required=False, max_length=200)
    color = forms.MultipleChoiceField(
        label="Colours",
        required=False,
        choices=_COLORS,
        widget=forms.CheckboxSelectMultiple,
    )
    color_mode = forms.ChoiceField(label="Colour match", required=False, choices=_COLOR_MODES)
    type = forms.CharField(label="Type and subtype", required=False, max_length=200)
    rarity = forms.MultipleChoiceField(
        required=False,
        choices=[(rarity, rarity.capitalize()) for rarity in _RARITIES],
        widget=forms.CheckboxSelectMultiple,
    )
    set = forms.ChoiceField(required=False)
    mv_min = forms.DecimalField(
        label="Minimum mana value", required=False, min_value=0, max_digits=9, decimal_places=1
    )
    mv_max = forms.DecimalField(
        label="Maximum mana value", required=False, min_value=0, max_digits=9, decimal_places=1
    )
    location = forms.ChoiceField(required=False)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Read when the form is built, not when the module is imported: they change with imports.
        self._set_choices("set", "Any set", owned_sets())
        self._set_choices("location", "Any location", all_locations())

    def _set_choices(self, field: str, empty: str, choices: list[tuple[Any, str]]) -> None:
        choice_field = self.fields[field]
        assert isinstance(choice_field, forms.ChoiceField)
        choice_field.choices = [("", empty), *choices]

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        minimum: Decimal | None = data.get("mv_min")
        maximum: Decimal | None = data.get("mv_max")
        if minimum is not None and maximum is not None and minimum > maximum:
            self.add_error("mv_max", "The maximum is lower than the minimum.")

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
        words = tuple(word for word in data["type"].split() if word not in _TYPE_SEPARATORS)
        if words:
            conditions.append(TypeHasWords(words))
        if data["rarity"]:
            conditions.append(RarityIn(tuple(data["rarity"])))
        if data["set"]:
            conditions.append(SetIs(data["set"]))
        if data["mv_min"] is not None or data["mv_max"] is not None:
            conditions.append(ManaValueBetween(data["mv_min"], data["mv_max"]))
        if data["location"]:
            conditions.append(LocationIs(int(data["location"])))
        return conditions
