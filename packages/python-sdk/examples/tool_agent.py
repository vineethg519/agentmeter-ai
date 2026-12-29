"""Deterministic order-support agent; no external provider or tool calls."""
import argparse
import os
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from agentmeter import AgentMeter

ORDERS = {"A100": (2, 1250), "A200": (1, 900)}
POLICY = {"standard": 500, "express": 1200}
MODEL = "example-model"


class ToolError(Exception):
    pass


class TransientToolError(ToolError):
    pass


@dataclass(frozen=True)
class Decision:
    tool: str
    args: tuple = ()


@dataclass(frozen=True)
class Outcome:
    success: bool
    total_cents: int | None
    attempts: int
    model_calls: int
    tool_calls: int


class MockProvider:
    """Choose the next action from observations, not a real LLM."""
    def __init__(self, order_id):
        self.order_id = order_id

    def next(self, observations):
        if "lookup" not in observations:
            return Decision("lookup", (self.order_id,))
        if "shipping" not in observations:
            return Decision("shipping", ("standard",))
        if "total" not in observations:
            quantity, unit = observations["lookup"]
            return Decision("total", (quantity, unit, observations["shipping"]))
        return Decision("finish")


class LocalTools:
    def __init__(self, scenario):
        self.scenario = scenario
        self.lookups = 0

    def execute(self, decision):
        args = decision.args
        if decision.tool == "lookup" and len(args) == 1 and isinstance(args[0], str):
            self.lookups += 1
            if self.scenario == "retry" and self.lookups == 1:
                raise TransientToolError("temporary fixture outage")
            if args[0] not in ORDERS:
                raise ToolError("order unavailable")
            return ORDERS[args[0]]
        if decision.tool == "shipping" and len(args) == 1 and isinstance(args[0], str):
            if args[0] in POLICY:
                return POLICY[args[0]]
        if decision.tool == "total" and len(args) == 3 and all(
            type(n) is int and 0 <= n <= 100_000 for n in args
        ):
            quantity, unit, shipping = args
            return quantity * unit + shipping
        raise ToolError("invalid tool or arguments")


def run_task(meter, scenario, task_id, *, max_steps=5, max_attempts=2):
    if scenario not in {"success", "retry", "failure"}:
        raise ValueError("unknown scenario")
    if not 1 <= max_steps <= 10 or not 1 <= max_attempts <= 3:
        raise ValueError("invalid execution limits")
    tools = LocalTools(scenario)
    provider = MockProvider("missing" if scenario == "failure" else "A100")
    model_calls = tool_calls = 0
    for attempt in range(1, max_attempts + 1):
        try:
            with meter.trace("order-support", task_id=task_id) as root:
                observations = {}
                try:
                    with meter.span("agent-loop"):
                        for _ in range(max_steps):
                            with meter.span("model-decision") as span:
                                decision = provider.next(observations)
                                model_calls += 1
                                # Synthetic text usage, inclusive input with cached subset.
                                span.record_usage({
                                    "input_tokens": 400, "output_tokens": 100,
                                    "input_tokens_details": {"cached_tokens": 100},
                                }, model=MODEL, duration_ms=20)
                            if decision.tool == "finish":
                                if "total" not in observations:
                                    raise ToolError("incomplete result")
                                break
                            # Only static allowlisted names can appear in telemetry.
                            name = decision.tool if decision.tool in {
                                "lookup", "shipping", "total"
                            } else "unknown"
                            with meter.span("tool-" + name) as span:
                                started = monotonic()
                                tool_calls += 1
                                try:
                                    result = tools.execute(decision)
                                except ToolError:
                                    span.record_tool(
                                        status="error",
                                        duration_ms=int((monotonic() - started) * 1000),
                                    )
                                    raise
                                span.record_tool(
                                    duration_ms=int((monotonic() - started) * 1000),
                                )
                                observations[decision.tool] = result
                        else:
                            raise ToolError("step budget exhausted")
                except ToolError:
                    root.record_task(False)
                    raise
                root.record_task(True)
                return Outcome(True, observations["total"], attempt, model_calls, tool_calls)
        except TransientToolError:
            if attempt < max_attempts:
                continue
            return Outcome(False, None, attempt, model_calls, tool_calls)
        except ToolError:
            return Outcome(False, None, attempt, model_calls, tool_calls)
    raise AssertionError("unreachable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["success", "retry", "failure", "all"],
                        default="all")
    args = parser.parse_args()
    scenarios = ("success", "retry", "failure") if args.scenario == "all" else (args.scenario,)
    with AgentMeter(api_key=os.environ["AGENTMETER_PROJECT_KEY"],
                    endpoint=os.getenv("AGENTMETER_ENDPOINT", "http://localhost:8000")) as meter:
        for scenario in scenarios:
            task_id = f"order-demo-{scenario}-{uuid4().hex}"
            outcome = run_task(meter, scenario, task_id)
            print(scenario, task_id, outcome)
        flushed = meter.flush(timeout=10)
        stats = meter.stats()
        print("Flushed:", flushed)
        print("Delivery:", stats)
        # Business failures are deliberate fixtures; telemetry failure is not.
        return 0 if flushed and stats.dropped == 0 and stats.pending == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
