"""Bounded loopback-only ingestion measurement; writes synthetic traces."""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

import httpx


def measure(key, requests=20, batch_size=10, workers=2):
    if not 1 <= requests <= 200 or not 1 <= batch_size <= 50 or not 1 <= workers <= 8:
        raise ValueError("invalid load bounds")
    if not key.startswith("am_pk_"):
        raise ValueError("project key required")
    run_id = uuid4().hex

    def send(index):
        trace = f"load-{run_id}-{index}"
        stamp = datetime.now(timezone.utc).isoformat()
        events = [{"schema_version": "1.0", "event_id": f"{trace}-{n}",
                   "trace_id": trace, "span_id": f"s{n}", "event_type": "span.completed",
                   "occurred_at": stamp, "workflow": "local-load", "name": "fixture",
                   "status": "success", "duration_ms": 0} for n in range(batch_size)]
        start = perf_counter()
        try:
            response = client.post("/api/v1/events/batch", json={"events": events})
            results = response.json()["results"] if response.status_code == 200 else []
            accepted = len(results) == len(events) and all(
                x["event_id"] == y["event_id"] and x["status"] == "accepted"
                for x, y in zip(results, events))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            accepted = False
        return accepted, (perf_counter() - start) * 1000

    with httpx.Client(base_url="http://127.0.0.1:8000",
                      headers={"Authorization": "Bearer " + key},
                      timeout=10, trust_env=False, follow_redirects=False) as client:
        start = perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(send, range(requests)))
        elapsed = perf_counter() - start
    successful = sum(ok for ok, _ in results)
    times = sorted(ms for _, ms in results)
    return {"run_id": run_id, "requests": requests, "batch_size": batch_size,
            "workers": workers, "successful_requests": successful,
            "failed_requests": requests - successful,
            "confirmed_events": successful * batch_size,
            "confirmed_events_per_second": round(successful * batch_size / elapsed, 3),
            "request_p50_ms": round(times[(requests * 50 + 99) // 100 - 1], 3),
            "request_p95_ms": round(times[(requests * 95 + 99) // 100 - 1], 3),
            "elapsed_seconds": round(elapsed, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    try:
        result = measure(os.environ["AGENTMETER_PROJECT_KEY"], args.requests,
                         args.batch_size, args.workers)
    except (KeyError, ValueError):
        parser.exit(2, "Invalid load options or missing project key\n")
    print(json.dumps(result, indent=2))
    return int(result["failed_requests"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
