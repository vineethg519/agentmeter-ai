import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest

from agentmeter import AgentMeter, normalize_usage

KEY = "am_pk_" + "a" * 43


def ack(request, collected):
    events = json.loads(request.content)["events"]
    collected.extend(events)
    return httpx.Response(200, json={"results": [
        {"event_id": e["event_id"], "status": "accepted"} for e in events
    ]})


def test_mock_provider_and_context():
    collected = []
    def handler(request):
        assert request.headers["Authorization"] == "Bearer " + KEY
        assert request.url.path == "/api/v1/events/batch"
        return ack(request, collected)
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(handler)) as meter:
        with meter.trace("research", task_id="task-1") as root:
            with meter.span("call") as child:
                child.record_usage(SimpleNamespace(
                    input_tokens=2400, output_tokens=650,
                    input_tokens_details=SimpleNamespace(cached_tokens=1000),
                    private="SECRET_TEST",
                ), model="example-model")
            root.record_task(True)
        assert meter.flush()
        assert meter.stats().delivered == 6
    assert len({e["event_id"] for e in collected}) == 6
    assert len({e["trace_id"] for e in collected}) == 1
    assert collected[1]["parent_span_id"] == root.span_id
    assert collected[2]["usage"] == {
        "input_tokens": 2400, "output_tokens": 650, "cached_input_tokens": 1000}
    assert collected[4]["event_type"] == "task.completed"
    assert "SECRET_TEST" not in json.dumps(collected)


def test_exception_preserved_and_context_reset():
    collected = []
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
        lambda req: ack(req, collected)
    )) as meter:
        with pytest.raises(RuntimeError, match="PRIVATE_ERROR"):
            with meter.trace("first"):
                with meter.span("broken"):
                    raise RuntimeError("PRIVATE_ERROR")
        with meter.span("standalone"):
            pass
        assert meter.flush()
    assert collected[2]["status"] == collected[3]["status"] == "error"
    assert collected[4]["parent_span_id"] is None
    assert collected[4]["trace_id"] != collected[0]["trace_id"]
    assert "PRIVATE_ERROR" not in json.dumps(collected)


def test_retry_identical_payload_and_duplicate_ack():
    attempts = []
    def handler(request):
        attempts.append(request.content)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("synthetic timeout")
        events = json.loads(request.content)["events"]
        return httpx.Response(200, json={"results": [
            {"event_id": e["event_id"], "status": "duplicate"} for e in events]})
    with AgentMeter(api_key=KEY, batch_size=1,
                    transport=httpx.MockTransport(handler)) as meter:
        with meter.trace("retry"):
            pass
        assert meter.flush()
        assert meter.stats().retries == 1
        assert meter.stats().delivered == 2
    assert attempts[0] == attempts[1]


@pytest.mark.parametrize("code", [401, 409, 413, 422])
def test_permanent_failure_does_not_retry(code):
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
        lambda req: httpx.Response(code)
    )) as meter:
        with meter.trace("agent"):
            result = 42
        assert result == 42
        assert meter.flush()
        assert meter.stats().dropped == 2
        assert meter.stats().retries == 0


def test_outage_exhausts_retries_without_failing_agent():
    with AgentMeter(api_key=KEY, max_retries=1, transport=httpx.MockTransport(
        lambda req: httpx.Response(503)
    )) as meter:
        with meter.trace("agent"):
            result = "success"
        assert result == "success"
        assert meter.flush()
        assert meter.stats().delivered == 0
        assert meter.stats().dropped == 2
        assert meter.stats().retries >= 1


def test_capacity_and_shutdown_deadline():
    entered = threading.Event()
    release = threading.Event()
    collected = []
    def handler(req):
        entered.set()
        assert release.wait(5)
        return ack(req, collected)
    meter = AgentMeter(api_key=KEY, capacity=1, batch_size=1,
                       transport=httpx.MockTransport(handler))
    try:
        with meter.trace("bounded"):
            assert entered.wait(2)
        assert meter.stats().pending == 1
        assert meter.stats().dropped == 1
        assert not meter.flush(0)
        assert not meter.shutdown(0)
        with meter.trace("closed"):
            pass
        assert meter.stats().dropped == 3
    finally:
        release.set()
        assert meter.shutdown(5)
    assert meter.stats().delivered == 1


def test_threads_and_async_tasks():
    collected = []
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
        lambda req: ack(req, collected)
    )) as meter:
        def work(i):
            with meter.trace(f"thread-{i}"):
                with meter.span("child"):
                    pass
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(work, range(8)))

        async def task(i):
            with meter.trace(f"async-{i}"):
                await asyncio.sleep(0)
                with meter.span("child"):
                    pass

        async def run():
            await asyncio.gather(*(task(i) for i in range(8)))

        asyncio.run(run())
        assert meter.flush()
    roots = {e["trace_id"]: e["span_id"] for e in collected
             if e["event_type"] == "trace.started"}
    assert len(roots) == 16
    assert len(collected) == 64
    assert all(e["parent_span_id"] == roots[e["trace_id"]] for e in collected
               if e["event_type"] == "span.started")


def test_usage_adapters():
    assert normalize_usage({"prompt_tokens": 10, "completion_tokens": 4,
                            "prompt_tokens_details": {"cached_tokens": 3}},
                           api="chat_completions") == {
        "input_tokens": 10, "output_tokens": 4, "cached_input_tokens": 3}
    assert normalize_usage({"input_tokens": 10})["cached_input_tokens"] is None
    assert normalize_usage({"input_tokens": True})["input_tokens"] is None
    assert normalize_usage({"input_tokens": 1, "input_tokens_details": {
        "cached_tokens": 2}})["input_tokens"] is None
    assert normalize_usage({"input_tokens": 10, "input_tokens_details": {
        "audio_tokens": 2}})["input_tokens"] is None
    assert normalize_usage({"input_tokens": 10}, provider="other")["input_tokens"] is None


def test_invalid_configuration():
    with pytest.raises(ValueError):
        AgentMeter(api_key="wrong")
    with pytest.raises(ValueError):
        AgentMeter(api_key=KEY, endpoint="http://example.com")
    with pytest.raises(ValueError):
        AgentMeter(api_key=KEY, capacity=1, batch_size=2)


def test_malformed_ack_and_redirect():
    for response in (httpx.Response(200, json={"results": []}),
                     httpx.Response(302, headers={"Location": "https://example.com"})):
        with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
            lambda req: response
        )) as meter:
            with meter.trace("agent"):
                pass
            assert meter.flush()
            assert meter.stats().dropped == 2
            assert meter.stats().retries == 0


def test_cancellation_is_preserved():
    collected = []
    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(
        lambda req: ack(req, collected)
    )) as meter:
        async def cancelled():
            with meter.trace("cancelled"):
                raise asyncio.CancelledError
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(cancelled())
        assert meter.flush()
    assert collected[-1]["status"] == "cancelled"
