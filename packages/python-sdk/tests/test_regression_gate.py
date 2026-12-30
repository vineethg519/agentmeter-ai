import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES))
from benchmark import benchmark, compare  # noqa: E402
from evaluate import DEFAULT_DATASET, load_dataset, summarize  # noqa: E402
from regression_gate import check  # noqa: E402


def test_policy():
    data = load_dataset(DEFAULT_DATASET)
    assert check(benchmark(data, candidate_attempts=2))["passed"]
    failed = check(benchmark(data))
    assert not failed["passed"]
    assert set(failed["reasons"]) == {
        "candidate_accuracy_below_minimum", "paired_quality_regression",
        "cost_per_success_regression",
    }
    assert check(benchmark(data), min_accuracy="0", max_cost_increase_percent="3")[
        "reasons"] == ["paired_quality_regression"]


def test_inconclusive():
    report = benchmark(load_dataset(DEFAULT_DATASET), candidate_attempts=2)
    a, b = report["baseline"], deepcopy(report["candidate"])
    b["cases"][0].update(priced_calls=0, known_cost_usd=None)
    b["summary"] = summarize(b["cases"])
    assert "cost_comparison_inconclusive" in check(compare(a, b))["reasons"]
    for row in b["cases"]:
        row["business_success"] = False
    b["summary"] = summarize(b["cases"])
    assert not check(compare(a, b))["passed"]


@pytest.mark.parametrize("value", ["NaN", "-1", "1.1", "1e-1", "Infinity"])
def test_invalid_threshold(value):
    with pytest.raises(ValueError):
        check(benchmark(load_dataset(DEFAULT_DATASET)), min_accuracy=value)


def test_cli_exit_codes():
    command = [sys.executable, str(EXAMPLES / "regression_gate.py")]
    assert subprocess.run(command, capture_output=True).returncode == 0
    assert subprocess.run(command + ["--candidate-attempts", "1"],
                          capture_output=True).returncode == 1
    assert subprocess.run(command + ["--min-accuracy", "NaN"],
                          capture_output=True).returncode == 2
