"""Django's system checks. They need the database (ADR 0026), so they run here."""

import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_the_system_checks_pass() -> None:
    call_command("check", fail_level="WARNING")
