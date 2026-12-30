# Dataset and evaluator (issue #11)

Run a deterministic offline evaluation of the existing tool and RAG agents. No API key, database, Docker or provider network calls are required. The in-memory instrumentation sink captures actual model usage records and attempt outcomes emitted by the examples; it does not validate HTTP delivery. The SDK's separate tests cover delivery.

## Run from repository root

```sh
python -m pip install -e "./packages/python-sdk[dev]"
python packages/python-sdk/examples/evaluate.py --output /tmp/agentmeter-eval.json
python -m pytest packages/python-sdk/tests -v
```

Default dataset: examples/datasets/support-v1.json (support-fixtures v1.0.0, schema 1.0). The loader rejects extra or missing fields, duplicate JSON keys and case IDs, invalid types (including bool as integer), unknown scenarios/documents, inconsistent labels, invalid versions, empty or oversized datasets. Bump dataset version when changing fixtures; the canonical SHA-256 detects content changes even without a version bump. Reports use sorted JSON keys, stable case order, configuration and a named synthetic rate snapshot; no random IDs or wall-clock times. Report output contains synthetic answers and document IDs and is local, not telemetry.

## Reference results

| Case | Correct behavior | Business success | Attempts | Cost USD |
| --- | --- | --- | ---: | ---: |
| order-ok | yes | yes | 1 | 0.0072 |
| order-retry | yes | yes | 2 | 0.0090 |
| order-missing | yes | no | 1 | 0.0018 |
| rag-hit | yes | yes | 1 | 0.0023 |
| rag-miss | yes | no | 1 | 0 |
| rag-distractor | no | no | 1 | 0.0023 |

Expected totals: 5/6 correct, 3/6 successful business tasks, 7 attempts, 12 model calls, $0.0226 known spend and $0.007533333333 cost per successful task. The evaluator compares both returned answer/value and reported outcome with the fixture; a correct abstention is not a successful business task. RAG expected answers are used by the existing example for its outcome flag, never by its generator; this evaluator also compares the actual returned answer independently. No general-purpose LLM judge.

## Cost rules

Synthetic snapshot synthetic-openai-example-v1 uses input 2.50, output 10 and cached read 0.50 USD per million. Every actual usage record counts, including failed attempts. Input includes cached reads. Unrecognized model or incomplete usage produces unknown cost. Aggregate known spend is a partial sum when coverage is incomplete; all unknown is null; no calls is known zero. Coverage is priced calls / all model calls; no calls yields null. Cost per successful task is total cost across all cases / distinct successful case IDs, not per attempt; any unknown cost or zero successes yields null. Decimal money and ratios are serialized as strings rounded half-even to 12 decimal places. This local fixture snapshot is not a query of the server pricing catalog or an invoice. Synthetic model milliseconds are not measured end-to-end latency.

Try --rag-k 2 or --max-attempts 1 to change behavior. The dataset fingerprint stays constant, while configuration and results change. CLI reports quality failures without returning nonzero; invalid inputs return 2. For paired comparison see [benchmark CLI](BENCHMARK.md); for policy enforcement see [regression gate](RELEASE_CHECKLIST.md). No schema migration, new dependencies or live provider calls.
