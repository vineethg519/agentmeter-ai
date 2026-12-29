import logging
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.db_errors import log_database_error
from app.main import app


class FakeDriverError(Exception):
    sqlstate = "42P01"


def test_diagnostics_do_not_leak(caplog):
    secret = "SECRET_TEST_ONLY"
    error = OperationalError("SELECT " + secret, {"key": secret}, FakeDriverError(secret))
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        log_database_error("request_transaction", error)
    assert "42P01" in caplog.text
    assert "OperationalError" in caplog.text
    assert secret not in caplog.text
    assert "SELECT" not in caplog.text


def test_configuration_failure_is_generic(monkeypatch, caplog):
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", "am_admin_" + "a" * 43)
    with patch("app.credentials.make_engine", side_effect=ValueError("SECRET_TEST_ONLY")):
        with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
            response = TestClient(app).get(
                "/api/v1/projects",
                headers={"Authorization": "Bearer am_admin_" + "a" * 43},
            )
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert "engine_configuration" in caplog.text
    assert "SECRET_TEST_ONLY" not in caplog.text
    assert "SECRET_TEST_ONLY" not in response.text


def test_openapi_separates_credentials():
    paths = app.openapi()["paths"]
    assert paths["/api/v1/projects"]["post"]["security"] == [{"AdminBearer": []}]
    assert paths["/api/v1/auth/verify"]["get"]["security"] == [{"ProjectBearer": []}]
