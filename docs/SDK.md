# Python SDK (issue #6)

Install locally, not published to PyPI. Python 3.12+; HTTPX is the only runtime dependency. From repository root:
```sh
python -m pip install -e "./packages/python-sdk[dev]"
python -m pytest packages/python-sdk/tests
```
Use python3 or py -3.12 if python is unavailable. Set AGENTMETER_PROJECT_KEY in your local shell using an active project key (never commit it), then run python packages/python-sdk/examples/mock_agent.py. No model calls or paid services. API must be running for delivery; mock agent still completes during outage.

## Public interface
```python
from agentmeter import AgentMeter

with AgentMeter(api_key=project_key) as meter:
    with meter.trace("research", task_id="stable-business-task") as root:
        with meter.span("llm-call") as span:
            # Call your provider yourself; pass only its usage object.
            span.record_usage(usage, model="example-model", duration_ms=120)
        root.record_task(True)
    meter.flush(timeout=5)
    print(meter.stats())
```
Use static safe labels, no prompt, response, exception text, PII or credentials in identifiers. Invalid labels are omitted; invalid provider/model/status drops the usage event. Explicit task outcomes are distinct from trace success. Each record_usage call represents one provider execution; repeated calls create new events, not deduplicated provider calls. Transport retries reuse immutable event IDs and payload bytes. Span/trace IDs are random; ContextVar isolates concurrent tasks and threads (new threads do not inherit context automatically). Scope is synchronous but usable with ordinary with inside async functions; do not share one context manager instance across tasks. Do not reuse a client after fork; initialize in each process.

Use span.record_tool(duration_ms=..., status="success") to record a completed tool execution, without tool arguments or results. See [tool agent](TOOL_AGENT.md) for a runnable bounded example.

## Delivery policy
One daemon worker per client, condition-protected FIFO, capacity defaults to 1000 including in-flight events, batches up to 50 (configurable max 100), 20ms coalescing window, max 2048 serialized bytes per event (keeps batch below API 256KiB). Drop newest on overflow, never wait for network in instrumentation. HTTPX connect/read/write/pool timeout defaults to 2s per operation, not a total request deadline. Retry transport errors and HTTP 408/429/5xx with bounded exponential delays (default two retries). No redirects, proxy environment disabled; HTTP allowed only for loopback, HTTPS elsewhere. No automatic Retry-After support yet. Permanent errors or malformed acknowledgments drop entire batch; no splitting, disk spool or exactly-once guarantee. Server may have committed before an acknowledgment was lost; dropped means delivery unconfirmed, not guaranteed absent.

flush(timeout) waits for events accepted before the call to finish (including dropped), returns False on timeout, True does not guarantee successful delivery: inspect stats. Stats queued is cumulative accepted, delivered includes duplicate acknowledgments, dropped includes rejected or exhausted events, pending includes in-flight. shutdown stops accepting and drains, returns False if worker still alive; it will continue draining on its own and can be joined again. Context manager calls bounded shutdown; daemon may lose pending events on exit. No implicit atexit hook. Configuration errors raise explicitly; runtime delivery failures do not raise in agent code. No provider monkey-patching.

## Usage normalization
OpenAI Responses (input_tokens/output_tokens/input_tokens_details.cached_tokens) and Chat Completions (prompt_tokens/completion_tokens/prompt_tokens_details.cached_tokens) text-only formats are supported via explicit api selection. Accept attribute objects or mappings. Missing/invalid counts are unknown, not zero. Known audio usage or impossible cached split returns unknown counts. Anthropic Messages supports explicit cache-read and TTL-specific cache-write accounting; see [Anthropic adapter](ANTHROPIC.md). Other providers return unknown; no automatic inference of unsupported billing, cache writes or multimodal pricing. Caller must ensure text-only model billing and exact catalog model name. Provider integrations use fixtures, not live SDK calls.

## Validation
CI installs package, lints, runs mock HTTP tests and builds wheel/sdist. Tests cover trace/span correlation, task outcome, exception propagation, retries, permanent errors, outage, capacity, deadline, concurrent tasks/threads and normalization. Local example uses actual API and PostgreSQL. Inspect delivery stats and usage rows. Dependency lockfiles, security review, load testing, automatic integrations and distribution are deferred.
