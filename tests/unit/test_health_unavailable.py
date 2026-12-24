from unittest.mock import patch

from django.db import OperationalError
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import Client


def test_health_is_unavailable_and_hides_the_error(client: Client) -> None:
    failure = OperationalError("could not connect to secret-db-host")

    with patch.object(BaseDatabaseWrapper, "cursor", side_effect=failure):
        response = client.get("/health/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
