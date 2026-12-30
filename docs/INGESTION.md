# Event ingestion (issue #4)

## Contract
POST /api/v1/events accepts one version 1.0 event; returns 201 accepted or 200 duplicate. POST /api/v1/events/batch accepts {"events":[...]} with 1–100 events, returns 200 and ordered results. A conflicting event ID returns 409 for the entire request, with no partial writes. Invalid schema returns generic 422; body exceeding 256 KiB returns 413. No rate limiting yet. The batch contract intentionally chooses atomic rejection rather than partial results.

Only project bearer keys may ingest. Project ID comes from authenticated principal. Accepted event types: trace.started/completed, span.started/completed, llm.completed, tool.completed, task.completed. Every event requires trace/span/event IDs and timezone-bearing timestamp. LLM events require provider/model; usage is optional, nonnegative strict integers within signed bigint. Task outcome requires task ID and success/failure. Unknown fields, including nested usage, are rejected. IDs and labels are restricted to bounded identifier characters. This is metadata minimization, not a secret detector: never put prompts, PII, secrets or user content in identifiers or labels. Error responses omit submitted values. Infrastructure logging still requires deployment-specific review.

## Example
```json
{"schema_version":"1.0","event_id":"evt-001","trace_id":"trace-001","span_id":"span-001","event_type":"llm.completed","occurred_at":"2027-01-01T10:00:00Z","provider":"openai","model":"example-model","usage":{"input_tokens":10,"output_tokens":5},"duration_ms":100,"status":"success"}
```

## Persistence decisions
Canonical JSON includes normalized UTC timestamps, sorted keys and explicit defaults. SHA-256 digest distinguishes retry from conflict. Under PostgreSQL default READ COMMITTED, a project row lock serializes ingestion across workers: check event, insert placeholder trace/span, append event, insert usage, rebuild each touched projection once per batch, commit once. No duplicate usage rows. All writes in this feature must acquire the lock. Different projects can proceed concurrently; large projects serialize and projection rebuild scans history, so benchmark and optimize before high throughput. The pricing engine resolves local price versions at event time and stores the selected version and estimated cost atomically with usage. Unknown cost remains NULL; see [pricing](PRICING.md).

Trace start is earliest event timestamp, end is latest event timestamp if any trace.completed exists, status is latest non-null trace completion status. Workflow/task ID and span parent/name use earliest non-null value, span duration/status latest non-null value; ties use event ID. These are deterministic projections, not claims about exact trace duration. Parent may arrive later; self-parent rejected, multi-span cycles not yet validated. Placeholder spans are created for events, not for referenced parents. Readers must tolerate missing parents/cycles. No destructive updates to events through this API.

## Connection management
One lazy bounded SQLAlchemy engine per process, five pooled plus five overflow connections, five-second pool wait and three-second connection timeout. Session per request; dispose on lifespan shutdown. Readiness still uses its independent psycopg check. Process-local pool is not a global connection cap. No new dependencies.

## Local validation
Pull the branch, docker compose up --build --wait, ensure alembic upgrade head was applied. Authorize ProjectBearer in Swagger at http://localhost:8000/docs with an active project key. Submit example twice (201 then 200 duplicate); change duration with same ID (409). Batch two distinct IDs (200); include a conflicting ID (409, entire batch rolled back). Submit unknown prompt field (422). Use admin token in ProjectBearer (401). Verify events/usage via SQL without printing secrets. CI runs import/OpenAPI checks, undefined-name lint, and real PostgreSQL integration tests including concurrent retries. Runtime verification is required before merge.
