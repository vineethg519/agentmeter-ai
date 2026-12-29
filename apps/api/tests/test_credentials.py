import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.credentials import generate_project_key, hash_key
from app.db import database_url, make_engine
from app.main import app
from app.models import APIKey


def test_key_format_and_digest():
    a, b = generate_project_key(), generate_project_key()
    assert a.startswith("am_pk_") and len(a) == 49
    assert a != b
    assert len(hash_key(a)) == 64
    assert hash_key(a) == hash_key(a)
    assert hash_key(a) != hash_key(b)


def test_admin_disabled(monkeypatch):
    monkeypatch.delenv("AGENTMETER_ADMIN_TOKEN", raising=False)
    # Dependency graph also opens a session only after admin succeeds.
    assert TestClient(app).get("/api/v1/projects").status_code == 503


@pytest.fixture
def auth_database(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL database")
    if database_url(url).database != "agentmeter_test":
        pytest.fail("Requires agentmeter_test database")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = make_engine(url)
    config = Config("alembic.ini")
    try:
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
        command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()


def test_project_credential_lifecycle(auth_database, monkeypatch):
    import secrets

    admin = "am_admin_" + secrets.token_urlsafe(32)
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", admin)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {admin}"}
    root = "/api/v1"
    try:
        assert client.get(root + "/projects").status_code == 401
        assert client.get(root + "/projects", headers={
            "Authorization": "Bearer wrong"
        }).status_code == 401
        assert client.post(root + "/projects", json={"name": "Denied"}).status_code == 401
        a = client.post(root + "/projects", json={"name": "Agent A"}, headers=headers)
        b = client.post(root + "/projects", json={"name": "Agent B"}, headers=headers)
        assert a.status_code == b.status_code == 201
        p, q = a.json()["id"], b.json()["id"]
        assert client.post(root + "/projects", json={"name": " "},
                           headers=headers).status_code == 422
        assert client.post(f"{root}/projects/{uuid4()}/keys",
                           headers=headers).status_code == 404
        issued = client.post(f"{root}/projects/{p}/keys", headers=headers)
        assert issued.status_code == 201
        assert issued.headers["cache-control"] == "no-store"
        token, key_id = issued.json()["api_key"], issued.json()["id"]
        project_headers = {"Authorization": f"Bearer {token}"}
        with auth_database.connect() as conn:
            stored = conn.execute(select(APIKey.key_hash)).scalar_one()
            assert stored == hash_key(token) and stored != token
        assert client.get(root + "/projects", headers=project_headers).status_code == 401
        assert client.post(root + "/projects", json={"name": "Denied"},
                           headers=project_headers).status_code == 401
        assert client.post(f"{root}/projects/{p}/keys",
                           headers=project_headers).status_code == 401
        assert client.get(root + "/auth/verify", headers=headers).status_code == 401
        assert client.get(root + "/auth/verify").status_code == 401
        assert client.get(root + "/auth/verify", headers={
            "Authorization": f"Bearer {generate_project_key()}"
        }).status_code == 401
        verified = client.get(root + "/auth/verify", headers=project_headers)
        assert verified.status_code == 200
        assert verified.json() == {"project_id": p, "key_id": key_id}
        assert client.delete(f"{root}/projects/{q}/keys/{key_id}",
                             headers=headers).status_code == 404
        assert client.delete(f"{root}/projects/{p}/keys/{key_id}",
                             headers=project_headers).status_code == 401
        revoked = client.delete(f"{root}/projects/{p}/keys/{key_id}", headers=headers)
        assert revoked.status_code == 200
        assert client.delete(f"{root}/projects/{p}/keys/{key_id}",
                             headers=headers).json() == revoked.json()
        assert client.get(root + "/auth/verify", headers=project_headers).status_code == 401
    finally:
        monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
        command.downgrade(Config("alembic.ini"), "base")
