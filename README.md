# AgentMeter AI (working title)

Observe, evaluate and optimize AI agents. A noncommercial, self-hosted portfolio project exploring LLM observability, cost attribution and reproducible agent evaluation.

**Status: local telemetry MVP.** API, authentication, ingestion, pricing and Python SDK are implemented; project analytics dashboard and trace inspection are implemented; offline fixture evaluation is implemented; paired fixture benchmarking is implemented; fixture regression gating, offline OTLP import and bounded local load measurement are implemented. Performance targets remain unmeasured.

## Run the complete demo
See [consolidated release verification](docs/RELEASE_CHECKLIST.md) for the one-pass local test, benchmark and demo commands. Performance results and publication approval remain outstanding.

## Design documents
- [Product requirements](docs/PRD.md)
- [Architecture and diagrams](docs/ARCHITECTURE.md)
- [Data model and API](docs/CONTRACTS.md)
- [Database foundation and migrations](docs/DATABASE.md)
- [Project credentials and local authentication](docs/CREDENTIALS.md)
- [Event ingestion](docs/INGESTION.md)
- [Pricing engine](docs/PRICING.md)
- [Python SDK quick start](docs/SDK.md)
- [Anthropic Messages adapter](docs/ANTHROPIC.md)
- [Deterministic tool agent](docs/TOOL_AGENT.md)
- [Local RAG agent](docs/RAG_AGENT.md)
- [Dataset and evaluator](docs/EVALUATION.md)
- [Paired benchmark CLI](docs/BENCHMARK.md)
- [Dashboard and analytics](docs/DASHBOARD.md)
- [Security and testing](docs/QUALITY.md)
- [Roadmap and issue backlog](docs/ROADMAP.md)
- [Architecture decisions](docs/adr/0001-foundation.md)

## Local foundation quick start
See [development guide](docs/DEVELOPMENT.md) for Docker Compose setup, tests and limitations. No hosted account or billing is planned.

## Publication
Private during planning; public release and proposed Apache-2.0 license subject to owner approval, employer IP and immigration review. Working name is not cleared. No commercial services or sponsorships.
