import os
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, insert, select
from sqlalchemy.exc import IntegrityError

from app.db import database_url, make_engine
from app.models import Base, Event, PriceVersion, Project, Span, Trace, Usage

TABLES = {"projects", "api_keys", "traces", "spans", "events", "price_versions", "usage"}


def test_metadata_tables():
    assert set(Base.metadata.tables) == TABLES
    assert database_url("postgresql://localhost/test").drivername == "postgresql+psycopg"


def test_missing_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        database_url()


@pytest.fixture
def migrated(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database")
    # Reject accidental use of the normal application database.
    if database_url(url).database != "agentmeter_test":
        pytest.fail("Migration tests require database named agentmeter_test")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = make_engine(url)
    config = Config("alembic.ini")
    try:
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}, "Test database must be empty"
        command.upgrade(config, "head")
        yield engine, config
    finally:
        # Do not clean up a pre-existing database; explicit lifecycle is tested below.
        engine.dispose()


def test_migration_roundtrip(migrated):
    engine, config = migrated
    try:
        assert TABLES <= set(inspect(engine).get_table_names())
        command.check(config)
        now = datetime.now(timezone.utc)
        p, other, price = uuid4(), uuid4(), uuid4()
        with engine.begin() as conn:
            conn.execute(insert(Project), [{"id": p, "name": "one"}, {"id": other, "name": "two"}])
            conn.execute(insert(Trace), {"project_id": p, "trace_id": "t"})
            conn.execute(insert(Span), {"project_id": p, "trace_id": "t", "span_id": "s"})
            event = dict(project_id=p, event_id="e", trace_id="t", span_id="s",
                         event_type="llm.completed", schema_version="1.0", occurred_at=now,
                         payload_hash="a" * 64, payload={})
            conn.execute(insert(Event), event)
            for invalid in (event, dict(event, project_id=other)):
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.execute(insert(Event), invalid)
            conn.execute(insert(PriceVersion), dict(
                id=price, provider="test", model="test", effective_at=now,
                input_usd_per_million=Decimal("1"), output_usd_per_million=Decimal("2"),
                source="fixture"))
            usage = dict(project_id=p, event_id="e", provider="test", model="test",
                         price_version_id=price, estimated_cost_usd=Decimal("0.000000123456"))
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(insert(Usage), dict(usage, input_tokens=-1))
            conn.execute(insert(Usage), usage)
            assert conn.scalar(select(Usage.estimated_cost_usd)) == Decimal("0.000000123456")
    finally:
        command.downgrade(config, "base")
    assert not (TABLES & set(inspect(engine).get_table_names()))
    command.upgrade(config, "head")
    assert TABLES <= set(inspect(engine).get_table_names())
    command.downgrade(config, "base")
