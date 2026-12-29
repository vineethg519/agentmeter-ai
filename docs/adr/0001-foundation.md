# ADR 0001 — Foundation decisions
Status: proposed

- Modular monolith (FastAPI) over microservices: fewer operational moving parts; module boundaries permit later extraction.
- Python backend and SDK over TypeScript-only: hands-on AI ecosystem learning; two toolchains increase setup overhead.
- Next.js/TypeScript frontend: familiar typed UI; keep database access behind API.
- PostgreSQL over ClickHouse: transactional deduplication and sufficient initial analytics; revisit after measurement.
- SDK instrumentation over gateway: no proxy dependency; best-effort capture can lose events, so expose coverage.
- Decimal, versioned pricing: historical estimates reproducible; registry needs maintenance.
- Docker Compose and local-only defaults: no mandatory cloud or central telemetry; operator owns backups and deployment.
- Apache-2.0 proposed: low integration friction; permits commercial reuse. Do not publish until owner approves.
