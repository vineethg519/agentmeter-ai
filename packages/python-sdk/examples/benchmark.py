"""Paired offline benchmark of two configurations on exactly the same cases."""
import argparse
import json
from decimal import Decimal, localcontext
from pathlib import Path

from evaluate import DEFAULT_DATASET, evaluate, load_dataset, require, summarize, usd

IDENTITY = ("report_schema_version", "dataset_id", "dataset_version", "dataset_sha256",
            "price_version", "rates_usd_per_million")


def delta(before, after):
    if before is None or after is None:
        return {"absolute": None, "relative_percent": None}
    with localcontext() as ctx:
        ctx.prec = 64
        a, b = Decimal(before), Decimal(after)
        return {"absolute": usd(b - a),
                "relative_percent": usd((b - a) * 100 / a) if a else None}


def latency(rows):
    """Nearest-rank percentiles of summed synthetic model time per case."""
    values = sorted(row["synthetic_model_ms"] for row in rows)
    require(bool(values), "empty latency sample")
    return {"sample_count": len(values), "p50_ms": values[(len(values) * 50 + 99) // 100 - 1],
            "p95_ms": values[(len(values) * 95 + 99) // 100 - 1],
            "total_ms": sum(values), "kind": "synthetic_model_time_per_case"}


def complete_cost(summary):
    return summary["unknown_cost_calls"] == 0 and summary["known_cost_usd"] is not None


def compare(baseline, candidate):
    for key in IDENTITY:
        require(baseline[key] == candidate[key], f"unmatched {key}")
    left, right = baseline["cases"], candidate["cases"]
    require([r["case_id"] for r in left] == [r["case_id"] for r in right],
            "unmatched case IDs or order")
    require(all(a["kind"] == b["kind"] for a, b in zip(left, right)), "unmatched case kinds")
    a, b = summarize(left), summarize(right)
    require(a == baseline["summary"] and b == candidate["summary"], "inconsistent summary")
    pairs = []
    for old, new in zip(left, right):
        pairs.append({
            "case_id": old["case_id"], "kind": old["kind"],
            "correctness_regression": old["correct"] and not new["correct"],
            "business_regression": old["business_success"] and not new["business_success"],
            "correctness_improvement": not old["correct"] and new["correct"],
            "business_improvement": not old["business_success"] and new["business_success"],
            "attempt_delta": new["attempts"] - old["attempts"],
            "model_call_delta": new["model_calls"] - old["model_calls"],
            "cost_delta": delta(old["known_cost_usd"], new["known_cost_usd"])
            if old["priced_calls"] == old["model_calls"]
            and new["priced_calls"] == new["model_calls"] else delta(None, None),
        })
    full = complete_cost(a) and complete_cost(b)
    # Divide unrounded aggregate totals, not the serialized per-success ratios.
    with localcontext() as ctx:
        ctx.prec = 64
        cps_a = (Decimal(a["known_cost_usd"]) / a["business_successes"]
                 if full and a["business_successes"] else None)
        cps_b = (Decimal(b["known_cost_usd"]) / b["business_successes"]
                 if full and b["business_successes"] else None)
        cps_delta = delta(cps_a, cps_b)
    quality = {
        "correctness_regressions": [p["case_id"] for p in pairs if p["correctness_regression"]],
        "business_regressions": [p["case_id"] for p in pairs if p["business_regression"]],
        "correctness_improvements": [p["case_id"] for p in pairs if p["correctness_improvement"]],
        "business_improvements": [p["case_id"] for p in pairs if p["business_improvement"]],
    }
    return {
        "benchmark_schema_version": "1.0", "matched_cases": len(pairs),
        "baseline": baseline, "candidate": candidate, "pairs": pairs, "quality": quality,
        "quality_regression": bool(quality["correctness_regressions"]
                                   or quality["business_regressions"]),
        "cost_comparison_complete": full,
        "cost_per_success_comparison_available": cps_a is not None and cps_b is not None,
        "deltas": {
            "total_cost_usd": delta(a["known_cost_usd"], b["known_cost_usd"])
            if full else delta(None, None),
            "cost_per_successful_task_usd": cps_delta,
            "correct_cases": b["correct_cases"] - a["correct_cases"],
            "business_successes": b["business_successes"] - a["business_successes"],
            "attempts": b["attempts"] - a["attempts"],
            "retries": (b["attempts"] - b["cases"]) - (a["attempts"] - a["cases"]),
            "model_calls": b["model_calls"] - a["model_calls"],
        },
        "latency": {"baseline": latency(left), "candidate": latency(right)},
    }


def benchmark(data, *, baseline_attempts=2, candidate_attempts=1, baseline_k=1, candidate_k=1):
    return compare(evaluate(data, max_attempts=baseline_attempts, rag_k=baseline_k),
                   evaluate(data, max_attempts=candidate_attempts, rag_k=candidate_k))


def human(report):
    baseline, candidate = report["baseline"], report["candidate"]
    a, b = baseline["summary"], candidate["summary"]
    lines = [f"Dataset: {baseline['dataset_id']} v{baseline['dataset_version']}",
             f"Fingerprint: {baseline['dataset_sha256']}",
             f"Price snapshot: {baseline['price_version']}",
             f"Matched cases: {report['matched_cases']}",
             f"Baseline config: {baseline['configuration']}",
             f"Candidate config: {candidate['configuration']}",
             "", f"{'Metric':34} {'Baseline':>20} {'Candidate':>20}"]
    for key in ("correct_cases", "business_successes", "attempts", "model_calls",
                "unknown_cost_calls", "cost_coverage", "known_cost_usd",
                "cost_per_successful_task_usd"):
        lines.append(f"{key:34} {str(a[key] if a[key] is not None else 'N/A'):>20} "
                     f"{str(b[key] if b[key] is not None else 'N/A'):>20}")
    lines.append(f"Retries: {a['attempts'] - a['cases']} -> {b['attempts'] - b['cases']}")
    for key in ("p50_ms", "p95_ms", "total_ms"):
        old, new = (report["latency"][side][key] for side in ("baseline", "candidate"))
        lines.append(f"Synthetic model {key}: {old} -> {new}")
    for key in ("total_cost_usd", "cost_per_successful_task_usd"):
        change = report["deltas"][key]
        lines.append(f"{key} delta: {change['absolute']} USD ({change['relative_percent']}%)")
    for key, cases in report["quality"].items():
        lines.append(f"{key}: {', '.join(cases) or 'none'}")
    lines.append("Quality regression detected" if report["quality_regression"]
                 else "No paired quality regression detected")
    if not report["cost_per_success_comparison_available"]:
        lines.append("Cost per success comparison inconclusive")
    lines.append("Synthetic model timing only; not measured end-to-end latency.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--baseline-attempts", type=int, choices=[1, 2, 3], default=2)
    parser.add_argument("--candidate-attempts", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--baseline-k", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--candidate-k", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--format", choices=["human", "json"], default="human")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = benchmark(load_dataset(args.dataset), baseline_attempts=args.baseline_attempts,
                           candidate_attempts=args.candidate_attempts, baseline_k=args.baseline_k,
                           candidate_k=args.candidate_k)
        result = human(report) if args.format == "human" else json.dumps(
            report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            print(result, end="")
    except (ValueError, OSError) as error:
        parser.exit(2, f"Benchmark error: {error}\n")


if __name__ == "__main__":
    main()
