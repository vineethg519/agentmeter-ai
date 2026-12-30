# Database foundation — issue #2

Seven PostgreSQL tables support the telemetry MVP.

```mermaid
erDiagram
 PROJECTS ||--o{ API_KEYS : owns
 PROJECTS ||--o{ TRACES : owns
 TRACES ||--o{ SPANS : contains
 SPANS ||--o{ EVENTS : records
 EVENTS ||--o| USAGE : measures
 PRICE_VERSIONS o|--o{ USAGE : prices
```

## Decisions and tradeoffs
- SQLAlchemy 2 typed declarative models provide explicit types and schema metadata; Alembic owns schema changes, not create_all at startup.
- PostgreSQL rather than SQLite for integration tests: JSONB, NUMERIC, timezone and composite FK behavior must match deployment.
- UUID local entities; opaque string IDs for external trace/span/event identifiers. Composite project-scoped keys permit same external ID across projects and prevent cross-project references. They do not replace authorization (issue #3).
- Trace and span rows are mutable projections; nullable fields permit placeholders for out-of-order events. Parent ID is intentionally not a foreign key so child-first arrival works. Ingestion creates trace/span placeholders transactionally. Multi-span cycle validation is not implemented.
- Event primary key deduplicates delivery. A canonical payload hash distinguishes conflict from retry; validated metadata is stored in JSONB. Append-only behavior is an application policy, not yet a database-enforced restriction.
- NUMERIC(24,12) and Python Decimal avoid binary float rounding; nonnegative checks permit null unknown usage. Price snapshots record source/effective time; the pricing engine selects the latest effective version for the exact provider/model. Unknown cost is null, not zero.
- Indexes favor project/time and trace/span lookup; the unique pricing identity also indexes model history. No premature partitioning or cascaded deletion.
- Two explicit, reversible revisions freeze historical DDL: 0001_telemetry and 0002_cache_writes. Downgrade deletes telemetry tables and data; only run against disposable databases or with an approved backup plan.
- Migrations run explicitly as an operator task, not concurrently at API startup. Existing readiness remains a connectivity probe, not a schema-version check.
- Credentials and ingestion are implemented. Dataset and benchmark reports are offline JSON artifacts, not database tables.

## Local operation
From repository root, with existing .env and Compose:
```sh
docker compose up -d db
docker compose build api
docker compose run --rm --no-deps api /opt/venv/bin/alembic upgrade head
docker compose run --rm --no-deps api /opt/venv/bin/alembic current
docker compose run --rm --no-deps api /opt/venv/bin/alembic check
docker compose up --build --wait
```
For a fresh disposable database named agentmeter_test, set TEST_DATABASE_URL in apps/api and run uv run pytest tests/test_database.py. Never use the application database for rollback tests. CI provisions a fresh PostgreSQL service. Unit tests alone skip the live migration test when the URL is missing.

## Verification
CI runs the migration integration test and checks schema drift in Docker. Dependency vulnerability review and lockfile work remain outstanding. The migration test checks schema drift, duplicate events, cross-project references, negative tokens, decimal precision and upgrade/downgrade/re-upgrade.
