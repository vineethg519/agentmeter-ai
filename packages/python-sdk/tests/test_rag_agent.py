import json
import sys
from pathlib import Path

import httpx
import pytest

from agentmeter import AgentMeter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from rag_agent import (  # noqa: E402
    CASES, Document, assemble, evaluate_retrieval, retrieve, run_case,
)

KEY = "am_pk_" + "a" * 43


def test_retrieval_order_and_metrics():
    docs = (Document("b", "same word"), Document("a", "same word"))
    assert [d.id for d in retrieve("SAME", docs, k=2)] == ["a", "b"]
    assert retrieve("unmatched", docs) == ()
    assert evaluate_retrieval(("b", "a"), ("a",)) == (1.0, 0.5)
    assert evaluate_retrieval(("b",), ("a",)) == (0.0, 0.0)
    assert evaluate_retrieval((), ()) == (None, None)
    with pytest.raises(ValueError):
        retrieve("same", docs, k=0)
    with pytest.raises(ValueError):
        retrieve("x" * 501)


def test_context_budget():
    docs = (Document("a", "123"), Document("b", "456"))
    assert assemble(docs, budget=7) == (docs, "123\n456")
    assert assemble(docs, budget=6) == (docs[:1], "123")
    assert assemble(docs, budget=2) == ((), "")
    with pytest.raises(ValueError):
        assemble(docs, budget=0)


@pytest.mark.parametrize("index,success,ids,recall,rr,calls", [
    (0, True, ("returns",), 1.0, 1.0, 1),
    (1, False, (), None, None, 0),
    (2, False, ("warranty",), 0.0, 0.0, 1),
])
def test_rag_telemetry(index, success, ids, recall, rr, calls):
    events = []

    def handler(request):
        batch = json.loads(request.content)["events"]
        events.extend(batch)
        return httpx.Response(200, json={"results": [
            {"event_id": e["event_id"], "status": "accepted"} for e in batch
        ]})

    with AgentMeter(api_key=KEY, transport=httpx.MockTransport(handler)) as meter:
        result = run_case(meter, CASES[index], "rag-test")
        assert meter.flush()
        assert meter.stats().dropped == 0
    assert (result.success, result.retrieved, result.recall,
            result.reciprocal_rank, result.model_calls) == (success, ids, recall, rr, calls)
    assert len({e["trace_id"] for e in events}) == 1
    assert {e["task_id"] for e in events} == {"rag-test"}
    outcomes = [e for e in events if e["event_type"] == "task.completed"]
    assert len(outcomes) == 1
    assert outcomes[0]["status"] == ("success" if success else "failure")
    usage = [e for e in events if e["event_type"] == "llm.completed"]
    assert len(usage) == calls
    assert all(e["usage"] == {"input_tokens": 600, "output_tokens": 80,
                              "cached_input_tokens": 0} for e in usage)
    tools = [e for e in events if e["event_type"] == "tool.completed"]
    assert len(tools) == 1
    assert tools[0]["status"] == ("success" if ids else "failure")
    pipeline = {e["span_id"] for e in events if e["name"] == "rag-pipeline"}
    assert all(e["parent_span_id"] in pipeline for e in usage + tools)
    wire = json.dumps(events)
    assert CASES[index].query not in wire
    assert all(doc.text not in wire for doc in retrieve(CASES[index].query))


def test_distractor_at_two_and_budget_exhaustion():
    with AgentMeter(api_key=KEY, max_retries=0, transport=httpx.MockTransport(
        lambda request: httpx.Response(503)
    )) as meter:
        result = run_case(meter, CASES[2], "rag-two", k=2)
        assert result.recall == 1.0 and result.reciprocal_rank == 0.5
        assert not result.success
        empty = run_case(meter, CASES[0], "rag-small", budget=1)
        assert empty.recall == 1.0 and empty.model_calls == 0
        assert not empty.success and empty.answer is None
        assert meter.flush()
        assert meter.stats().dropped > 0
