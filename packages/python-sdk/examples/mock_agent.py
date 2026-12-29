"""Synthetic provider response; no paid API calls."""
import os
from types import SimpleNamespace

from agentmeter import AgentMeter


def main():
    with AgentMeter(api_key=os.environ["AGENTMETER_PROJECT_KEY"],
                    endpoint=os.getenv("AGENTMETER_ENDPOINT", "http://localhost:8000")) as meter:
        with meter.trace("mock-research", task_id="demo-task") as trace:
            with meter.span("mock-llm") as span:
                response = SimpleNamespace(usage=SimpleNamespace(
                    input_tokens=2400, output_tokens=650,
                    input_tokens_details=SimpleNamespace(cached_tokens=1000),
                ))
                span.record_usage(response.usage, model="example-model", duration_ms=120)
            trace.record_task(True)
        print("Flushed:", meter.flush())
        print("Delivery:", meter.stats())


if __name__ == "__main__":
    main()
