# Pricing engine (issue #5)

The catalog is local and globally shared across projects. Only AdminBearer may register or list versions. No provider network calls, paid services or bundled live rates. Operators must verify rates, currency, effective dates, model identifiers and billing semantics against their own provider documentation before registration. The example below is synthetic, not a claim about OpenAI pricing.

## API
POST /api/v1/pricing registers an immutable version (201; duplicate provider/model/effective_at returns 409). GET /api/v1/pricing lists versions, optionally filtering provider/model, with limit 1–100 and offset 0–100000. No update/delete API. Rate inputs are decimal strings in USD per million tokens (nonnegative, at most 12 integer and 12 fractional digits); effective_at is timezone-aware ISO 8601, normalized to UTC. Source is a required bounded reference label; do not include secrets. Prices are exact case-sensitive model/provider matches; no alias inference or fallback to future versions.

Example:
```json
{"provider":"openai","model":"example-model","effective_at":"2026-12-01T00:00:00Z","input_usd_per_million":"2.50","output_usd_per_million":"10","cached_input_usd_per_million":"0.50","source":"synthetic-demo-not-provider-pricing"}
```

## Normalized usage and arithmetic
For Anthropic Messages, see [provider-specific cache write accounting](ANTHROPIC.md); the formula below describes the original OpenAI-style contract. Schema 1.0 pricing assumes input_tokens includes cached read tokens, cached_input_tokens is that subset, and output_tokens is billable output. SDK adapters must normalize provider-specific categories before submission; unsupported billing schemes (unclassified cache writes, tiered pricing, images/audio, tools, reasoning billed separately, discounts, etc.) are not modeled. Do not register rates for unsupported billing or send unnormalized usage. Existing ingestion accepts cached greater than input for compatibility but cost stays unknown for such records.

Cost = ((input - cached) * input_rate + cached * cached_rate + output * output_rate) / 1,000,000. Use Decimal, local precision 64, round once to 12 decimal places, half-even; totals outside NUMERIC(24,12) are unknown rather than causing ingestion to fail. Missing price, input, output, cached count (unless zero input or identical input/cache rate), or required cached rate leaves estimated_cost_usd NULL. Explicit zero is a real known value. Missing price version stays NULL; if price is selected but usage insufficient, retain its ID with NULL cost.

Example: 2400 input, 650 output, 1000 cached at synthetic rates 2.50/10/0.50 = 0.010500000000 USD. With zero cached = 0.012500000000 USD.

## Historical semantics
Select the latest effective_at <= event occurred_at, using exact provider/model. Persist selected price version and cost inside the ingestion transaction with usage. Retrying an identical event never recalculates it. Existing pre-issue-5 usage and previously unknown estimates are unchanged; inserting a backdated rate affects only newly accepted events. No automatic backfill/repricing, invoice reconciliation or batch-wide catalog snapshot (READ COMMITTED may see newly inserted prices between events). Catalog immutability is API policy, not DB permission enforcement. Issue #10 adds nullable cache-write columns; no dependency addition.

## Local validation
Rebuild API, authorize AdminBearer in Swagger, submit synthetic price above, then authorize ProjectBearer and ingest a new llm.completed event for example-model at or after effective_at with explicit counts. Inspect usage joined to price_versions; retry identical event, verify cost unchanged. Send new event with unknown model or missing counts and verify NULL cost. Use a new event ID, not an old event from issue #4. Existing database volumes remain intact. Automated tests cover decimal rounding, range, missing values, authorization, version conflicts, effective-date boundaries and persistence. CI exercises the pricing tests; verify your local configuration separately.
