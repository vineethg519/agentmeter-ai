# Roadmap and issue-ready backlog

Original planning backlog (60–80 focused hours estimated). Issues 01–14 have implementations in main; issues 15–16 have implementation and documentation but measured local load and clean-clone verification remain outstanding.

| Issue | Milestone | Acceptance criteria | Depends on |
|---|---|---|---|
| 01 Scaffold monorepo | W1 | API health and web page run via Compose | — |
| 02 Database migrations | W1 | Fresh DB migrates and rolls back in test | 01 |
| 03 Project credentials | W1 | Scoped key auth and revocation tested | 02 |
| 04 Event ingestion | W1 | Duplicate and conflict behavior tested | 03 |
| 05 Pricing engine | W1 | Decimal fixtures and unknown price handling | 04 |
| 06 Python SDK | W1 | Mock provider sends events; outage does not fail agent | 04 |
| 07 Dashboard and traces | W1 | Demo trace and cost shown, with coverage | 05,06 |
| 08 Example tool agent | W2 | Bounded tools and explicit task outcomes | 06 |
| 09 RAG example | W2 | Local fixtures and retrieval evaluation | 08 |
| 10 Second provider | W2 | Adapter contract tests | 06 |
| 11 Dataset and evaluator | W2 | Versioned cases and deterministic results | 08 |
| 12 Paired benchmark CLI | W3 | Baseline/candidate report on same cases | 11 |
| 13 CI regression gate | W3 | Intentional regression fails CI | 12 |
| 14 OpenTelemetry adapter | W3 | Imported fixture correlates spans | 04 |
| 15 Security and load tests | W4 | Document measured results and limitations | 07 |
| 16 Portfolio release | W4 | README, demo, architecture and clean-clone verification | 13,15 |

The repository is public. Name and license clearance and applicable employer IP and immigration review remain owner responsibilities. No monetization or commercial operations planned.
