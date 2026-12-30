"""Fail-closed policy gate for deterministic paired benchmarks."""
import argparse
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

from benchmark import benchmark, compare, human
from evaluate import DEFAULT_DATASET, load_dataset


def threshold(value, maximum):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,6}(?:\.\d{1,12})?", value):
        raise ValueError("threshold must be a nonnegative decimal string")
    result = Decimal(value)
    if result > maximum:
        raise ValueError("threshold exceeds allowed range")
    return result


def check(report, *, min_accuracy="0.80", max_cost_increase_percent="0"):
    minimum = threshold(min_accuracy, Decimal(1))
    tolerance = threshold(max_cost_increase_percent, Decimal(10000))
    # Recompute from the two evaluations rather than trusting reported deltas.
    report = compare(report["baseline"], report["candidate"])
    a, b = (report[side]["summary"] for side in ("baseline", "candidate"))
    reasons = []
    with localcontext() as ctx:
        ctx.prec = 64
        if Decimal(b["correct_cases"]) < minimum * b["cases"]:
            reasons.append("candidate_accuracy_below_minimum")
        if report["quality_regression"]:
            reasons.append("paired_quality_regression")
        if not report["cost_per_success_comparison_available"]:
            reasons.append("cost_comparison_inconclusive")
        else:
            # Cross multiply exact totals and distinct success counts: no rounded ratios.
            left = Decimal(b["known_cost_usd"]) * a["business_successes"] * 100
            right = (Decimal(a["known_cost_usd"]) * b["business_successes"]
                     * (100 + tolerance))
            if left > right:
                reasons.append("cost_per_success_regression")
    return {"passed": not reasons, "reasons": reasons,
            "policy": {"min_accuracy": str(minimum),
                       "max_cost_increase_percent": str(tolerance)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--baseline-attempts", type=int, choices=[1, 2, 3], default=2)
    parser.add_argument("--candidate-attempts", type=int, choices=[1, 2, 3], default=2)
    parser.add_argument("--baseline-k", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--candidate-k", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--min-accuracy", default="0.80")
    parser.add_argument("--max-cost-increase-percent", default="0")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = benchmark(load_dataset(args.dataset), baseline_attempts=args.baseline_attempts,
                           candidate_attempts=args.candidate_attempts, baseline_k=args.baseline_k,
                           candidate_k=args.candidate_k)
        decision = check(report, min_accuracy=args.min_accuracy,
                         max_cost_increase_percent=args.max_cost_increase_percent)
        if args.output:
            args.output.write_text(json.dumps({"benchmark": report, "gate": decision},
                                               indent=2, sort_keys=True, allow_nan=False) + "\n")
        print(human(report), end="")
        print("Gate:", "PASS" if decision["passed"] else "FAIL", decision["reasons"])
        return 0 if decision["passed"] else 1
    except (ValueError, OSError) as error:
        parser.exit(2, f"Gate error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
