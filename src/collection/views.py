import hashlib
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from catalog.services import find_card, printings, search_cards
from collection.filters import CardIs, CopyIn
from collection.forms import (
    AddForm,
    BoxFormSet,
    CardSearchForm,
    EditForm,
    FilterForm,
    ImportForm,
    LocationForm,
    MoveForm,
    RemoveForm,
    RowsForm,
)
from collection.manabox import ManaBoxError, read_export
from collection.services import (
    SORT_COLUMNS,
    AddError,
    AlreadyAdded,
    BoxError,
    BoxesChanged,
    EditError,
    ImportRow,
    LocationNameError,
    MoveError,
    RemoveError,
    UndoError,
    UnknownCards,
    add_copies,
    all_locations,
    bring_back_copies,
    count_copies,
    create_location,
    edit_copies,
    find_location,
    find_movement,
    import_copies,
    last_additions,
    list_copies,
    list_locations,
    list_moved_copies,
    list_movements,
    list_removed_copies,
    move_copies,
    movement_routes,
    preview_import,
    price_history,
    remove_copies,
    rename_location,
    undo_addition,
    undo_movement,
)
from collection.templatetags import display

_ROWS_PER_PAGE = 100
_MOVEMENTS_PER_PAGE = 50
# What stays filled in for the next card, besides the set.
_KEPT = ("location", "language", "condition")


@require_GET
def copy_list(request: HttpRequest) -> HttpResponse:
    return _render_copy_list(request, MoveForm())


# Not stored by the browser: Back must ask for a form with a new key (ADR 0023).
@never_cache
@require_http_methods(["GET", "POST"])
def copy_add(request: HttpRequest) -> HttpResponse:
    """Find a printing and add copies of it. The search is in the URL, also while adding."""
    search = CardSearchForm(request.GET)
    valid = search.is_valid()
    name, set_code, number = (
        search.cleaned_data.get(field, "") for field in ("name", "set", "number")
    )
    # With a field left out, the search would be wider than what was typed.
    searched = valid and bool(name or number)
    posted = request.method == "POST"
    card_id = _uuid((request.POST if posted else request.GET).get("card", ""))
    card = find_card(card_id) if card_id else None
    context: dict[str, Any] = {"search": search, "searched": searched}
    if card is None and not posted and searched:
        matches = Paginator(search_cards(name, set_code, number), _ROWS_PER_PAGE)
        page = matches.get_page(request.GET.get("page"))
        # One match needs no choosing.
        if matches.count == 1:
            card = page[0]
        else:
            context["page"] = page

    form = None
    if card is not None:
        if posted:
            form = AddForm(request.POST, finishes=card.finishes)
            if form.is_valid():
                response = _add(request, card.pk, form, set_code)
                if response:
                    return response
        else:
            initial = {key: request.GET[key] for key in _KEPT if key in request.GET}
            form = AddForm(
                initial=initial | {"card": card.pk, "key": uuid4()}, finishes=card.finishes
            )

    # For a pile of one set, only the number is typed each time.
    focus = "number" if set_code else "name"
    if form is None:
        search.fields[focus].widget.attrs["autofocus"] = True
    context |= {
        "card": card,
        "form": form,
        "unknown_card": posted and card is None,
        "kept": [(key, request.GET[key]) for key in _KEPT if key in request.GET],
        "additions": last_additions(),
    }
    status = 422 if posted else 200
    return render(request, "collection/copy_add.html", context, status=status)


def _add(request: HttpRequest, card_id: UUID, form: AddForm, set_code: str) -> HttpResponse | None:
    """Add the copies and go on to the next card, or put the problem in the form."""
    data = form.cleaned_data
    location_id = int(data["location"]) if data["location"] else None
    try:
        result = add_copies(
            card_id,
            finish=data["finish"],
            language=data["language"],
            condition=data["condition"],
            quantity=data["quantity"],
            key=data["key"],
            location_id=location_id,
            new_location=data["new_location"],
        )
    except AlreadyAdded as error:
        messages.info(request, str(error))
        # The browser shows only this answer to a double Enter, so it keeps the location too.
        name = data["new_location"]
        location_id = location_id or next(
            (pk for pk, existing in all_locations() if existing == name), None
        )
    except AddError as error:
        form.add_error(None, str(error))
        return None
    else:
        copies = "copy" if result.added == 1 else "copies"
        messages.success(
            request,
            f"{result.added} {copies} of {result.card_name} added to {result.location_name}.",
        )
        location_id = result.location_id
    kept = {
        "set": set_code,
        "location": location_id,
        "language": data["language"],
        "condition": data["condition"],
    }
    query = urlencode({key: value for key, value in kept.items() if value})
    return HttpResponseRedirect(f"{reverse('collection:copy-add')}?{query}")


@require_GET
def card_detail(request: HttpRequest, card_id: UUID) -> HttpResponse:
    card = find_card(card_id)
    if card is None:
        raise Http404("There is no such card")
    page = Paginator(price_history(card_id), _ROWS_PER_PAGE).get_page(request.GET.get("page"))
    context = {"card": card, "copies": list_copies([CardIs(card_id)]), "page": page}
    return render(request, "collection/card_detail.html", context)


@require_POST
def movement_new(request: HttpRequest) -> HttpResponse:
    """Move the ticked copies and go back to the list, with the filters that are in the URL."""
    form = MoveForm(request.POST)
    if form.is_valid():
        location = form.cleaned_data["location"]
        try:
            result = move_copies(
                form.cleaned_data["copy_ids"],
                location_id=int(location) if location else None,
                new_location=form.cleaned_data["new_location"],
                expected_origins=form.cleaned_data["origins"],
            )
        except MoveError as error:
            form.add_error(None, str(error))
        else:
            copies = "copy" if result.moved == 1 else "copies"
            messages.success(request, f"{result.moved} {copies} moved to {result.location_name}.")
            return _redirect_with_query(request, "collection:copy-list")
    return _render_copy_list(request, form)


@require_POST
def copy_selected(request: HttpRequest) -> HttpResponse:
    """The page to edit or remove the ticked copies."""
    form = MoveForm(request.POST)
    if form.is_valid():
        ids = form.cleaned_data["copy_ids"]
        if not ids:
            form.add_error(None, "No copies are selected.")
        # From an old list: the edit page could only fail.
        elif count_copies([CopyIn(tuple(ids))]) != len(set(ids)):
            form.add_error(None, "Some of the ticked copies are no longer in the collection.")
        else:
            return _render_copy_edit(request, ids)
    return _render_copy_list(request, form)


@require_POST
def copy_edit(request: HttpRequest) -> HttpResponse:
    ids = _posted_copies(request)
    form = EditForm(request.POST, printings=_printing_choices(ids))
    if form.is_valid():
        data = form.cleaned_data
        try:
            changed = edit_copies(
                data["copies"],
                card_id=_uuid(data.get("card", "")),
                finish=data["finish"],
                language=data["language"],
                condition=data["condition"],
            )
        except EditError as error:
            form.add_error(None, str(error))
        else:
            copies = "copy" if changed == 1 else "copies"
            messages.success(request, f"{changed} {copies} changed.")
            return _redirect_with_query(request, "collection:copy-list")
    return _render_copy_edit(request, ids, edit_form=form)


@require_POST
def copy_remove(request: HttpRequest) -> HttpResponse:
    ids = _posted_copies(request)
    form = RemoveForm(request.POST)
    if form.is_valid():
        reason = form.cleaned_data["reason"]
        try:
            removed = remove_copies(form.cleaned_data["copies"], reason)
        except RemoveError as error:
            form.add_error(None, str(error))
        else:
            copies = "copy" if removed == 1 else "copies"
            messages.success(request, f"{removed} {copies} removed ({reason}).")
            return _redirect_with_query(request, "collection:copy-list")
    return _render_copy_edit(request, ids, remove_form=form)


@require_POST
def addition_undo(request: HttpRequest, addition_id: int) -> HttpResponse:
    removed = undo_addition(addition_id)
    if removed:
        copies = "copy" if removed == 1 else "copies"
        messages.success(request, f"Addition undone: {removed} {copies} removed (mistake).")
    else:
        messages.info(request, "There was nothing left to undo.")
    return _redirect_with_query(request, "collection:copy-add")


@require_http_methods(["GET", "POST"])
def removal_list(request: HttpRequest) -> HttpResponse:
    """The copies that left the collection, and the form to bring them back."""
    form = RowsForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            returned = bring_back_copies(form.cleaned_data["copy_ids"])
        except RemoveError as error:
            form.add_error(None, str(error))
        else:
            copies = "copy" if returned == 1 else "copies"
            messages.success(request, f"{returned} {copies} back in the collection.")
            return _redirect_with_query(request, "collection:removal-list")
    page = Paginator(list_removed_copies(), _ROWS_PER_PAGE).get_page(request.GET.get("page"))
    context = {
        "form": form,
        "page": page,
        "rows": [_move_fields(request, dict(row)) for row in page],
    }
    return render(
        request, "collection/removal_list.html", context, status=422 if form.errors else 200
    )


def _posted_copies(request: HttpRequest) -> list[int]:
    form = RemoveForm(request.POST)
    form.is_valid()
    ids: list[int] = form.cleaned_data.get("copies", [])
    return ids


def _printing_choices(copy_ids: list[int]) -> list[tuple[str, str]]:
    """The printings that the copies can change to: none unless they all have one name."""
    names = {row["name"] for row in list_copies([CopyIn(tuple(copy_ids))])}
    if len(names) != 1:
        return []
    return [
        (str(card.pk), f"{card.set_name} · {card.set_code.upper()} {card.collector_number}")
        for card in printings(names.pop())
    ]


def _render_copy_edit(
    request: HttpRequest,
    copy_ids: list[int],
    *,
    edit_form: EditForm | None = None,
    remove_form: RemoveForm | None = None,
) -> HttpResponse:
    ids = {"copies": ",".join(str(copy_id) for copy_id in copy_ids)}
    context = {
        "rows": list_copies([CopyIn(tuple(copy_ids))]),
        "total": count_copies([CopyIn(tuple(copy_ids))]),
        "edit_form": edit_form or EditForm(initial=ids, printings=_printing_choices(copy_ids)),
        "remove_form": remove_form or RemoveForm(initial=ids),
    }
    failed = any(form is not None and form.errors for form in (edit_form, remove_form))
    return render(request, "collection/copy_edit.html", context, status=422 if failed else 200)


def _redirect_with_query(request: HttpRequest, view: str) -> HttpResponse:
    """Go to a page with the filters or search that are in the URL."""
    query = request.GET.urlencode()
    url = reverse(view)
    return HttpResponseRedirect(f"{url}?{query}" if query else url)


def _render_copy_list(request: HttpRequest, move_form: MoveForm) -> HttpResponse:
    # Not a filter, but it is the currency of the price range.
    currency = "usd" if request.GET.get("currency") == "usd" else "eur"
    form = FilterForm(request.GET, currency=currency)
    sort, descending = _sort(request.GET.get("sort", ""))
    order = f"-{sort}" if descending else sort
    # How the list is shown, not which copies are in it: "Clear filters" keeps it.
    shown = {
        "currency": currency if currency != "eur" else "",
        "sort": order if order != "name" else "",
    }
    context: dict[str, Any] = {
        "form": form,
        # The two ends of a range share a line.
        "half_width": ("mv_min", "mv_max", "price_min", "price_max"),
        "move_form": move_form,
        "currency": currency,
        "sort": shown["sort"],
        "shown": urlencode({key: value for key, value in shown.items() if value}),
        "columns": {key: _column(key, sort, descending) for key in SORT_COLUMNS},
        # With a price order or range, the other currency puts other rows on each page.
        "currency_page": None if _by_price(request, sort) else request.GET.get("page"),
    }
    if form.is_valid():
        conditions = form.conditions()
        copies = list_copies(conditions, sort=sort, descending=descending, currency=currency)
        paginator = Paginator(copies, _ROWS_PER_PAGE)
        page = paginator.get_page(request.GET.get("page"))
        context["page"] = page
        context["rows"] = [_move_fields(request, dict(row)) for row in page]
        context["total"] = count_copies(conditions)
        context["filtered"] = bool(conditions)
    status = 422 if form.errors or move_form.errors else 200
    return render(request, "collection/copy_list.html", context, status=status)


def _by_price(request: HttpRequest, sort: str) -> bool:
    """Whether the rows of the list depend on the currency."""
    return sort == "price" or any(request.GET.get(name) for name in ("price_min", "price_max"))


def _sort(value: str) -> tuple[str, bool]:
    """The column and direction of a value such as `-price`. By name if it is not one."""
    column = value.removeprefix("-")
    return (column, value.startswith("-")) if column in SORT_COLUMNS else ("name", False)


def _column(column: str, sort: str, descending: bool) -> dict[str, str]:
    """For its header: the order it has now, and the one that a click asks for."""
    if column != sort:
        return {"order": "", "next": column}
    if descending:
        return {"order": "descending", "next": column}
    return {"order": "ascending", "next": f"-{column}"}


def _move_fields(request: HttpRequest, row: dict[str, Any]) -> dict[str, Any]:
    """Add what the move form needs, keeping what was ticked and typed."""
    value = ",".join(str(copy_id) for copy_id in row["copy_ids"])
    quantity_name = f"quantity-{row['copy_ids'][0]}"
    from_name = f"from-{row['copy_ids'][0]}"
    # A row whose copies have changed location since it was ticked is not ticked again.
    listed_in = request.POST.get(from_name, str(row["location_id"]))
    return row | {
        "value": value,
        "from_name": from_name,
        "ticked": value in request.POST.getlist("row") and listed_in == str(row["location_id"]),
        "quantity_name": quantity_name,
        "chosen": request.POST.get(quantity_name, row["quantity"]),
        "label": (
            f"{row['name']}, {row['set_code'].upper()} {row['collector_number']}, "
            f"{display.label(row['finish'])}, {row['language'].upper()}, "
            f"{display.label(row['condition'])}, in {row['location_name']}"
        ),
    }


@require_GET
def history(request: HttpRequest) -> HttpResponse:
    return _render_history(request)


@require_GET
def movement_detail(request: HttpRequest, movement_id: int) -> HttpResponse:
    movement = find_movement(movement_id)
    if movement is None:
        raise Http404("There is no such movement")
    page = Paginator(list_moved_copies(movement.pk), _ROWS_PER_PAGE).get_page(
        request.GET.get("page")
    )
    context = {"movement": movement, "page": page}
    return render(request, "collection/movement_detail.html", context)


@require_POST
def movement_undo(request: HttpRequest, movement_id: int) -> HttpResponse:
    if find_movement(movement_id) is None:
        raise Http404("There is no such movement")
    try:
        moved = undo_movement(movement_id)
    except UndoError as error:
        return _render_history(request, str(error))
    copies = "copy" if moved == 1 else "copies"
    messages.success(request, f"{moved} {copies} moved back.")
    return redirect("collection:history")


def _render_history(request: HttpRequest, error: str = "") -> HttpResponse:
    page = Paginator(list_movements(), _MOVEMENTS_PER_PAGE).get_page(request.GET.get("page"))
    routes = movement_routes(movement.pk for movement in page)
    context = {
        "page": page,
        "rows": [(movement, routes.get(movement.pk, [])) for movement in page],
        "error": error,
    }
    return render(request, "collection/history.html", context, status=422 if error else 200)


@require_http_methods(["GET", "POST"])
def location_list(request: HttpRequest) -> HttpResponse:
    form = LocationForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            location = create_location(form.cleaned_data["name"])
        except LocationNameError as error:
            form.add_error("name", str(error))
        else:
            messages.success(request, f"Location {location.name} created.")
            return redirect("collection:location-list")
    context = {"form": form, "locations": list_locations()}
    status = 422 if form.errors else 200
    return render(request, "collection/location_list.html", context, status=status)


@require_http_methods(["GET", "POST"])
def location_edit(request: HttpRequest, location_id: int) -> HttpResponse:
    location = find_location(location_id)
    if location is None:
        raise Http404("There is no such location")
    form = LocationForm(
        request.POST if request.method == "POST" else None, initial={"name": location.name}
    )
    if form.is_valid():
        name = form.cleaned_data["name"]
        try:
            rename_location(location.pk, name)
        except LocationNameError as error:
            form.add_error("name", str(error))
        else:
            messages.success(request, f"{location.name} renamed to {name}.")
            return redirect("collection:location-list")
    context = {"form": form, "location": location}
    status = 422 if form.errors else 200
    return render(request, "collection/location_edit.html", context, status=status)


@require_http_methods(["GET", "POST"])
def import_new(request: HttpRequest) -> HttpResponse:
    context: dict[str, Any] = {}
    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            file = form.cleaned_data["file"]
            content = file.read()
            try:
                export = read_export(content)
            except ManaBoxError as error:
                form.add_error("file", str(error))
            else:
                context.update(_import_boxes(request, export.rows, file.name, content))
    else:
        form = ImportForm()
    context["form"] = form
    formset = context.get("formset")
    failed = (
        form.errors
        or context.get("error")
        or (formset and formset.is_bound and any(formset.errors))
    )
    return render(request, "collection/import.html", context, status=422 if failed else 200)


def _import_boxes(
    request: HttpRequest, rows: list[ImportRow], file_name: str, content: bytes
) -> dict[str, Any]:
    """Preview the boxes of a file, or import the ticked ones if this file was previewed."""
    sha256 = hashlib.sha256(content).hexdigest()
    previews = preview_import(rows)
    previewed = request.POST.get("sha256")
    if previewed != sha256:
        context: dict[str, Any] = {"formset": BoxFormSet(previews=previews), "sha256": sha256}
        if previewed:
            context["notice"] = (
                "This is a different file from the one you previewed. Nothing was added."
            )
        return context

    formset = BoxFormSet(request.POST, previews=previews)
    context = {"formset": formset, "sha256": sha256}
    if not formset.is_valid():
        context["error"] = "Nothing was added. Check the boxes below."
        return context
    try:
        result = import_copies(rows, file_name=file_name, sha256=sha256, boxes=formset.choices())
    except UnknownCards as error:
        context["error"] = "Nothing was imported: some cards are not in the catalog."
        context["unknown"] = error.rows
    except BoxesChanged as error:
        context["error"] = str(error)
        context["formset"] = BoxFormSet(previews=preview_import(rows))
    except BoxError as error:
        context["error"] = str(error)
    else:
        return {"result": result}
    return context


def _uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


def _number(value: str | None) -> int | None:
    return int(value) if value and value.isascii() and value.isdigit() and len(value) <= 9 else None
