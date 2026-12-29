from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.main import app
from app.models import Usage
from app.pricing import estimate_cost
from app.pricing_routes import PriceCreate
from test_ingestion import event, seeded  # noqa: F401


def price(i="2.50", o="10", c="0.50"):
    return SimpleNamespace(input_usd_per_million=Decimal(i),
                           output_usd_per_million=Decimal(o),
                           cached_input_usd_per_million=Decimal(c) if c else None)


@pytest.mark.parametrize("counts,expected", [
    ((2400, 650, 0), "0.012500000000"),
    ((2400, 650, 1000), "0.010500000000"),
    ((0, 0, 0), "0.000000000000"),
    ((0, 5, None), "0.000050000000"),
    ((None, 5, 0), None),
    ((10, None, 0), None),
    ((10, 5, None), None),
    ((10, 5, 11), None),
])
def test_exact_cost(counts, expected):
    assert estimate_cost(price(), *counts) == (
        Decimal(expected) if expected is not None else None
    )


def test_special_rates():
    assert estimate_cost(None, 1, 1, 0) is None
    assert estimate_cost(price(c=None), 1, 1, 1) is None
    assert estimate_cost(price(c=None), 1, 1, 0) == Decimal("0.000012500000")
    assert estimate_cost(price(c="2.50"), 1, 1, None) == Decimal("0.000012500000")
    assert estimate_cost(price("0.0000005", "0", "0"), 1, 0, 0) == Decimal("0")
    assert estimate_cost(price("0.0000015", "0", "0"), 1, 0, 0) == Decimal("0.000000000002")
    assert estimate_cost(price("999999999999", "10", "0"), 2**63-1, 0, 0) is None


def snapshot(**changes):
    return dict({
        "provider": "openai", "model": "example-model",
        "effective_at": "2027-01-01T00:00:00Z",
        "input_usd_per_million": "2.50", "output_usd_per_million": "10",
        "cached_input_usd_per_million": "0.50", "source": "synthetic-test-fixture",
    }, **changes)


@pytest.mark.parametrize("changes", [
    {"input_usd_per_million": 2.5}, {"input_usd_per_million": "-1"},
    {"input_usd_per_million": "1e1000000"}, {"input_usd_per_million": "NaN"}, {"input_usd_per_million": "Infinity"},
    {"input_usd_per_million": "0.0000000000001"},
    {"input_usd_per_million": "1000000000000"},
    {"effective_at": "2027-01-01T00:00:00"},
    {"source": ""}, {"project_id": "other"},
])
def test_invalid_snapshot(changes):
    with pytest.raises(ValidationError):
        PriceCreate.model_validate(snapshot(**changes))


def test_pricing_lifecycle(seeded, monkeypatch):  # noqa: F811
    engine, ids, project_headers = seeded
    admin = "am_admin_" + "a" * 43
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", admin)
    headers = {"Authorization": "Bearer " + admin}
    client = TestClient(app)
    catalog = "/api/v1/pricing"
    ingest = "/api/v1/events"
    assert client.get(catalog).status_code == 401
    assert client.post(catalog, json=snapshot(), headers=project_headers[0]).status_code == 401
    assert client.get(catalog, headers=project_headers[0]).status_code == 401
    first = client.post(catalog, json=snapshot(), headers=headers)
    assert first.status_code == 201
    first_id = first.json()["id"]
    assert Decimal(first.json()["input_usd_per_million"]) == Decimal("2.50")
    assert client.post(catalog, json=snapshot(), headers=headers).status_code == 409
    later = client.post(catalog, headers=headers, json=snapshot(
        effective_at="2027-02-01T00:00:00Z", input_usd_per_million="5",
    ))
    assert later.status_code == 201
    assert client.get(catalog, headers=headers, params={"limit": 1}).json()[0]["id"] == later.json()["id"]
    usage = {"input_tokens": 2400, "output_tokens": 650, "cached_input_tokens": 1000}
    events = [
        event(event_id="old", usage=usage),
        event(event_id="new", usage=usage, occurred_at="2027-02-01T00:00:00Z"),
        event(event_id="early", usage=usage, occurred_at="2026-12-31T23:59:59Z"),
        event(event_id="missing", usage=None),
        event(event_id="unknown", usage=usage, model="other"),
    ]
    for item in events:
        assert client.post(ingest, json=item, headers=project_headers[0]).status_code == 201
    # Backdated price insertion does not silently reprice an existing usage.
    assert client.post(catalog, headers=headers, json=snapshot(
        effective_at="2027-01-01T05:00:00Z", input_usd_per_million="20",
    )).status_code == 201
    assert client.post(ingest, json=events[0], headers=project_headers[0]).status_code == 200
    with engine.connect() as conn:
        rows = {row.event_id: row for row in conn.execute(select(
            Usage.event_id, Usage.price_version_id, Usage.estimated_cost_usd,
        ).where(Usage.project_id == ids[0]))}
    assert len(rows) == 5
    assert str(rows["old"].price_version_id) == first_id
    assert rows["old"].estimated_cost_usd == Decimal("0.010500000000")
    assert str(rows["new"].price_version_id) == later.json()["id"]
    assert rows["new"].estimated_cost_usd == Decimal("0.014000000000")
    assert rows["early"].price_version_id is None
    assert rows["unknown"].price_version_id is None
    assert rows["missing"].price_version_id is not None
    assert all(rows[k].estimated_cost_usd is None for k in ("early", "unknown", "missing"))
