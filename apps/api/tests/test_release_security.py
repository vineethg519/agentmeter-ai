from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import Event
from test_ingestion import event, seeded  # noqa: F401


def test_body_limits_and_privacy(seeded, monkeypatch):  # noqa: F811
    engine, ids, keys = seeded
    admin = "am_admin_" + "a" * 43
    monkeypatch.setenv("AGENTMETER_ADMIN_TOKEN", admin)
    headers = {"Authorization": "Bearer " + admin}
    client = TestClient(app)
    root = "/api/v1/events"
    assert client.post(root, headers=keys[0], json=event(
        usage={"input_tokens": 1, "prompt": "PRIVATE_FIXTURE"})).status_code == 422
    response = client.post(root, headers=keys[0], json=event(prompt="PRIVATE_FIXTURE"))
    assert response.status_code == 422 and "PRIVATE_FIXTURE" not in response.text
    assert client.post("/api/v1/projects", headers=headers,
                       content=b"x" * 262145).status_code == 413
    assert client.post(root + "/batch", headers=keys[0],
                       content=b"x" * 262145).status_code == 413
    assert client.post(root, headers=headers, json=event()).status_code == 401
    assert client.get("/api/v1/traces", headers=keys[0],
                      params={"project_id": str(ids[1])}).status_code == 401
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Event)) == 0
