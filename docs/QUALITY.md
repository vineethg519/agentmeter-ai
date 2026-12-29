# Security, privacy and testing

## Threat model
- Stolen keys: random scoped tokens, store hashes, show once, allow revoke, never log authorization headers.
- Cross-project access: server-derived identity, scoped queries, composite constraints, negative integration tests.
- Secrets or prompt leakage: allowlisted metadata fields, no prompt/response bodies by default, no outbound product telemetry.
- Abuse: body and batch size limits, bounded SDK queues, rate limits, timeouts.
- Unsafe demo tools: sandboxed or mocked tools; no arbitrary shell or real-world writes.
- Supply chain: lockfiles, dependency scanning, secret scanning, least-privilege CI permissions.

## Tests
Unit: decimal pricing, cached token accounting, unknown model, task success denominator, policy thresholds. Integration: Postgres migrations, duplicate and conflicting events, concurrent requests, key revocation, project isolation, out-of-order spans. E2E: seed demo, dashboard and trace view. SDK: timeouts, queue overflow, retry, shutdown flush. CI uses fixtures, no provider keys. Optional live runs use user-owned keys and a spending cap.

## Benchmark gate
Fail candidate if quality below configured minimum or cost per successful task exceeds baseline tolerance. Missing coverage or zero successes is inconclusive/fail closed in CI, not a pass. Report matched cases, sample count, latency distribution and exact versions.

## Release criteria
Document reproducible benchmark hardware and commands, measure p95 and throughput, verify clean clone, publish known limitations. No security or production-readiness certification claimed.
