import json
import sys
from pathlib import Path

import httpx
import pytest

from agentmeter import AgentMeter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from tool_agent import Decision, LocalTools, ToolError, run_task  # noqa: E402

KEY = "am_pk_" + "a" * 43


@pytest.mark.parametrize("scenario,success,attempts,models,tools", [
    ("success", True, 1, 4, 3),
    ("retry", True, 2, 5, 4),
    ("failure", False, 1, 1, 1),
])
def test_agent(scenario, success, attempts, models, tools):
    events = []

    def handler(request):
        batch = json.loads(request.content)["events"]
        events.extend(batch)
        return httpx.Response(200, json={"results": [
            {"event_id": e["event_id"], "status": "accepted"} for e in batch
        ]})

    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(handler)) as meter:
        result = run_task(meter, scenario, "stable-task")
        assert meter.flush()
        assert meter.stats().dropped == 0
    assert (result.success, result.attempts, result.model_calls, result.tool_calls) == (
        success, attempts, models, tools)
    assert result.total_cents == (3000 if success else None)
    outcomes = [e for e in events if e["event_type"] == "task.completed"]
    assert [e["status"] for e in outcomes] == ["failure"] * (attempts - 1) + [
        "success" if success else "failure"]
    assert {e["task_id"] for e in events} == {"stable-task"}
    assert len({e["trace_id"] for e in events}) == attempts
    calls = [e for e in events if e["event_type"] == "llm.completed"]
    completed = [e for e in events if e["event_type"] == "tool.completed"]
    assert len(calls) == models
    assert len(completed) == tools
    assert sum(e["status"] == "error" for e in completed) == (scenario != "success")
    assert all(e["usage"]["input_tokens"] == 400 for e in calls)
    loops = {e["span_id"] for e in events if e["name"] == "agent-loop"}
    assert all(e["parent_span_id"] in loops for e in calls + completed)
    assert "A100" not in json.dumps(events)
    assert "temporary fixture outage" not in json.dumps(events)


def test_bounds_and_allowlist():
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
        lambda request: httpx.Response(503)
    ), max_retries=0) as meter:
        assert not run_task(meter, "success", "bounded", max_steps=1).success
        assert not run_task(meter, "retry", "bounded-retry", max_attempts=1).success
        assert meter.flush()
        assert meter.stats().dropped > 0
        with pytest.raises(ValueError):
            run_task(meter, "success", "bad", max_steps=11)
    with pytest.raises(ToolError):
        LocalTools("success").execute(Decision("shell", ("anything",)))
    with pytest.raises(ToolError):
        LocalTools("success").execute(Decision("total", (True, 1, 1)))
