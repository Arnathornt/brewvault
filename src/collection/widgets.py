from typing import Any

from django import forms
from django.forms.utils import pretty_name

# The button names the ticked choices up to this many, and counts them above it.
_NAMED_ON_BUTTON = 2


class PopoverSelect(forms.RadioSelect):
    """One choice out of a list: a button that opens a panel of radios.

    A browser lets CSS style this fully, unlike the open menu of a `<select>`. The browser
    also opens and closes the panel and sends the radios; `controls.js` adds the rest.
    """

    template_name = "collection/widgets/popover_select.html"
    # One button stands for the field, so it has a label and not a fieldset.
    use_fieldset = False

    def __init__(self) -> None:
        super().__init__()
        # A second line under a choice, by value.
        self.notes: dict[str, str] = {}
        # The title of the panel. A field without a label of its own leaves it empty.
        self.heading = ""

    def id_for_label(self, id_: str, index: str | None = None) -> str:
        return id_ if index is None else f"{id_}_{index}"

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        options = [option for _, group, _ in widget["optgroups"] for option in group]
        for option in options:
            option["note"] = self.notes.get(str(option["value"]), "")
        chosen = next((option for option in options if option["selected"]), None)
        # With nothing sent, a `<select>` shows its first choice. So does this.
        if chosen is None and options:
            chosen = options[0]
            chosen["attrs"]["checked"] = True
        widget["options"] = options
        widget["chosen"] = chosen
        widget["heading"] = self.heading or pretty_name(name)
        return context


class PopoverChoiceField(forms.ChoiceField):
    """A choice field drawn as a `PopoverSelect`."""

    widget = PopoverSelect

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        # The default field template writes the label for a single input, without its ID.
        self.template_name = "collection/widgets/popover_field.html"
        assert isinstance(self.widget, PopoverSelect)
        self.widget.heading = str(self.label or "")


class PopoverCheckboxes(forms.CheckboxSelectMultiple):
    """Several choices out of a long list: like `PopoverSelect`, with checkboxes."""

    template_name = "collection/widgets/popover_checkboxes.html"
    use_fieldset = False
    # What the button says with nothing ticked.
    empty_label = "Any"
    # The word for the choices when there are too many to name on the button.
    plural = "chosen"

    def __init__(self) -> None:
        super().__init__()
        # The title of the panel. A field without a label of its own leaves it empty.
        self.heading = ""

    def id_for_label(self, id_: str, index: str | None = None) -> str:
        return id_ if index is None else f"{id_}_{index}"

    def get_context(self, name: str, value: Any, attrs: dict[str, Any] | None) -> dict[str, Any]:
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        options = [option for _, group, _ in widget["optgroups"] for option in group]
        ticked = [str(option["label"]) for option in options if option["selected"]]
        widget["options"] = options
        widget["heading"] = self.heading or pretty_name(name)
        widget["empty_label"] = self.empty_label
        widget["plural"] = self.plural
        if not ticked:
            widget["summary"] = self.empty_label
        elif len(ticked) <= _NAMED_ON_BUTTON:
            widget["summary"] = ", ".join(ticked)
        else:
            widget["summary"] = f"{len(ticked)} {self.plural}"
        return context


class TagCheckboxes(PopoverCheckboxes):
    empty_label = "Any tag"
    plural = "tags"


class PopoverMultipleChoiceField(forms.MultipleChoiceField):
    """A choice of several drawn as a `PopoverCheckboxes`."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.template_name = "collection/widgets/popover_field.html"
        assert isinstance(self.widget, PopoverCheckboxes)
        self.widget.heading = str(self.label or "")
