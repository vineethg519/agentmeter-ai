import hashlib
import json
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.event_schemas import TelemetryEvent
from app.ingestion import canonical
from app.main import app
from app.models import Usage
from app.pricing import estimate_cost
from test_ingestion import event, seeded  # noqa: F401
from test_pricing import price, snapshot


def test_legacy_digest():
    item = TelemetryEvent.model_validate(event())
    payload = item.model_dump(mode="json")
    for field in ("cache_write_5m_tokens", "cache_write_1h_tokens"):
        payload["usage"].pop(field)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=True).encode()).hexdigest()
    assert canonical(item) == (payload, digest)


def test_cache_arithmetic():
    p = price("3", "15", "0.30")
    p.cache_write_5m_usd_per_million = Decimal("3.75")
    p.cache_write_1h_usd_per_million = Decimal("6")
    kw = dict(provider="anthropic", cache_write_5m_tokens=100, cache_write_1h_tokens=200)
    assert estimate_cost(p, 600, 50, 200, **kw) == Decimal("0.002685")
    assert estimate_cost(p, 499, 50, 200, **kw) is None
    assert estimate_cost(p, 600, 50, 200, provider="anthropic") is None
    assert estimate_cost(p, 600, 50, 200, **dict(kw, provider="openai")) is None
    p.cache_write_1h_usd_per_million = None
    assert estimate_cost(p, 600, 50, 200, **kw) is None
    assert estimate_cost(p, 300, 50, 200, provider="anthropic",
                         cache_write_5m_tokens=0, cache_write_1h_tokens=0) == Decimal("0.00111")


def test_anthropic_versioned_ingestion(seeded, monkeypatch):  # noqa: F811
    engine, ids, keys = seeded
    admin = "am_admin_" + "a" * 43
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", admin)
    headers = {"Authorization": "Bearer " + admin}
    client = TestClient(app)
    rates = snapshot(provider="anthropic", model="claude-fixture",
                     input_usd_per_million="3", output_usd_per_million="15",
                     cached_input_usd_per_million="0.30", cache_write_5m_usd_per_million="3.75",
                     cache_write_1h_usd_per_million="6")
    first = client.post("/api/v1/pricing", headers=headers, json=rates)
    assert first.status_code == 201
    later = client.post("/api/v1/pricing", headers=headers, json=dict(
        rates, effective_at="2027-02-01T00:00:00Z", cache_write_1h_usd_per_million="9"))
    assert later.status_code == 201
    usage = dict(input_tokens=600, output_tokens=50, cached_input_tokens=200,
                 cache_write_5m_tokens=100, cache_write_1h_tokens=200)
    item = event(provider="anthropic", model="claude-fixture", usage=usage)
    assert client.post("/api/v1/events", headers=keys[0], json=item).status_code == 201
    assert client.post("/api/v1/events", headers=keys[0], json=item).status_code == 200
    assert client.post("/api/v1/events", headers=keys[0], json=dict(
        item, event_id="later", occurred_at="2027-02-01T00:00:00Z")).status_code == 201
    assert client.post("/api/v1/events", headers=keys[0], json=dict(
        item, event_id="unknown", usage=dict(usage, cache_write_1h_tokens=None))).status_code == 201
    with engine.connect() as conn:
        rows = {row.event_id: row for row in conn.execute(select(
            Usage.event_id, Usage.estimated_cost_usd, Usage.price_version_id,
            Usage.cache_write_5m_tokens, Usage.cache_write_1h_tokens,
        ).where(Usage.project_id == ids[0]))}
    assert rows["e1"].estimated_cost_usd == Decimal("0.002685")
    assert str(rows["e1"].price_version_id) == first.json()["id"]
    assert rows["later"].estimated_cost_usd == Decimal("0.003285")
    assert rows["unknown"].estimated_cost_usd is None
    assert rows["e1"].cache_write_5m_tokens == 100
    assert rows["e1"].cache_write_1h_tokens == 200
