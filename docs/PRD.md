# Product requirements

## Goal
Demonstrate end-to-end AI infrastructure engineering through an independently runnable developer tool. The signature demo compares baseline and candidate agent versions on matched cases, reporting cost per successful task alongside quality and latency.

## MVP (week 1)
| ID | Requirement | Acceptance |
|---|---|---|
| P0-1 | Local project and scoped ingestion key | Invalid/revoked keys rejected |
| P0-2 | Python instrumentation for one provider | Example emits trace, span, usage and task outcome |
| P0-3 | Idempotent ingestion | Replaying identical event does not increase spend |
| P0-4 | Versioned price calculation | Decimal fixture matches expected cost; unknown price is flagged |
| P0-5 | Overview and trace explorer | Seeded and real runs distinguishable; cost and latency shown |
| P0-6 | Outcome-aware cost | Failed attempts included; zero successes displayed as N/A |

## Portfolio release (weeks 2–4)
Second provider; dataset and evaluator; paired baseline/candidate benchmark; CI gate; OpenTelemetry adapter; RAG and tool-calling examples; security and performance report. TypeScript SDK and further agents are stretch goals.

## Non-goals
Gateway, billing, cloud SaaS, enterprise compliance claims, customer support services, Kubernetes.

## Success criteria
Fresh clone can run a deterministic demo with no paid API calls; README explains design tradeoffs; tests verify cost and project isolation; optional real-provider run documented. Target 100 events/s and p95 ingestion below 100 ms on a documented local machine; measure before claiming.
