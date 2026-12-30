# Data and API contracts (draft)

```mermaid
erDiagram
 PROJECT ||--o{ API_KEY : owns
 PROJECT ||--o{ TRACE : owns
 TRACE ||--o{ SPAN : contains
 SPAN ||--o{ EVENT : records
 EVENT ||--o| USAGE : measures
 PRICE_VERSION ||--o{ USAGE : prices
 PROJECT ||--o{ DATASET : owns
 DATASET ||--o{ BENCHMARK : evaluates
 BENCHMARK ||--o{ CASE_RESULT : contains
```
Project-scoped composite keys prevent cross-project joins. Events are append-only; unique (project_id,event_id). Same ID/different canonical payload returns 409. Traces and spans are projections and may arrive out of order. Use UTC timestamptz, nonnegative token counts and NUMERIC(24,12) USD. Price snapshots keyed by provider/model/effective date; record the selected version. Missing prices or usage remain unknown, with coverage reported separately. Index project/time, project/trace, and provider/model/effective date.

## HTTP
| Method | Path | Purpose |
|---|---|---|
| GET | /health | Liveness |
| POST | /api/v1/projects | Admin creates project |
| POST | /api/v1/projects/{id}/keys | Admin issues scoped key |
| POST | /api/v1/events | Ingest one event |
| POST | /api/v1/events/batch | Ingest bounded batch |
| GET | /api/v1/traces | Admin: cursor-paginated traces, required project_id |
| GET | /api/v1/traces/{id} | Admin: project-scoped span tree data |
| GET | /api/v1/analytics/overview | Admin: project_id and optional UTC time window |
| GET | /api/v1/pricing | Admin lists pricing snapshots |
| POST | /api/v1/pricing | Admin registers immutable pricing snapshot |
| POST | /api/v1/benchmarks | Register benchmark results (later) |

Ingestion uses Bearer project key; reads/admin use separate local admin credentials. Never trust client project ID. Batch response identifies accepted/duplicate events in request order; invalid or conflicting batches are rejected atomically. See [ingestion contract](INGESTION.md). Return 401 invalid credentials, 401 wrong credential type, 409 conflict, 422 invalid schema, 413 oversized body, rate limiting is not implemented. Cursor pagination for traces.

```json
{"schema_version":"1.0","event_id":"evt-001","trace_id":"trace-001","span_id":"span-001","parent_span_id":null,"event_type":"llm.completed","workflow":"research","provider":"openai","model":"example-model","usage":{"input_tokens":2400,"output_tokens":650,"cached_input_tokens":0},"duration_ms":1850,"status":"success","occurred_at":"2027-01-01T10:00:00Z"}
```
Task outcome events carry a stable task ID shared by retries and explicit success/failure. Transport success is not task success. Token categories must follow provider definitions to avoid double-counting. Cost per success = known cohort spend including failed attempts / distinct successful tasks; flag incomplete cost coverage, and N/A for zero successes. Pricing uses normalized inclusive input counts with cached-read subset, exact decimal rates and event-time resolution; see [pricing](PRICING.md). Prices illustrative until verified against provider documentation.

See [dashboard analytics](DASHBOARD.md) for response shapes, coverage and pagination semantics.
