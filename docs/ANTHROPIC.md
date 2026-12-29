# Anthropic Messages adapter (issue #10)

This adapter consumes completed Anthropic Messages usage objects (mapping or attributes) with provider="anthropic", api="messages". No Anthropic SDK dependency or provider network call. Only ordinary token billing is supported; callers must exclude special tiers, discounts, separately billed tools and other pricing modifiers. Official references: https://platform.claude.com/docs/en/build-with-claude/prompt-caching and https://platform.claude.com/docs/en/manage-claude/usage-cost-analytics-api .

Anthropic input_tokens excludes cache reads and writes. AgentMeter normalizes inclusive input as uncached + read + creation; cached_input_tokens is read only; cache_write_5m_tokens and cache_write_1h_tokens are separate subsets. A positive creation count requires an explicit matching TTL breakdown. Missing, invalid, overflowing or inconsistent counts and non-null server_tool_use yield unknown usage rather than invented zero costs. Zero creation with absent breakdown maps to two explicit zero counts. OpenAI normalization is unchanged.

Cost = (uncached * input rate + read * cached rate + 5m writes * 5m rate + 1h writes * 1h rate + output * output rate) / 1,000,000. Rates are independent immutable decimal strings, not hard-coded multipliers. Missing required rates or counts leave cost unknown. Anthropic requires explicit cache counts even for uncached calls. Catalog versions match exact provider/model and event time. Migration 0002_cache_writes adds nullable columns without repricing historical rows. Historical 1.0 event hashes remain compatible when new optional fields are absent or null. Downgrade drops the new breakdown columns and should not be used casually.

## Local example

Rebuild the API and apply the additive migration before sending telemetry:

```sh
docker compose up -d --build --wait api
docker compose exec api /opt/venv/bin/alembic upgrade head
docker compose exec api /opt/venv/bin/alembic check
python -m pip install -e "./packages/python-sdk[dev]"
```

Register the following **synthetic**, non-live rates in POST /api/v1/pricing with AdminBearer:

```json
{"provider":"anthropic","model":"claude-fixture","effective_at":"2026-12-01T00:00:00Z","input_usd_per_million":"3","output_usd_per_million":"15","cached_input_usd_per_million":"0.30","cache_write_5m_usd_per_million":"3.75","cache_write_1h_usd_per_million":"6","source":"synthetic-claude-fixture"}
```

Use an active project key in AGENTMETER_PROJECT_KEY and run:

```sh
python packages/python-sdk/examples/anthropic_agent.py
python -m pytest packages/python-sdk/tests -v
```

Expected normalized usage: 600 inclusive input, 50 output, 200 cache reads, 100 five-minute writes and 200 one-hour writes. Expected cost: $0.002685. Refresh the dashboard and inspect anthropic/claude-fixture and the anthropic-fixture trace. Existing input totals include writes; the cached subset still means reads. The dashboard does not yet show separate write breakdowns; inspect usage columns in PostgreSQL. No real provider calls, invoice reconciliation, streaming aggregation or automatic live rate loading.

Tests cover mapping and attribute objects, missing/invalid counts, TTL mismatch, overflow, hosted tool usage, wire privacy, exact decimal arithmetic, historical event digest compatibility, versioned ingestion and migration consistency through existing CI.
