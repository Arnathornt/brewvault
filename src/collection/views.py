import hashlib
from typing import Any

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from collection.forms import ImportForm
from collection.manabox import ManaBoxError, read_export
from collection.services import ConfirmationRequired, UnknownCards, import_copies


@require_http_methods(["GET", "POST"])
def import_new(request: HttpRequest) -> HttpResponse:
    context: dict[str, Any] = {}
    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            file = form.cleaned_data["file"]
            content = file.read()
            sha256 = hashlib.sha256(content).hexdigest()
            try:
                export = read_export(content)
                context["result"] = import_copies(
                    export.rows,
                    file_name=file.name,
                    sha256=sha256,
                    # The confirmation names a file, so it cannot cover a different one.
                    confirmed=request.POST.get("confirm") == sha256,
                    imports_before=_number(request.POST.get("imports_before")),
                )
                context["export"] = export
            except ManaBoxError as error:
                form.add_error("file", str(error))
            except UnknownCards as error:
                form.add_error("file", "Nothing was imported: some cards are not in the catalog.")
                context["unknown"] = error.rows
            except ConfirmationRequired as warning:
                form.add_error("file", "This upload added nothing. Confirm to add the copies.")
                context["warning"] = warning
                context["sha256"] = sha256
    else:
        form = ImportForm()
    context["form"] = form
    return render(request, "collection/import.html", context, status=422 if form.errors else 200)


def _number(value: str | None) -> int | None:
    return int(value) if value and value.isascii() and value.isdigit() and len(value) <= 9 else None
