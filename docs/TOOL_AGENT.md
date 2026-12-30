# Deterministic tool agent (issue #8)

The example simulates an order-support task: retrieve a local order, look up shipping policy, calculate the final price in integer cents, and finish. A deterministic provider chooses actions from accumulated observations. No live model, shell execution, external tool requests, or paid calls. The only network traffic is SDK telemetry to your configured AgentMeter API.

## Run locally

Start the existing Compose stack, apply migrations if needed, activate your Python 3.12 environment and install the SDK:

```sh
python -m pip install -e "./packages/python-sdk[dev]"
python -m pytest packages/python-sdk/tests
```

Set AGENTMETER_PROJECT_KEY to an active project key in your shell. Register the synthetic openai/example-model price using the admin pricing endpoint if not already present (see [pricing](PRICING.md)). For the example rates of input $2.50, output $10, cached input $0.50 per million, effective before execution, each model decision costs $0.0018. Other catalog versions may yield different costs; missing pricing remains unknown.

```sh
python packages/python-sdk/examples/tool_agent.py --scenario all
```

| Scenario | Business outcome | Attempts | Model calls | Tool calls | Synthetic cost |
| --- | --- | ---: | ---: | ---: | ---: |
| success | $30.00 total | 1 | 4 | 3 | $0.0072 |
| retry | $30.00 total | 2 | 5 | 4 | $0.0090 |
| failure | missing order | 1 | 1 | 1 | $0.0018 |

Totals: 3 distinct task IDs, 4 traces, 10 model decisions, 8 tools, $0.018 known spend if all prices apply. Each invocation generates fresh task IDs, while retries within a task retain the same ID. Each attempt emits its own task outcome; the retry scenario has one failure followed by one success. Transport success is independent of business outcome. CLI exits nonzero on incomplete/unconfirmed telemetry; the deliberate business failure is not a CLI error.

Open the dashboard, connect with your admin token, select the matching project, refresh and inspect the order-support traces. The agent-loop span contains model-decision and tool spans; failed lookup attempts are marked error. Existing dashboard totals include prior executions. The offline [evaluator](EVALUATION.md) computes distinct-task success; the telemetry dashboard does not yet expose that metric.

## Decisions and limits

Three allowlisted local tools; validated argument types and bounded integer arithmetic. Default maximum five decisions per attempt and two attempts per task. Only the simulated transient lookup error is retried, from a fresh observation state; missing orders and exhausted budgets terminate. A retry incurs another model call. No external side effects. Fixture usage is 400 input (100 cached), 100 output tokens per decision, and synthetic 20ms model duration. Actual span durations are measured locally and may differ. No prompts, order IDs, tool arguments/results, or exception text are transmitted. Tool completions contain metadata only. Unexpected programming errors propagate rather than being silently retried.

Tests use HTTPX mock transport to verify outcomes, usage, correlation, bounds, allowlist, and absence of private fixture values. The local dashboard demonstration uses the running API and database.
