import re
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils.datastructures import MultiValueDict
from django.utils.html import format_html
from django.utils.safestring import SafeString

from catalog.services import find_tags
from collection.filters import (
    ColorMode,
    ColorsMatch,
    CommanderColors,
    Condition,
    HasTags,
    LocationIs,
    ManaValueBetween,
    NameContains,
    PriceBetween,
    RarityIn,
    RulesTextHas,
    SetIs,
    TypeHasWords,
)
from collection.manabox import MAX_BYTES, MAX_NAME_LENGTH
from collection.models import Finish, RemovalReason
from collection.services import (
    MAX_QUANTITY,
    BoxChoice,
    BoxPreview,
    all_locations,
    owned_sets,
    owned_tags,
)
from collection.templatetags.display import SYMBOL_URL, label
from collection.widgets import (
    PopoverChoiceField,
    PopoverMultipleChoiceField,
    PopoverSelect,
    TagCheckboxes,
)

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
# A phone or a word processor may type these instead of the ones in the rules texts.
_STRAIGHT_QUOTES = str.maketrans({"“": '"', "”": '"', "’": "'"})
# A phrase between quotes, or a word. A quote that is not closed belongs to neither.
_SEARCH_PART = re.compile(r'"([^"]*)"|([^\s"]+)')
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


class BoxForm(forms.Form):
    """Whether to import one binder of the previewed file, and where to."""

    ticked = forms.BooleanField(required=False)
    # Sent back, so that a form sent twice adds once.
    seen = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    # Only shown for a binder that was imported before.
    add = forms.ChoiceField(
        required=False,
        choices=[("new", "Add only the new copies"), ("all", "Add all copies")],
        widget=forms.RadioSelect,
    )
    location = PopoverChoiceField(label="Location", required=False)
    new_location = forms.CharField(
        label="Or a new location", required=False, max_length=MAX_NAME_LENGTH
    )

    def __init__(
        self,
        *args: Any,
        preview: BoxPreview,
        locations: list[tuple[int, str]],
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.preview = preview
        _set_choices(self, "location", "New location", locations)

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        # Otherwise the box would be left out without a word.
        if data.get("add") == "all" and not data.get("ticked"):
            self.add_error("ticked", "Tick the box to add its copies.")
        typed = data.get("new_location", "")
        # The suggested name is still in its field when a location is chosen instead.
        if data.get("location") and typed == self.preview.binder:
            data["new_location"] = ""
        elif typed:
            data["location"] = ""
        elif data.get("ticked") and not data.get("location"):
            self.add_error("location", "Choose a location or type a new one.")
        return data

    def choice(self) -> BoxChoice | None:
        """What was asked for this box, if it was ticked. Only for a valid form."""
        data = self.cleaned_data
        if not data["ticked"]:
            return None
        return BoxChoice(
            binder=self.preview.binder,
            location_id=int(data["location"]) if data["location"] else None,
            new_location=data["new_location"],
            add_all=data["add"] == "all",
            seen=data["seen"],
        )


if TYPE_CHECKING:
    _BoxFormSetBase = forms.BaseFormSet[BoxForm]
else:
    _BoxFormSetBase = forms.BaseFormSet


class _BaseBoxFormSet(_BoxFormSetBase):
    """One `BoxForm` per previewed binder, filled with what the page suggests."""

    def __init__(self, *args: Any, previews: list[BoxPreview], **kwargs: Any) -> None:
        self.previews = previews
        self.locations = all_locations()
        ids = {name: pk for pk, name in self.locations}
        initial = [
            {
                "ticked": not preview.warning,
                "seen": preview.seen,
                "add": "new",
                "location": ids.get(preview.binder, ""),
                "new_location": "" if preview.binder in ids else preview.binder,
            }
            for preview in previews
        ]
        kwargs.update(initial=initial, prefix="box")
        super().__init__(*args, **kwargs)

    def total_form_count(self) -> int:
        # The boxes of the file, whatever the request says.
        return len(self.previews)

    def get_form_kwargs(self, index: int | None) -> dict[str, Any]:
        assert index is not None  # there is no empty form
        return {"preview": self.previews[index], "locations": self.locations}

    def choices(self) -> list[BoxChoice]:
        return [choice for form in self.forms if (choice := form.choice()) is not None]


# The factory sets the class attributes; the cast keeps the type of the base.
BoxFormSet = cast(
    type[_BaseBoxFormSet], forms.formset_factory(BoxForm, formset=_BaseBoxFormSet, extra=0)
)


def _search_parts(typed: str) -> tuple[str, ...]:
    found = _SEARCH_PART.findall(typed.translate(_STRAIGHT_QUOTES))
    return tuple(part for phrase, word in found if (part := (phrase or word).strip()))


def _set_choices(form: forms.Form, field: str, empty: str, choices: list[tuple[Any, str]]) -> None:
    choice_field = form.fields[field]
    assert isinstance(choice_field, forms.ChoiceField)
    choice_field.choices = [("", empty), *choices]


def _notes(form: forms.Form, field: str, notes: dict[str, str]) -> None:
    widget = form.fields[field].widget
    assert isinstance(widget, PopoverSelect)
    widget.notes = notes


# ManaBox's codes, which the overlap warning of an import compares exactly. Only the ones seen
# in an export are offered. The first one is the default.
LANGUAGES = [("en", "English"), ("es", "Spanish"), ("ja", "Japanese")]
CONDITIONS = [
    (code, label(code)) for code in ("near_mint", "excellent", "good", "light_played", "played")
]


class CardSearchForm(forms.Form):
    """How a printing is found. It appears in the URL of the add page."""

    name = forms.CharField(required=False, max_length=200)
    set = forms.CharField(label="Set code", required=False, max_length=10)
    number = forms.CharField(label="Collector number", required=False, max_length=20)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("auto_id", "search_%s")
        super().__init__(*args, **kwargs)


class AddForm(forms.Form):
    """The copies of one printing to add."""

    card = forms.UUIDField(widget=forms.HiddenInput)
    # New in every form, so that sending one twice adds once (ADR 0023).
    key = forms.UUIDField(widget=forms.HiddenInput)
    finish = forms.ChoiceField(widget=forms.RadioSelect(attrs={"autofocus": True}))
    quantity = forms.IntegerField(min_value=1, max_value=MAX_QUANTITY, initial=1)
    language = PopoverChoiceField(choices=LANGUAGES)
    condition = PopoverChoiceField(choices=CONDITIONS)
    location = PopoverChoiceField(required=False)
    new_location = forms.CharField(
        label="Or a new location", required=False, max_length=MAX_NAME_LENGTH
    )

    def __init__(self, *args: Any, finishes: list[str], **kwargs: Any) -> None:
        kwargs.setdefault("auto_id", "add_%s")
        super().__init__(*args, **kwargs)
        # An empty list means that the finishes of the card are not known yet (ADR 0022).
        choices = [(finish, label(finish)) for finish in finishes or Finish.values]
        finish_field = self.fields["finish"]
        assert isinstance(finish_field, forms.ChoiceField)
        finish_field.choices = choices
        finish_field.initial = choices[0][0]
        _set_choices(self, "location", "Choose a location", all_locations())

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        # A typed name wins: the list still holds the location of the last card.
        if data.get("new_location"):
            data["location"] = ""
        elif not data.get("location"):
            self.add_error("location", "Choose a location or type a new one.")
        return data


class LocationForm(forms.Form):
    name = forms.CharField(max_length=MAX_NAME_LENGTH)


class RowsForm(forms.Form):
    """The ticked rows of a list of copies.

    The rows are not fields: each sends `row` with the IDs of its copies, such as "4,5,6",
    `quantity-4` with how many of them are chosen and `from-4` with the location it was listed in.
    """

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


class MoveForm(RowsForm):
    """Where the ticked rows of the copy list go."""

    location = PopoverChoiceField(label="Move to", required=False)
    new_location = forms.CharField(
        label="Or to a new location", required=False, max_length=MAX_NAME_LENGTH
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # The filter form of the same page also has a `location` field.
        kwargs.setdefault("auto_id", "move_%s")
        super().__init__(*args, **kwargs)
        _set_choices(self, "location", "Choose a location", all_locations())


class CopiesForm(forms.Form):
    """An action on chosen copies, which travel as one field of IDs such as "4,5,6"."""

    # One field, because Django refuses a request with more than 1000. Without IDs, or with
    # wrong ones, the list is empty and the service says that no copies are selected.
    copies = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean_copies(self) -> list[int]:
        return _copy_ids(self.cleaned_data["copies"])


_NO_CHANGE = "Do not change"


class EditForm(CopiesForm):
    """What to correct in the chosen copies."""

    card = PopoverChoiceField(label="Printing", required=False)
    finish = PopoverChoiceField(required=False, choices=[("", _NO_CHANGE), *Finish.choices])
    language = PopoverChoiceField(required=False, choices=[("", _NO_CHANGE), *LANGUAGES])
    condition = PopoverChoiceField(required=False, choices=[("", _NO_CHANGE), *CONDITIONS])

    def __init__(self, *args: Any, printings: list[tuple[str, str]], **kwargs: Any) -> None:
        kwargs.setdefault("auto_id", "edit_%s")
        super().__init__(*args, **kwargs)
        # There is a printing to choose only when the copies have one name.
        if printings:
            _set_choices(self, "card", _NO_CHANGE, printings)
        else:
            del self.fields["card"]


class RemoveForm(CopiesForm):
    """Why the chosen copies leave the collection."""

    # The service asks for a reason.
    reason = forms.ChoiceField(
        required=False, choices=RemovalReason.choices, widget=forms.RadioSelect
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("auto_id", "remove_%s")
        super().__init__(*args, **kwargs)


def _tag_choices(data: Any) -> list[tuple[str, str]]:
    """The tags of owned cards, and any other existing one that the address asks for.

    So a link from the page of a card that is not owned finds nothing, and is not an error.
    """
    choices = {str(tag_id): name for tag_id, name in owned_tags()}
    typed = data.getlist("tag") if isinstance(data, MultiValueDict) else []
    asked = [tag_id for value in typed if value not in choices and (tag_id := _uuid(value))]
    if asked:
        choices |= {str(tag_id): name for tag_id, name in find_tags(asked)}
        return sorted(choices.items(), key=lambda choice: choice[1])
    return list(choices.items())


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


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
    text = forms.CharField(
        label="Rules text",
        required=False,
        max_length=200,
        help_text='Put a phrase in "quotes".',
    )
    tag = PopoverMultipleChoiceField(label="Oracle tags", required=False, widget=TagCheckboxes)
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
        tag_field = self.fields["tag"]
        assert isinstance(tag_field, forms.MultipleChoiceField)
        tag_field.choices = _tag_choices(self.data)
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
        parts = _search_parts(data["text"])
        if parts:
            conditions.append(RulesTextHas(parts))
        if data["tag"]:
            conditions.append(HasTags(tuple(UUID(tag_id) for tag_id in data["tag"])))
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
