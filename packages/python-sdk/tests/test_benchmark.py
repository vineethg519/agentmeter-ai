import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from benchmark import benchmark, compare, delta, human, latency  # noqa: E402
from evaluate import DEFAULT_DATASET, evaluate, load_dataset, summarize  # noqa: E402


def test_reference_comparison():
    data = load_dataset(DEFAULT_DATASET)
    report = benchmark(data)
    assert report == benchmark(data)
    assert report["matched_cases"] == 6
    assert report["quality_regression"]
    assert report["quality"]["correctness_regressions"] == ["order-retry"]
    assert report["quality"]["business_regressions"] == ["order-retry"]
    assert report["baseline"]["summary"]["known_cost_usd"] == "0.022600000000"
    assert report["candidate"]["summary"]["known_cost_usd"] == "0.015400000000"
    assert report["candidate"]["summary"]["business_successes"] == 2
    assert report["candidate"]["summary"]["correct_cases"] == 4
    assert report["deltas"]["total_cost_usd"] == {
        "absolute": "-0.007200000000", "relative_percent": "-31.858407079646"}
    assert report["deltas"]["cost_per_successful_task_usd"] == {
        "absolute": "0.000166666667", "relative_percent": "2.212389380531"}
    assert report["deltas"]["retries"] == -1
    assert report["deltas"]["model_calls"] == -4
    assert report["latency"]["baseline"]["total_ms"] == 250
    assert report["latency"]["candidate"]["total_ms"] == 170
    assert report["latency"]["baseline"]["p95_ms"] == 100
    assert report["latency"]["candidate"]["p95_ms"] == 80
    assert report["cost_comparison_complete"]
    assert "Quality regression detected" in human(report)
    assert json.dumps(report, sort_keys=True, allow_nan=False) == json.dumps(
        benchmark(data), sort_keys=True, allow_nan=False)


def test_identical_and_improved():
    data = load_dataset(DEFAULT_DATASET)
    same = benchmark(data, candidate_attempts=2)
    assert not same["quality_regression"]
    assert same["deltas"]["total_cost_usd"]["absolute"] == "0.000000000000"
    improved = benchmark(data, baseline_attempts=1, candidate_attempts=2)
    assert improved["quality"]["business_improvements"] == ["order-retry"]
    assert not improved["quality_regression"]


@pytest.mark.parametrize("key", ["dataset_sha256", "dataset_version", "price_version",
                                 "rates_usd_per_million", "report_schema_version"])
def test_identity_mismatch(key):
    a = evaluate(load_dataset(DEFAULT_DATASET))
    b = deepcopy(a)
    b[key] = "different"
    with pytest.raises(ValueError, match="unmatched"):
        compare(a, b)


def test_case_alignment_and_summary():
    a = evaluate(load_dataset(DEFAULT_DATASET))
    b = deepcopy(a)
    b["cases"].reverse()
    with pytest.raises(ValueError, match="unmatched case"):
        compare(a, b)
    b = deepcopy(a)
    b["summary"]["business_successes"] = 99
    with pytest.raises(ValueError, match="inconsistent summary"):
        compare(a, b)


def test_partial_unknown_and_zero_success():
    a = evaluate(load_dataset(DEFAULT_DATASET))
    b = deepcopy(a)
    b["cases"][0].update(priced_calls=0, known_cost_usd=None)
    b["summary"] = summarize(b["cases"])
    report = compare(a, b)
    assert not report["cost_comparison_complete"]
    assert not report["cost_per_success_comparison_available"]
    assert report["deltas"]["total_cost_usd"]["absolute"] is None
    assert report["pairs"][0]["cost_delta"]["absolute"] is None
    assert "inconclusive" in human(report)
    b = deepcopy(a)
    for row in b["cases"]:
        row["business_success"] = False
    b["summary"] = summarize(b["cases"])
    report = compare(a, b)
    assert report["cost_comparison_complete"]
    assert not report["cost_per_success_comparison_available"]
    assert report["deltas"]["cost_per_successful_task_usd"]["absolute"] is None


def test_latency_and_zero_baseline():
    assert delta("0", "0.01") == {"absolute": "0.010000000000", "relative_percent": None}
    assert delta(None, "0") == {"absolute": None, "relative_percent": None}
    rows = [{"synthetic_model_ms": n} for n in (0, 1, 2, 3, 100)]
    assert latency(rows)["p50_ms"] == 2
    assert latency(rows)["p95_ms"] == 100
    with pytest.raises(ValueError):
        latency([])
