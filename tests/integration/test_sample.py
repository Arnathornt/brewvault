"""The made-up data of the Local environment (ADR 0014)."""

import csv
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import Client, override_settings

from catalog.models import Card
from collection.models import Copy

pytestmark = pytest.mark.django_db

SAMPLE_CSV = Path(__file__).parents[1] / "fixtures" / "sample-manabox.csv"


@override_settings(DEBUG=True)
def test_the_sample_csv_imports_into_the_sample_catalog(client: Client) -> None:
    call_command("load_sample_catalog")
    content = SAMPLE_CSV.read_bytes()
    rows = list(csv.DictReader(content.decode().splitlines()))

    preview = client.post("/imports/new/", {"file": SimpleUploadedFile("sample.csv", content)})
    formset = preview.context["formset"]
    data = {"sha256": preview.context["sha256"]}
    for form in (formset.management_form, *formset):
        for field in form:
            value = field.value()
            if not (value is None or value is False or value == ""):
                data[field.html_name] = value
    response = client.post(
        "/imports/new/", {"file": SimpleUploadedFile("sample.csv", content), **data}
    )

    assert response.status_code == 200
    assert Copy.objects.count() == sum(int(row["Quantity"]) for row in rows)
    assert Copy.objects.values("location").distinct().count() > 1


@override_settings(DEBUG=False)
def test_the_sample_catalog_is_refused_without_debug() -> None:
    with pytest.raises(CommandError, match="Local"):
        call_command("load_sample_catalog")

    assert not Card.objects.exists()
