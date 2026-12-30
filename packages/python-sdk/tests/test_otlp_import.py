import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES))
from otlp_import import convert  # noqa: E402


def fixture():
    return json.loads((EXAMPLES / "datasets" / "otlp-v1.json").read_text())


def test_correlated_redacted_events():
    data = fixture()
    events = convert(data)
    assert events == convert(deepcopy(data))
    assert len(events) == len({e["event_id"] for e in events}) == 4
    assert len({e["trace_id"] for e in events}) == 1
    child = next(e for e in events if e["span_id"] == "3" * 16
                 and e["event_type"] == "span.completed")
    assert child["parent_span_id"] == "2" * 16
    assert child["duration_ms"] == 20 and child["status"] == "error"
    assert "private" not in json.dumps(events)
    assert "DO_NOT_SEND" not in json.dumps(events)
    assert all(e["name"] == "otel-span" for e in events)


@pytest.mark.parametrize("change", [
    {"traceId": "0" * 32}, {"spanId": "xyz"}, {"parentSpanId": "2" * 16},
    {"endTimeUnixNano": "1"}, {"startTimeUnixNano": 100}, {"status": {"code": 9}},
])
def test_invalid_span(change):
    data = fixture()
    data["resourceSpans"][0]["scopeSpans"][0]["spans"][0].update(change)
    with pytest.raises(ValueError):
        convert(data)
