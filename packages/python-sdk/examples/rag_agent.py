"""Local lexical RAG example with deterministic extractive generation."""
import argparse
import os
import re
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from agentmeter import AgentMeter


@dataclass(frozen=True)
class Document:
    id: str
    text: str


DOCUMENTS = (
    Document("returns", "Returns are accepted within 30 days of delivery."),
    Document("shipping", "Standard shipping takes 5 business days."),
    Document("warranty", "The warranty covers manufacturing defects for 12 months."),
    Document("payments", "Payment receipts are available in the order history."),
)


@dataclass(frozen=True)
class Case:
    name: str
    query: str
    relevant: tuple[str, ...]
    expected: str | None


CASES = (
    Case("hit", "returns delivery", ("returns",), DOCUMENTS[0].text),
    Case("miss", "international customs", (), None),
    Case("distractor", "shipping warranty manufacturing defects", ("shipping",),
         DOCUMENTS[1].text),
)
# The distractor case models a query with misleading terms and a known target.


@dataclass(frozen=True)
class Result:
    success: bool
    retrieved: tuple[str, ...]
    recall: float | None
    reciprocal_rank: float | None
    answer: str | None
    model_calls: int


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(query, documents=DOCUMENTS, *, k=1):
    if type(k) is not int or not 1 <= k <= 3:
        raise ValueError("k must be between 1 and 3")
    if len(query) > 500 or len(documents) > 100:
        raise ValueError("retrieval input too large")
    terms = tokens(query)
    ranked = [(len(terms & tokens(doc.text)), doc) for doc in documents]
    ranked.sort(key=lambda item: (-item[0], item[1].id))
    return tuple(doc for score, doc in ranked if score > 0)[:k]


def assemble(documents, *, budget=240):
    """Keep whole documents only; bound context by characters, not tokens."""
    if type(budget) is not int or not 1 <= budget <= 1000:
        raise ValueError("invalid context budget")
    selected = []
    size = 0
    for doc in documents:
        extra = len(doc.text) + (1 if selected else 0)
        if size + extra > budget:
            break
        selected.append(doc)
        size += extra
    return tuple(selected), "\n".join(doc.text for doc in selected)


def evaluate_retrieval(ids, relevant):
    if not relevant:
        return None, None
    recall = len(set(ids) & set(relevant)) / len(set(relevant))
    rr = next((1 / rank for rank, id_ in enumerate(ids, 1) if id_ in relevant), 0.0)
    return recall, rr


def generate(context):
    """Extract first passage; does not receive expected answer or relevance labels."""
    return context.split("\n", 1)[0]


def run_case(meter, case, task_id, *, k=1, budget=240, documents=DOCUMENTS):
    with meter.trace("local-rag", task_id=task_id) as root:
        with meter.span("rag-pipeline"):
            with meter.span("retrieve") as span:
                start = monotonic()
                hits = retrieve(case.query, documents, k=k)
                span.record_tool(duration_ms=int((monotonic() - start) * 1000),
                                 status="success" if hits else "failure")
            ids = tuple(doc.id for doc in hits)
            recall, rr = evaluate_retrieval(ids, case.relevant)
            with meter.span("assemble-context"):
                selected, context = assemble(hits, budget=budget)
            answer = None
            calls = 0
            if selected:
                with meter.span("generate-answer") as span:
                    answer = generate(context)
                    calls = 1
                    span.record_usage({
                        "input_tokens": 600, "output_tokens": 80,
                        "input_tokens_details": {"cached_tokens": 0},
                    }, model="example-model", duration_ms=25)
            with meter.span("evaluate-answer"):
                # Abstention on an unanswerable query is safe but not a solved task.
                success = case.expected is not None and answer == case.expected
            root.record_task(success)
            return Result(success, ids, recall, rr, answer, calls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["hit", "miss", "distractor", "all"],
                        default="all")
    parser.add_argument("--k", type=int, choices=[1, 2, 3], default=1)
    args = parser.parse_args()
    with AgentMeter(api_key=os.environ["AGENTMETER_PROJECT_KEY"],
                    endpoint=os.getenv("AGENTMETER_ENDPOINT", "http://localhost:8000")) as meter:
        for case in CASES:
            if args.scenario in ("all", case.name):
                task_id = f"rag-{case.name}-{uuid4().hex}"
                print(case.name, task_id, run_case(meter, case, task_id, k=args.k))
        flushed = meter.flush(timeout=10)
        stats = meter.stats()
        print("Flushed:", flushed)
        print("Delivery:", stats)
        return 0 if flushed and stats.dropped == 0 and stats.pending == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
