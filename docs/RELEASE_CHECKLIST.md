# Consolidated local release candidate verification

This is a public-source, noncommercial portfolio candidate, not a production release. Keep the existing .env and database volume. From the repo root, activate Python 3.12 and install the SDK. For a fresh clone only, copy .env.example to .env, configure a unique local DB password and admin token (see CREDENTIALS.md). Never overwrite an existing .env or run docker compose down -v on an existing database.

```sh
docker compose up --build --wait
docker compose exec -T api /opt/venv/bin/alembic upgrade head
docker compose exec -T api /opt/venv/bin/alembic check
python -m pip install -e "./packages/python-sdk[dev]"
python -m pytest packages/python-sdk/tests -v
python packages/python-sdk/examples/benchmark.py
python packages/python-sdk/examples/regression_gate.py
```

Default gate compares identical reference configurations; it requires at least 80% evaluation accuracy, no paired quality regression, complete comparable costs and no increase in cost per successful task. This command must return 1 (policy failure, not execution error):

```sh
python packages/python-sdk/examples/regression_gate.py --candidate-attempts 1
```

CI runs the passing gate and separately asserts the negative control returns exactly 1. The default gate tests fixture behavior, not changes between arbitrary Git revisions. Issue #12 benchmark defaults intentionally differ from gate defaults.

## End-to-end demo

Create a dedicated local demo project and issue a project key using Swagger at http://localhost:8000/docs ([credentials guide](CREDENTIALS.md)). Register synthetic prices if absent using [OpenAI fixture pricing](PRICING.md) and [Anthropic fixture pricing](ANTHROPIC.md). Set AGENTMETER_PROJECT_KEY in the shell without printing it. Run tool_agent.py --scenario all, rag_agent.py --scenario all, and anthropic_agent.py under packages/python-sdk/examples. Check zero dropped events and inspect traces and model costs at http://localhost:3000. Existing historical unknown cost remains unknown.

## OTLP fixture import

```sh
python packages/python-sdk/examples/otlp_import.py packages/python-sdk/examples/datasets/otlp-v1.json --output /tmp/agentmeter-otlp.json
```

The output is an array of batches. Submit each batch object to POST /api/v1/events/batch using the project key (Swagger or a local HTTP client). Do not submit the outer array. The included fixture is one batch containing four events; importing it twice must yield duplicate acknowledgments on the second import. Inspect the trace with ID 11111111111111111111111111111111 and its parent/child spans. Its timestamps are fixed; trace list is all-time. Adapter supports bounded OTLP JSON hex IDs, nanosecond strings and status codes, with deterministic event IDs and microsecond timestamps. It deliberately discards arbitrary names, attributes, resource metadata, events and status messages. No live receiver, protobuf, GenAI usage mapping or cycle detection; trace completion is not inferred. Changed exports of the same span conflict rather than silently mutate stored events.

## Measured local load

Use a dedicated project key; this writes synthetic spans to the existing database. Only 127.0.0.1:8000 is targeted, no proxies or retries. Default 20 batches of 10 with two workers, maximum 200 batches of 50 and eight workers.

```sh
python packages/python-sdk/examples/load_test.py
```

Record hardware, OS, Docker resources, commit, batch size, concurrency, confirmed events/sec, request p50/p95 and failures. The p95 is HTTP batch latency, not individual event latency or production model latency. Targets of 100 events/s and p95 <100 ms are unmeasured until you run this command; no performance claims are made. Failed requests may have committed before the response was lost; confirmed counts are conservative. No data deletion is automatic.

## Release checklist

- CI API, SDK (including gate), web and Compose smoke all pass.
- Local migration, benchmark, gate positive/negative, demo agents and OTLP import verified.
- Local load results recorded with hardware and configuration.
- Fresh clone verified separately without overwriting existing data.
- Dependency lockfiles, vulnerability review, rate limiting, public deployment security, name/license and employer IP/immigration review remain outstanding. Public repository visibility is enabled; do not redistribute under an unselected license, deploy publicly or monetize without appropriate review. No production readiness certification.
