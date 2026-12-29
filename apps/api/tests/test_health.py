from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_liveness(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/health").json() == {"status": "ok"}


def test_missing_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/ready").status_code == 503


def test_database_ready(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    with patch("app.main.psycopg.connect") as connect:
        response = client.get("/ready")
        connect.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT 1")
    assert response.status_code == 200


def test_database_unavailable(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    with patch("app.main.psycopg.connect", side_effect=psycopg.OperationalError):
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
