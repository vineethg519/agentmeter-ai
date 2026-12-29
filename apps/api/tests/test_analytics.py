from fastapi.testclient import TestClient
from sqlalchemy import update
from decimal import Decimal

from app.main import app
from app.models import Usage
from test_ingestion import event, seeded  # noqa: F401


def test_project_analytics(seeded, monkeypatch):  # noqa: F811
    engine, ids, keys = seeded
    admin = "am_admin_" + "a" * 43
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", admin)
    headers = {"Authorization": "Bearer " + admin}
    client = TestClient(app)
    catalog = {
        "provider": "openai", "model": "example-model",
        "effective_at": "2026-12-01T00:00:00Z",
        "input_usd_per_million": "2.50", "output_usd_per_million": "10",
        "cached_input_usd_per_million": "0.50", "source": "synthetic",
    }
    assert client.post("/api/v1/pricing", json=catalog, headers=headers).status_code == 201
    usage = {"input_tokens": 2400, "output_tokens": 650, "cached_input_tokens": 1000}
    for i, payload in enumerate([
        event(event_id="priced", usage=usage),
        event(event_id="unknown", trace_id="t2", model="unpriced", usage=None),
        event(event_id="priced", usage=usage),
    ]):
        assert client.post("/api/v1/events", json=payload,
                           headers=keys[1 if i == 2 else 0]).status_code == 201
    params = {"project_id": str(ids[0]), "start": "2027-01-01T00:00:00Z",
              "end": "2027-01-02T00:00:00Z"}
    url = "/api/v1/analytics/overview"
    assert client.get(url, params=params).status_code == 401
    assert client.get(url, params=params, headers=keys[0]).status_code == 401
    result = client.get(url, params=params, headers=headers)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    data = result.json()
    assert data["llm_calls"] == 2 and data["priced_calls"] == 1
    assert data["unknown_cost_calls"] == 1
    assert Decimal(data["known_cost_usd"]) == Decimal("0.0105")
    assert data["known_input_tokens"] == "2400"
    assert data["input_count_coverage"] == 1
    assert data["trace_count"] == 2
    assert len(data["daily"]) == 1 and len(data["models"]) == 2
    other = client.get(url, params={**params, "project_id": str(ids[1])},
                       headers=headers).json()
    assert other["llm_calls"] == 1
    empty = client.get(url, params={**params, "start": "2027-01-02T00:00:00Z",
                                    "end": "2027-01-03T00:00:00Z"}, headers=headers).json()
    assert empty["llm_calls"] == 0 and empty["known_cost_usd"] is None
    assert client.get(url, params={**params, "start": "2027-01-01T00:00:00"},
                      headers=headers).status_code == 422
    # Known zero remains distinct from missing cost.
    with engine.begin() as conn:
        conn.execute(update(Usage).where(
            Usage.project_id == ids[0], Usage.event_id == "priced"
        ).values(estimated_cost_usd=Decimal("0")))
    zero = client.get(url, params=params, headers=headers).json()
    assert Decimal(zero["known_cost_usd"]) == 0 and zero["priced_calls"] == 1
    trace_params = {"project_id": str(ids[0]), "limit": 1}
    first = client.get("/api/v1/traces", params=trace_params, headers=headers).json()
    second = client.get("/api/v1/traces", params={
        **trace_params, "cursor": first["next_cursor"]}, headers=headers).json()
    assert {first["items"][0]["trace_id"], second["items"][0]["trace_id"]} == {"t1", "t2"}
    assert second["next_cursor"] is None
    assert client.get("/api/v1/traces", params={**trace_params, "cursor": "bad"},
                      headers=headers).status_code == 422
    detail = client.get("/api/v1/traces/t1", params=trace_params, headers=headers).json()
    assert detail["llm_calls"] == 1 and detail["spans"][0]["span_id"] == "s1"
    assert client.get("/api/v1/traces/t2", params={"project_id": str(ids[1])},
                      headers=headers).status_code == 404
