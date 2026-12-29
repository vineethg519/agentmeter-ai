"""Offline, reproducible evaluation of the existing support agents."""
import argparse
import hashlib
import json
import re
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path

from agentmeter import normalize_usage
from rag_agent import Case, DOCUMENTS, run_case
from tool_agent import run_task

DEFAULT_DATASET = Path(__file__).parent / "datasets" / "support-v1.json"
RATES = {"input": "2.50", "output": "10", "cached": "0.50"}
PRICE_VERSION = "synthetic-openai-example-v1"
QUANTUM = Decimal("0.000000000001")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, expected):
    require(type(obj) is dict and set(obj) == set(expected), "unexpected or missing fields")


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def load_dataset(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(262145)
    require(len(raw) <= 262144, "dataset too large")
    data = json.loads(raw, object_pairs_hook=unique_object)
    validate_dataset(data)
    return data


def validate_dataset(data):
    fields(data, ("schema_version", "dataset_id", "version", "cases"))
    require(data["schema_version"] == "1.0", "unsupported schema version")
    require(identifier(data["dataset_id"]), "invalid dataset ID")
    require(isinstance(data["version"], str) and re.fullmatch(
        r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", data["version"]
    ), "invalid dataset version")
    cases = data["cases"]
    require(type(cases) is list and 1 <= len(cases) <= 1000, "invalid case count")
    seen = set()
    corpus = {doc.id for doc in DOCUMENTS}
    for case in cases:
        require(type(case) is dict, "case must be an object")
        kind = case.get("kind")
        require(kind in ("tool", "rag"), "unsupported case kind")
        common = ("id", "kind", "expected")
        fields(case, common + (("scenario",) if kind == "tool" else ("query", "relevant")))
        require(identifier(case["id"]) and case["id"] not in seen, "invalid/duplicate case ID")
        seen.add(case["id"])
        expected = case["expected"]
        key = "total_cents" if kind == "tool" else "answer"
        fields(expected, ("success", key))
        require(type(expected["success"]) is bool, "success must be boolean")
        value = expected[key]
        if kind == "tool":
            require(case["scenario"] in ("success", "retry", "failure"), "unknown tool scenario")
            require(value is None or (type(value) is int and 0 <= value <= 10**11),
                    "invalid expected cents")
        else:
            require(isinstance(case["query"], str) and 1 <= len(case["query"]) <= 500
                    and bool(case["query"].strip()), "invalid query")
            relevant = case["relevant"]
            require(type(relevant) is list and all(isinstance(x, str) and x in corpus
                    for x in relevant), "unknown document ID")
            require(len(set(relevant)) == len(relevant), "duplicate document ID")
            require(value is None or (isinstance(value, str) and 1 <= len(value) <= 1000),
                    "invalid expected answer")
            require(bool(relevant) == expected["success"], "inconsistent relevance labels")
        require(expected["success"] == (value is not None), "inconsistent expected outcome")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def usd(value):
    if value is None:
        return None
    with localcontext() as ctx:
        ctx.prec = 64
        return format(value.quantize(QUANTUM, rounding=ROUND_HALF_EVEN), "f")


def ratio(numerator, denominator):
    if not denominator:
        return None
    with localcontext() as ctx:
        ctx.prec = 64
        return usd(Decimal(numerator) / Decimal(denominator))


def cost(usage, *, provider="openai", model="example-model", api="responses"):
    if provider != "openai" or model != "example-model":
        return None
    counts = normalize_usage(usage, provider=provider, api=api)
    i, o, c = (counts.get(key) for key in ("input_tokens", "output_tokens", "cached_input_tokens"))
    if any(x is None for x in (i, o, c)) or c > i:
        return None
    with localcontext() as ctx:
        ctx.prec = 64
        return ((Decimal(i - c) * Decimal(RATES["input"])
                 + Decimal(o) * Decimal(RATES["output"])
                 + Decimal(c) * Decimal(RATES["cached"])) / Decimal(1000000)).quantize(
                     QUANTUM, rounding=ROUND_HALF_EVEN)


class Capture:
    """In-memory instrumentation sink, not a network SDK delivery test.

    Captures every actual record_usage call including failed attempts.
    """
    def __init__(self):
        self.costs = []
        self.outcomes = []
        self.attempts = 0
        self.synthetic_model_ms = 0

    @contextmanager
    def trace(self, workflow, *, task_id):
        self.attempts += 1
        yield self

    @contextmanager
    def span(self, name):
        yield self

    def record_tool(self, **fields):
        pass

    def record_task(self, success):
        self.outcomes.append(success)

    def record_usage(self, usage, *, model, provider="openai", api="responses",
                     duration_ms=None, status="success"):
        self.costs.append(cost(usage, provider=provider, model=model, api=api))
        self.synthetic_model_ms += duration_ms or 0


def evaluate_case(case, *, rag_k=1, max_attempts=2):
    capture = Capture()
    expected = case["expected"]
    if case["kind"] == "tool":
        result = run_task(capture, case["scenario"], case["id"], max_attempts=max_attempts)
        actual = result.total_cents
        key = "total_cents"
        retrieval = None
    else:
        result = run_case(capture, Case(case["id"], case["query"], tuple(case["relevant"]),
                                       expected["answer"]), case["id"], k=rag_k)
        actual = result.answer
        key = "answer"
        retrieval = {"recall": result.recall, "reciprocal_rank": result.reciprocal_rank,
                     "retrieved": list(result.retrieved)}
    # Independently compare returned values; a safe refusal can be correct but not successful.
    business_success = expected["success"] and actual == expected[key] and result.success
    correct = result.success == expected["success"] and actual == expected[key]
    require(len(capture.outcomes) == capture.attempts, "missing attempt outcome")
    require(len(capture.costs) == result.model_calls, "missing model usage")
    require(capture.outcomes[-1] == result.success, "inconsistent final outcome")
    return {
        "case_id": case["id"], "kind": case["kind"], "correct": correct,
        "business_success": business_success, "reported_success": result.success,
        "actual": actual, "attempts": capture.attempts, "attempt_outcomes": capture.outcomes,
        "model_calls": len(capture.costs), "priced_calls": sum(c is not None for c in capture.costs),
        "known_cost_usd": usd(sum((c for c in capture.costs if c is not None), Decimal(0)))
        if not capture.costs or any(c is not None for c in capture.costs) else None,
        "synthetic_model_ms": capture.synthetic_model_ms, "retrieval": retrieval,
    }


def summarize(rows):
    require(bool(rows), "no evaluation cases")
    require(len({row["case_id"] for row in rows}) == len(rows), "duplicate case result")
    successes = sum(row["business_success"] for row in rows)
    correct = sum(row["correct"] for row in rows)
    calls = sum(row["model_calls"] for row in rows)
    priced = sum(row["priced_calls"] for row in rows)
    unknown = calls - priced
    with localcontext() as ctx:
        ctx.prec = 64
        known = sum((Decimal(row["known_cost_usd"]) for row in rows
                     if row["known_cost_usd"] is not None), Decimal(0))
        total = known if not calls or priced else None
        per_success = known / successes if successes and not unknown else None
    return {
        "cases": len(rows), "correct_cases": correct, "business_successes": successes,
        "accuracy": ratio(correct, len(rows)), "business_success_rate": ratio(successes, len(rows)),
        "attempts": sum(row["attempts"] for row in rows), "model_calls": calls,
        "priced_calls": priced, "unknown_cost_calls": unknown,
        "cost_coverage": ratio(priced, calls), "known_cost_usd": usd(total),
        "cost_per_successful_task_usd": usd(per_success),
        "synthetic_model_ms": sum(row["synthetic_model_ms"] for row in rows),
    }


def evaluate(data, *, rag_k=1, max_attempts=2):
    validate_dataset(data)
    require(type(rag_k) is int and 1 <= rag_k <= 3, "invalid rag_k")
    require(type(max_attempts) is int and 1 <= max_attempts <= 3, "invalid max_attempts")
    rows = [evaluate_case(case, rag_k=rag_k, max_attempts=max_attempts) for case in data["cases"]]
    return {"report_schema_version": "1.0", "dataset_id": data["dataset_id"],
            "dataset_version": data["version"], "dataset_sha256": digest(data),
            "price_version": PRICE_VERSION, "rates_usd_per_million": dict(RATES),
            "configuration": {"rag_k": rag_k, "max_attempts": max_attempts},
            "summary": summarize(rows), "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--rag-k", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--max-attempts", type=int, choices=[1, 2, 3], default=2)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = evaluate(load_dataset(args.dataset), rag_k=args.rag_k,
                          max_attempts=args.max_attempts)
        encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(encoded, encoding="utf-8")
        else:
            print(encoded, end="")
    except (ValueError, OSError) as error:
        parser.exit(2, f"Evaluation error: {error}\n")


if __name__ == "__main__":
    main()
