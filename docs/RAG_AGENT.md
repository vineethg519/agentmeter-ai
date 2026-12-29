# Local RAG example (issue #9)

This deterministic retrieval-augmented generation example uses four synthetic support documents, lexical overlap ranking and an extractive mock generator. It runs without embeddings, a vector database, a hosted model or any paid service. Only AgentMeter telemetry uses the network.

## Run

Start the existing Compose stack and apply migrations if needed. Activate Python 3.12+, install the SDK and set AGENTMETER_PROJECT_KEY to your active project key.

```sh
python -m pip install -e "./packages/python-sdk[dev]"
python -m pytest packages/python-sdk/tests
python packages/python-sdk/examples/rag_agent.py --scenario all
python packages/python-sdk/examples/rag_agent.py --scenario distractor --k 2
```

The CLI prints the task outcome, retrieved fixture IDs, recall, reciprocal rank, answer and delivery stats. The synthetic documents are printed only locally; queries, content, answers, relevance labels and retrieved IDs are not sent as telemetry.

## Pipeline and evaluation

The retriever lowercases and tokenizes ASCII alphanumeric terms, ranks by distinct term overlap, discards zero matches and breaks ties by document ID. Default k=1 (allowed 1–3). Context assembly includes ranked whole passages under a 240-character budget, counting separators and stopping at the first overflow. The generator extracts the first passage only; expected answers and relevance labels are used solely for evaluation. No answer is generated for empty context. The miss fixture has no relevant documents; recall and reciprocal rank are undefined (None), not zero. Business success means an exact expected answer; safe abstention is not counted as a solved task. This is a deliberately small fixture, not a general RAG quality benchmark.

| Scenario (k=1) | Retrieved | Recall@1 | Reciprocal rank | Task | Model calls |
| --- | --- | ---: | ---: | --- | ---: |
| hit | returns | 1 | 1 | success | 1 |
| miss | none | N/A | N/A | failure/abstention | 0 |
| distractor | warranty | 0 | 0 | failure | 1 |

With k=2 the distractor retrieves warranty and shipping; recall becomes 1 and reciprocal rank 0.5, but the first-passage generator still gives the wrong answer. Retrieval quality and answer quality are distinct. Recall is measured on retrieved IDs before context assembly, not the passages surviving the budget. Context exhaustion is independently tested.

## Telemetry and costs

Each case gets a fresh task ID and one local-rag trace. A rag-pipeline span contains retrieve (tool.completed), assemble-context, optional generate-answer (llm.completed) and evaluate-answer spans. A retrieval miss records a failed tool outcome but the pipeline may complete normally; explicit task.completed records business success/failure. Trace completion does not imply answer correctness. Retrieval metrics are printed locally, not persisted by the current telemetry schema. No schema changes or new dependencies.

For each generated answer, fixture usage is 600 input, 80 output and zero cached tokens, with synthetic 25ms model duration. Existing catalog rates of $2.50 input and $10 output per million for openai/example-model yield $0.0023 per generation, $0.0046 for the default three cases. Register applicable synthetic pricing as described in [pricing](PRICING.md). No generation on a miss means no LLM usage event, not an unknown-priced call. Actual prices depend on the catalog effective at ingestion; span duration is locally measured.

Refresh the dashboard and inspect three new local-rag traces, two new model calls and one successful business task out of three. The current dashboard does not expose task success or retrieval-quality KPIs; inspect CLI results for those metrics. Prior executions remain included in overview totals.

Tests cover deterministic ties, misses, distractors, ranking metrics, context boundaries, no-generation behavior, metadata privacy, correlation and fail-open delivery. CLI exits nonzero if telemetry is incomplete or unconfirmed; intentional fixture failures do not cause a nonzero exit. No live provider validation or semantic retrieval quality claims.
