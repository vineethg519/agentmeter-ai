import json
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from evaluate import (  # noqa: E402
    DEFAULT_DATASET, cost, evaluate, load_dataset, summarize, validate_dataset,
)


def test_reference_report():
    data = load_dataset(DEFAULT_DATASET)
    report = evaluate(data)
    assert report == evaluate(deepcopy(data))
    assert json.dumps(report, sort_keys=True, allow_nan=False) == json.dumps(
        evaluate(data), sort_keys=True, allow_nan=False)
    s = report["summary"]
    assert s["cases"] == 6
    assert s["correct_cases"] == 5
    assert s["business_successes"] == 3
    assert s["accuracy"] == "0.833333333333"
    assert s["business_success_rate"] == "0.500000000000"
    assert s["attempts"] == 7
    assert s["model_calls"] == s["priced_calls"] == 12
    assert s["known_cost_usd"] == "0.022600000000"
    assert s["cost_per_successful_task_usd"] == "0.007533333333"
    assert s["cost_coverage"] == "1.000000000000"
    rows = {r["case_id"]: r for r in report["cases"]}
    assert rows["order-retry"]["attempt_outcomes"] == [False, True]
    assert rows["order-retry"]["known_cost_usd"] == "0.009000000000"
    assert rows["order-missing"]["correct"] and not rows["order-missing"]["business_success"]
    assert rows["rag-miss"]["correct"] and not rows["rag-miss"]["business_success"]
    assert not rows["rag-distractor"]["correct"]
    assert rows["rag-miss"]["known_cost_usd"] == "0.000000000000"


def test_configurations():
    data = load_dataset(DEFAULT_DATASET)
    report = evaluate(data, rag_k=2, max_attempts=1)
    rows = {r["case_id"]: r for r in report["cases"]}
    assert rows["rag-distractor"]["retrieval"]["recall"] == 1
    assert not rows["rag-distractor"]["correct"]
    assert rows["order-retry"]["attempt_outcomes"] == [False]
    assert report["summary"]["business_successes"] == 2
    assert report["dataset_sha256"] == evaluate(data)["dataset_sha256"]
    with pytest.raises(ValueError):
        evaluate(data, rag_k=True)


@pytest.mark.parametrize("change", [
    lambda d: d.update(schema_version="2"),
    lambda d: d.update(version="01.0.0"),
    lambda d: d.update(extra=True),
    lambda d: d.update(cases=[]),
    lambda d: d["cases"].append(deepcopy(d["cases"][0])),
    lambda d: d["cases"][0]["expected"].update(total_cents=True),
    lambda d: d["cases"][0]["expected"].update(success=False),
    lambda d: d["cases"][0].update(scenario="shell"),
    lambda d: d["cases"][3].update(relevant=["missing"]),
    lambda d: d["cases"][3].update(relevant=["returns", "returns"]),
    lambda d: d["cases"][3].update(query=" "),
])
def test_invalid_dataset(change):
    data = load_dataset(DEFAULT_DATASET)
    change(data)
    with pytest.raises(ValueError):
        validate_dataset(data)


def test_duplicate_json_keys(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"version":"1","version":"2"}')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_dataset(path)


def row(id_, success, calls, priced, known):
    return dict(case_id=id_, business_success=success, correct=True, attempts=1,
                model_calls=calls, priced_calls=priced, known_cost_usd=known,
                synthetic_model_ms=0)


def test_unknown_and_zero_success():
    partial = summarize([row("a", True, 1, 1, "0.001"), row("b", False, 1, 0, None)])
    assert partial["known_cost_usd"] == "0.001000000000"
    assert partial["cost_coverage"] == "0.500000000000"
    assert partial["cost_per_successful_task_usd"] is None
    assert summarize([row("a", True, 1, 0, None)])["known_cost_usd"] is None
    assert summarize([row("a", False, 1, 1, "0.001")])[
        "cost_per_successful_task_usd"] is None
    zero = summarize([row("a", True, 0, 0, "0")])
    assert zero["cost_coverage"] is None
    assert zero["cost_per_successful_task_usd"] == "0.000000000000"
    with pytest.raises(ValueError):
        summarize([row("a", True, 0, 0, "0"), row("a", True, 0, 0, "0")])


def test_fixture_cost():
    usage = {"input_tokens": 400, "output_tokens": 100,
             "input_tokens_details": {"cached_tokens": 100}}
    assert cost(usage) == Decimal("0.0018")
    assert cost(usage, model="unknown") is None
    assert cost({"input_tokens": 400, "output_tokens": 100}) is None
