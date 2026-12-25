from unittest.mock import patch

import pytest
from django.db import Error, InterfaceError, OperationalError
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import Client


# InterfaceError is not a subclass of DatabaseError, so both branches of the hierarchy are covered.
@pytest.mark.parametrize("error_class", [OperationalError, InterfaceError])
def test_health_is_unavailable_and_hides_the_error(
    client: Client, error_class: type[Error]
) -> None:
    failure = error_class("could not connect to secret-db-host")

    with patch.object(BaseDatabaseWrapper, "cursor", side_effect=failure):
        response = client.get("/health/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
