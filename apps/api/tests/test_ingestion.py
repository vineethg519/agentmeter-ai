import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select

from app.credentials import generate_project_key, hash_key
from app.db import close_engines, database_url, get_engine, make_engine
from app.event_schemas import TelemetryEvent
from app.ingestion import canonical
from app.main import app
from app.models import APIKey, Event, Project, Span, Trace, Usage


def event(**changes):
    return dict({
        "schema_version": "1.0", "event_id": "e1", "trace_id": "t1",
        "span_id": "s1", "event_type": "llm.completed",
        "occurred_at": "2027-01-01T10:00:00Z", "provider": "openai",
        "model": "example-model", "usage": {"input_tokens": 10, "output_tokens": 5},
        "duration_ms": 100, "status": "success",
    }, **changes)


def test_canonical_timezone_and_order():
    first = TelemetryEvent.model_validate(event())
    second = TelemetryEvent.model_validate(event(occurred_at="2027-01-01T04:00:00-06:00"))
    assert canonical(first) == canonical(second)


@pytest.mark.parametrize("changes", [
    {"prompt": "PRIVATE_TEST"}, {"project_id": "other"}, {"usage": {"input_tokens": -1}},
    {"usage": {"input_tokens": True}}, {"usage": {"input_tokens": "10"}},
    {"usage": {"input_tokens": 2**63}}, {"usage": {"secret": "PRIVATE_TEST"}},
    {"occurred_at": "2027-01-01T10:00:00"}, {"schema_version": "2.0"},
    {"parent_span_id": "s1"}, {"model": None}, {"workflow": "private text"},
])
def test_invalid_schema(changes):
    # Override DB to prove validation doesn't require a real database.
    from app.credentials import get_session, require_project

    app.dependency_overrides[get_session] = lambda: None
    app.dependency_overrides[require_project] = lambda: None
    try:
        response = TestClient(app).post("/api/v1/events", json=event(**changes))
        assert response.status_code == 422
        assert "PRIVATE_TEST" not in response.text
    finally:
        app.dependency_overrides.clear()


def test_body_and_batch_limits():
    from app.credentials import get_session, require_project

    app.dependency_overrides[get_session] = lambda: None
    app.dependency_overrides[require_project] = lambda: None
    try:
        client = TestClient(app)
        assert client.post("/api/v1/events", content=b"x" * 262145).status_code == 413
        assert client.post("/api/v1/events/batch", json={"events": []}).status_code == 422
        assert client.post("/api/v1/events/batch",
                           json={"events": [event()] * 101}).status_code == 422
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def seeded(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    assert database_url(url).database == "agentmeter_test"
    monkeypatch.setenv("DATABASE_URL", url)
    close_engines()
    engine = make_engine(url)
    config = Config("alembic.ini")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    command.upgrade(config, "head")
    from sqlalchemy.orm import Session

    try:
        with Session(engine) as session:
            projects = [Project(name="one"), Project(name="two")]
            session.add_all(projects)
            session.flush()
            ids = [p.id for p in projects]
            tokens = [generate_project_key(), generate_project_key()]
            session.add_all([APIKey(project_id=p, key_hash=hash_key(t))
                             for p, t in zip(ids, tokens)])
            session.commit()
        yield engine, ids, [{"Authorization": "Bearer " + t} for t in tokens]
    finally:
        close_engines()
        command.downgrade(config, "base")
        engine.dispose()


def test_ingestion_lifecycle(seeded, monkeypatch):
    engine, ids, headers = seeded
    client = TestClient(app)
    root = "/api/v1/events"
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", "am_admin_" + "a" * 43)
    assert get_engine() is get_engine()
    assert client.post(root, json=event()).status_code == 401
    assert client.post(root, json=event(), headers={
        "Authorization": "Bearer am_admin_" + "a" * 43
    }).status_code == 401
    assert client.post(root, json=event(), headers=headers[0]).status_code == 201
    assert client.post(root, json=event(), headers=headers[0]).json()["status"] == "duplicate"
    assert client.post(root, json=event(duration_ms=101), headers=headers[0]).status_code == 409
    assert client.post(root, json=event(), headers=headers[1]).status_code == 201
    response = client.post(root + "/batch", headers=headers[0], json={
        "events": [event(event_id="rollback"), event(duration_ms=102)]
    })
    assert response.status_code == 409
    start = event(event_id="start", event_type="trace.started", provider=None, model=None,
                  usage=None, duration_ms=None, status=None, occurred_at="2027-01-01T09:00:00Z")
    finish = deepcopy(start)
    finish.update(event_id="finish", event_type="trace.completed", status="success",
                  occurred_at="2027-01-01T11:00:00Z")
    response = client.post(root + "/batch", headers=headers[0], json={
        "events": [finish, start, event(), event(event_id="child", span_id="child",
                                                 parent_span_id="unseen")]
    })
    assert response.status_code == 200
    assert [r["status"] for r in response.json()["results"]] == [
        "accepted", "accepted", "duplicate", "accepted"]
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Event)) == 5
        assert conn.scalar(select(func.count()).select_from(Usage)) == 3
        assert conn.scalar(select(func.count()).select_from(Event).where(
            Event.event_id == "rollback")) == 0
        assert conn.scalar(select(Trace.status).where(Trace.project_id == ids[0])) == "success"
        assert conn.scalar(select(Trace.started_at).where(
            Trace.project_id == ids[0])).hour == 9
        assert conn.scalar(select(Span.parent_span_id).where(
            Span.project_id == ids[0], Span.span_id == "child")) == "unseen"
        assert conn.scalar(select(func.count()).select_from(Usage).where(
            Usage.estimated_cost_usd.is_not(None))) == 0


def test_concurrent_duplicate(seeded):
    engine, _, headers = seeded

    def send(_):
        return TestClient(app).post("/api/v1/events", json=event(), headers=headers[0])

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(send, range(4)))
    assert sorted(r.status_code for r in responses) == [200, 200, 200, 201]
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Event)) == 1
        assert conn.scalar(select(func.count()).select_from(Usage)) == 1
