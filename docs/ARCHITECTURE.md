# Architecture

## System context
```mermaid
flowchart LR
  Dev[Developer] --> App[AI application]
  App --> Provider[LLM provider]
  App -. metadata .-> SDK[Python SDK]
  SDK --> API[AgentMeter API]
  Dev --> Web[Dashboard]
  Web --> API
  API --> DB[(PostgreSQL)]
```

## Containers
```mermaid
flowchart TB
  SDK[External SDK] --> API
  subgraph Local[Self-hosted Docker Compose]
    Web[Next.js dashboard] --> API[FastAPI modular monolith]
    API --> Ingest[Ingestion and auth]
    Ingest --> Cost[Pricing engine]
    Cost --> DB[(PostgreSQL)]
    API --> Query[Analytics and traces]
    Query --> DB
    Runner[Benchmark CLI / optional worker] --> API
  end
  Runner --> Agent[Example agent]
```
The modules are logical boundaries, not independently deployed services. API and web bind to loopback by default; database is not exposed publicly. Benchmark CLI runs outside the request handler.

## Sequence
```mermaid
sequenceDiagram
  participant A as Agent
  participant P as Provider
  participant S as SDK buffer
  participant I as API
  participant D as DB
  A->>P: Model request
  P-->>A: Response and usage
  A->>S: Enqueue metadata
  S->>I: Authenticated event batch
  I->>D: Validate, deduplicate, price, persist
  D-->>I: Commit
  I-->>S: Acknowledge accepted events
```
SDK delivery is best effort: bounded memory queue, timeout, limited retry and explicit flush. Queue overflow increments a local drop counter; telemetry never blocks application success. Unknown price is not zero cost. See [Python SDK](SDK.md) for implemented delivery and instrumentation semantics.

## Benchmark flow
```mermaid
flowchart LR
  D[Versioned dataset] --> B[Baseline run]
  D --> C[Candidate run]
  B --> E[Deterministic evaluator]
  C --> E
  E --> R[Paired report]
  R --> G[CI gate]
```
Use identical cases and recorded configuration; disclose sample sizes, missing usage and nondeterminism. Start with deterministic assertions; optional model judges are later work.
