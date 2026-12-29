import json
from types import SimpleNamespace

import httpx
import pytest

from agentmeter import AgentMeter, normalize_usage


def fixture(**changes):
    return dict({
        "input_tokens": 100, "output_tokens": 50,
        "cache_read_input_tokens": 200, "cache_creation_input_tokens": 300,
        "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 200},
    }, **changes)


def normalize(usage):
    return normalize_usage(usage, provider="anthropic", api="messages")


def test_disjoint_usage():
    expected = dict(input_tokens=600, output_tokens=50, cached_input_tokens=200,
                    cache_write_5m_tokens=100, cache_write_1h_tokens=200)
    assert normalize(fixture()) == expected
    obj = SimpleNamespace(**fixture(cache_creation=SimpleNamespace(
        ephemeral_5m_input_tokens=100, ephemeral_1h_input_tokens=200)))
    assert normalize(obj) == expected
    assert normalize(fixture(cache_creation_input_tokens=0, cache_creation=None)) == dict(
        input_tokens=300, output_tokens=50, cached_input_tokens=200,
        cache_write_5m_tokens=0, cache_write_1h_tokens=0)


@pytest.mark.parametrize("changes", [
    {"cache_creation": None}, {"cache_read_input_tokens": None},
    {"cache_creation_input_tokens": 301}, {"input_tokens": True},
    {"input_tokens": 2**63-1}, {"output_tokens": -1},
    {"server_tool_use": {"web_search_requests": 1}},
])
def test_unknown(changes):
    assert all(value is None for value in normalize(fixture(**changes)).values())


def test_wire_contract():
    events = []

    def handler(request):
        batch = json.loads(request.content)["events"]
        events.extend(batch)
        return httpx.Response(200, json={"results": [
            {"event_id": e["event_id"], "status": "accepted"} for e in batch]})

    with AgentMeter(api_key="am_pk_" + "a" * 43,
                    transport=httpx.MockTransport(handler)) as meter:
        with meter.trace("claude-demo", task_id="test") as root:
            root.record_usage(fixture(private="DO_NOT_SEND"), provider="anthropic",
                              api="messages", model="claude-fixture")
            root.record_task(True)
        assert meter.flush()
        assert meter.stats().dropped == 0
    call = next(e for e in events if e["event_type"] == "llm.completed")
    assert call["usage"] == normalize(fixture())
    assert call["provider"] == "anthropic"
    assert "DO_NOT_SEND" not in json.dumps(events)
