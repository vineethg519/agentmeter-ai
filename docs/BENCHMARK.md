# Paired benchmark CLI (issue #12)

Compare two configurations of the same deterministic support agents on one validated dataset. No API keys, network calls, database or Docker required.

From repository root with Python 3.12+:

```sh
python -m pip install -e "./packages/python-sdk[dev]"
python packages/python-sdk/examples/benchmark.py
python packages/python-sdk/examples/benchmark.py --format json --output /tmp/agentmeter-benchmark.json
python -m pytest packages/python-sdk/tests -v
```

Default baseline allows two attempts, candidate one; both use RAG k=1. Override with --baseline-attempts, --candidate-attempts, --baseline-k, --candidate-k (1–3). Use --dataset to select a versioned dataset. Both sides execute the same cases in the same order; comparison rejects differing schema, dataset identity/version/hash, price snapshot, case IDs/order/kinds or inconsistent summaries. Reports contain both complete evaluations and per-case transitions. The report is reproducible for unchanged code, fixtures and configuration; it does not compare arbitrary Git revisions. Record the Git revision separately when archiving reports.

| Metric | Baseline | Candidate |
| --- | ---: | ---: |
| Correct cases | 5/6 | 4/6 |
| Business successes | 3/6 | 2/6 |
| Attempts | 7 | 6 |
| Retries | 1 | 0 |
| Model calls | 12 | 8 |
| Total cost USD | 0.0226 | 0.0154 |
| Cost per successful task USD | 0.007533333333 | 0.007700000000 |
| Synthetic model p95 ms | 100 | 80 |

The candidate loses order-retry: total spend decreases 31.858407079646%, but cost per successful task increases 2.212389380531%. Cost includes unsuccessful tasks and failed attempts. Deltas use candidate minus baseline and Decimal, rounding half-even to 12 places. Per-success deltas are calculated from aggregate totals and denominators before rounding; zero baseline yields an undefined relative change. Missing coverage suppresses total cost comparisons and per-success deltas, even if known partial spend exists. Zero successes suppresses per-success comparison. Correctness and business regressions are reported per matched case, even if improvements elsewhere offset aggregate losses.

Latency is explicitly synthetic: nearest-rank p50 and p95 of summed fixture model durations per case, including zero-call cases and retry time. It is not measured elapsed time or production performance. The separate [local load utility](RELEASE_CHECKLIST.md#measured-local-load) measures HTTP ingestion latency, not model latency. JSON is stable and contains local synthetic case answers; no telemetry is sent. CLI reports regressions but exits successfully for valid comparisons; invalid inputs exit 2. Use the separate regression_gate.py CLI for [policy enforcement](RELEASE_CHECKLIST.md). No schema migrations or dependencies.
