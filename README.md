# AgentMeter AI

**Understand what your AI agents do, what they cost, and whether changes actually make them better.**

AgentMeter is a self-hosted developer platform for AI agent observability, cost tracking and reproducible evaluation. It connects execution traces, model token usage and business outcomes so engineers can diagnose failures, compare agent configurations and catch expensive regressions before deployment.

[![Foundation CI](https://github.com/vineethg519/agentmeter-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vineethg519/agentmeter-ai/actions/workflows/ci.yml) · [Developer portfolio](https://vineethg519.github.io/#agentmeter-project)

## Technology stack

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Next.js 15](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white) ![React 19](https://img.shields.io/badge/React-19-087EA4?logo=react&logoColor=white) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white) ![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white) ![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

| Layer | Technologies | Purpose |
| --- | --- | --- |
| Frontend | Next.js 15, React 19, TypeScript 5, CSS | Responsive dashboard, trace explorer and same-origin API proxy |
| Backend | Python 3.12, FastAPI, Pydantic, Uvicorn | Typed REST APIs, metadata validation, authentication and analytics |
| Storage | PostgreSQL 17, SQLAlchemy 2, psycopg 3, Alembic | Transactional ingestion, project isolation, versioned pricing and schema migrations |
| Python SDK | HTTPX, contextvars, threading, setuptools | Trace instrumentation, bounded background delivery and retries |
| AI and evaluation | OpenAI Responses/Chat Completions usage schemas, Anthropic Messages usage schema, Python Decimal, JSON fixtures | Provider-aware cost attribution, deterministic tool/RAG evaluation and paired regression analysis |
| Interoperability | OpenTelemetry OTLP JSON (offline subset) | Convert exported spans into correlated metadata events |
| Infrastructure | Docker Compose, Node.js 22, uv, pnpm | Reproducible local service setup and development tooling |
| Quality and CI | pytest, Ruff, Vitest, TypeScript compiler, GitHub Actions | Unit and PostgreSQL integration tests, SDK packaging, build checks, regression gates and Compose smoke tests |

The provider adapters normalize usage metadata; they do not require the OpenAI or Anthropic SDKs. The demonstration agents use deterministic fixtures, not live LLM calls.

## Why AgentMeter?

An AI agent can call several models and tools, retry failed operations, retrieve irrelevant documents and still return an incorrect answer. A simple token counter or successful HTTP response cannot tell you whether the agent solved the user's problem.

AgentMeter helps answer four questions:

- **What happened?** Inspect nested traces of model calls, tool executions and retrieval steps.
- **What did it cost?** Attribute estimated spend to model usage using versioned pricing, including cached tokens and failed attempts.
- **Did it work?** Evaluate outputs against versioned test cases, separating correct failure handling from successful business tasks.
- **Did a change make it better?** Compare matched baseline and candidate runs and enforce quality and cost policies in CI.

## Example: cheaper is not always better

Reducing a tool agent's retry budget from two attempts to one saves tokens, but also prevents a previously successful task from recovering.

| Metric | Baseline | Candidate |
| --- | ---: | ---: |
| Correct cases | 5 / 6 | 4 / 6 |
| Successful business tasks | 3 / 6 | 2 / 6 |
| Model calls | 12 | 8 |
| Total estimated cost | $0.0226 | $0.0154 |
| Cost per successful task | $0.007533333333 | $0.007700000000 |

**Total spend decreases by 31.86%, yet cost per successful task increases by 2.21%.** The candidate also loses a previously correct case. AgentMeter's regression gate rejects this change.

These are reproducible synthetic fixture results, not live provider prices or production performance measurements.

## What you can do

| Feature | What it gives you |
| --- | --- |
| Observability dashboard | Project-scoped usage, estimated spend, cost coverage and nested trace inspection |
| Python SDK | Metadata-only instrumentation with bounded background delivery and retries |
| Multi-provider accounting | OpenAI Responses and Chat Completions; Anthropic Messages with separate cache-read and cache-write accounting |
| Versioned pricing | Decimal cost estimates selected by event time; unknown costs remain unknown |
| Agent examples | Deterministic tool-calling and retrieval-augmented generation (RAG) workflows |
| Evaluation and benchmarking | Versioned datasets, paired case comparisons, quality metrics and cost per successful task |
| Regression gate | Nonzero exit on policy violations or inconclusive cost comparisons |
| OpenTelemetry import | Offline conversion of a bounded subset of OTLP JSON spans |
| Local performance testing | Measured HTTP batch latency and confirmed ingestion throughput |

## Architecture

```mermaid
flowchart LR
    A["AI agents / provider usage"] --> S["Python SDK"]
    O["OTLP JSON exports"] --> I["Offline import adapter"]
    S --> API["FastAPI ingestion API"]
    I --> API
    API --> P["PostgreSQL"]
    API --> C["Versioned pricing engine"]
    C --> P
    P --> Q["Analytics API"]
    Q --> W["Next.js dashboard"]
    D["Versioned test dataset"] --> E["Offline agent evaluator"]
    E --> B["Paired benchmark"]
    B --> G["CI regression gate"]
```

The telemetry path is separate from agent execution: AgentMeter does not proxy model requests. The offline evaluation path runs deterministic examples without requiring a provider account or database.

## Quick start

### 1. Try the benchmark without Docker or API keys

Clone the public repository and use Python 3.12 (the API requires 3.12):

```sh
git clone https://github.com/vineethg519/agentmeter-ai.git
cd agentmeter-ai
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e "./packages/python-sdk[dev]"
python packages/python-sdk/examples/benchmark.py
```

Save a reproducible machine-readable comparison:

```sh
python packages/python-sdk/examples/benchmark.py --format json --output /tmp/agentmeter-benchmark.json
```

Run the regression gate against an unchanged reference configuration, then try a deliberately inferior candidate:

```sh
python packages/python-sdk/examples/regression_gate.py
python packages/python-sdk/examples/regression_gate.py --candidate-attempts 1
```

The first command should pass; the second should exit with status 1. No paid model calls are made.

### 2. Start the observability platform

Prerequisites: Docker with Compose v2. For a **fresh checkout only**, copy `.env.example` to `.env`, set a unique URL-safe database password and generate a local administrator token:

```sh
python -c "import secrets; print('am_admin_' + secrets.token_urlsafe(32))"
```

Set the generated token as `AGENTMETER_ADMIN_TOKEN` in your ignored `.env` file. Never commit credentials. Do not overwrite an existing environment file.

```sh
docker compose up --build --wait
docker compose exec -T api /opt/venv/bin/alembic upgrade head
docker compose exec -T api /opt/venv/bin/alembic check
```

- Dashboard: http://localhost:3000
- Interactive API documentation: http://localhost:8000/docs

Create a project and issue a project ingestion key using the [credentials guide](docs/CREDENTIALS.md). Register the synthetic [OpenAI](docs/PRICING.md) and [Anthropic](docs/ANTHROPIC.md) pricing fixtures, set `AGENTMETER_PROJECT_KEY` securely in your shell, then run:

```sh
python packages/python-sdk/examples/tool_agent.py --scenario all
python packages/python-sdk/examples/rag_agent.py --scenario all
python packages/python-sdk/examples/anthropic_agent.py
```

Refresh the dashboard and explore the resulting traces, usage and costs. Stop services with `docker compose down`; **do not add `-v` unless you intend to delete your database.**

## Instrument your own agent

```python
import os
from agentmeter import AgentMeter

with AgentMeter(api_key=os.environ["AGENTMETER_PROJECT_KEY"]) as meter:
    with meter.trace("support-agent", task_id="demo-task") as task:
        with meter.span("model-call") as span:
            # Replace this synthetic usage with your completed provider response usage.
            span.record_usage(
                {"input_tokens": 400, "output_tokens": 100,
                 "input_tokens_details": {"cached_tokens": 100}},
                provider="openai",
                model="example-model",
            )
        task.record_task(True)  # Replace with the verified business outcome.
    meter.flush()
    print(meter.stats())
```

See the [SDK guide](docs/SDK.md) for delivery behavior and provider-specific usage contracts. A successful model call alone does not establish business success.

## Testing and documentation

```sh
python -m pytest packages/python-sdk/tests -v
```

GitHub Actions also runs API tests against disposable PostgreSQL, frontend type checking and tests, production builds, SDK packaging, regression gate checks and Docker smoke tests.

| Start here | Engineering details |
| --- | --- |
| [Complete local verification](docs/RELEASE_CHECKLIST.md) | [Architecture](docs/ARCHITECTURE.md) |
| [Development setup](docs/DEVELOPMENT.md) | [API and data contracts](docs/CONTRACTS.md) |
| [Dashboard](docs/DASHBOARD.md) | [Database and migrations](docs/DATABASE.md) |
| [Python SDK](docs/SDK.md) | [Ingestion](docs/INGESTION.md) |
| [Tool agent](docs/TOOL_AGENT.md) | [Pricing](docs/PRICING.md) |
| [RAG agent](docs/RAG_AGENT.md) | [Anthropic adapter](docs/ANTHROPIC.md) |
| [Evaluation](docs/EVALUATION.md) | [Security and quality](docs/QUALITY.md) |
| [Paired benchmark](docs/BENCHMARK.md) | [Roadmap](docs/ROADMAP.md) |

## Project status and limitations

AgentMeter is a local-first, noncommercial portfolio release candidate. The dashboard covers telemetry and trace exploration; evaluation and benchmark reports are currently CLI/JSON outputs. Demo costs and model timings are synthetic. Live provider integration, invoice reconciliation, a live OTLP receiver, production-grade authentication/rate limiting and measured performance guarantees are not included. Dependency audit, clean-clone and local release verification remain outstanding.

The source repository is public. This is an independent portfolio project, not a hosted service or commercial offering. Public visibility does not grant an open-source license; license selection and name clearance remain outstanding.
