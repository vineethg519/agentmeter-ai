"""Synthetic Anthropic Messages usage; no provider calls."""
import os

from agentmeter import AgentMeter


def main():
    with AgentMeter(api_key=os.environ["AGENTMETER_PROJECT_KEY"],
                    endpoint=os.getenv("AGENTMETER_ENDPOINT", "http://localhost:8000")) as meter:
        with meter.trace("anthropic-fixture", task_id=None):
            with meter.span("claude-message") as span:
                span.record_usage({
                    "input_tokens": 100, "output_tokens": 50,
                    "cache_read_input_tokens": 200, "cache_creation_input_tokens": 300,
                    "cache_creation": {"ephemeral_5m_input_tokens": 100,
                                       "ephemeral_1h_input_tokens": 200},
                }, provider="anthropic", api="messages", model="claude-fixture")
        flushed = meter.flush()
        stats = meter.stats()
        print("Flushed:", flushed, "Delivery:", stats)
        return 0 if flushed and not stats.dropped and not stats.pending else 1


if __name__ == "__main__":
    raise SystemExit(main())
