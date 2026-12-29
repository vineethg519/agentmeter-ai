"""Bounded best-effort delivery with one worker and stable retry payloads."""
import json
import threading
import time
from collections import deque
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class DeliveryStats:
    queued: int
    delivered: int
    dropped: int
    retries: int
    pending: int


class Delivery:
    def __init__(self, endpoint, api_key, *, capacity, batch_size, timeout, max_retries,
                 transport=None):
        if (type(batch_size) is not int or type(capacity) is not int
                or not 1 <= batch_size <= 100 or not batch_size <= capacity <= 100000):
            raise ValueError("Require 1 <= batch_size <= 100 and batch_size <= capacity <= 100000")
        if (type(max_retries) is not int or type(timeout) not in {int, float}
                or not 0 < timeout <= 60 or not 0 <= max_retries <= 5):
            raise ValueError("Invalid timeout or retry count")
        url = httpx.URL(endpoint)
        if (url.scheme not in {"http", "https"} or not url.host or url.userinfo
                or url.query or url.fragment or url.path not in {"", "/"}):
            raise ValueError("Endpoint must be an HTTP(S) base URL without credentials")
        if url.scheme == "http" and url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Non-loopback endpoint requires HTTPS")
        self._url = str(url).rstrip("/") + "/api/v1/events/batch"
        self._client = httpx.Client(
            headers={"Authorization": "Bearer " + api_key},
            timeout=httpx.Timeout(timeout), follow_redirects=False,
            trust_env=False, transport=transport,
        )
        self._capacity, self._batch_size = capacity, batch_size
        self._max_retries = max_retries
        self._cv = threading.Condition()
        self._queue = deque()
        self._queued = self._delivered = self._dropped = self._retries = 0
        self._pending = 0
        self._finished = 0
        self._closing = False
        self._worker = threading.Thread(target=self._run, name="agentmeter-delivery", daemon=True)
        self._worker.start()

    def drop(self):
        with self._cv:
            self._dropped += 1

    def enqueue(self, event):
        # Immutable serialized snapshot; caller mutation cannot change retry payload.
        try:
            payload = json.dumps(event, separators=(",", ":"), ensure_ascii=True).encode()
        except Exception:
            self.drop()
            return False
        with self._cv:
            if self._closing or self._pending >= self._capacity or len(payload) > 2048:
                self._dropped += 1
                return False
            self._queue.append(payload)
            self._queued += 1
            self._pending += 1
            self._cv.notify_all()
            return True

    def stats(self):
        with self._cv:
            return DeliveryStats(self._queued, self._delivered, self._dropped,
                                 self._retries, self._pending)

    def flush(self, timeout=5.0):
        """Wait for events accepted before this call to finish (delivery or drop)."""
        with self._cv:
            target = self._queued
            return self._cv.wait_for(lambda: self._finished >= target, timeout=max(0, timeout))

    def shutdown(self, timeout=5.0):
        """Stop accepting, drain accepted events, close client on worker exit."""
        with self._cv:
            self._closing = True
            self._cv.notify_all()
        self._worker.join(timeout=max(0, timeout))
        return not self._worker.is_alive()

    def _run(self):
        try:
            while True:
                with self._cv:
                    self._cv.wait_for(lambda: self._queue or self._closing)
                    if not self._queue:
                        return
                    # Brief coalescing window without delaying producers.
                    if not self._closing and len(self._queue) < self._batch_size:
                        self._cv.wait_for(
                            lambda: self._closing or len(self._queue) >= self._batch_size,
                            timeout=0.02,
                        )
                    batch = [self._queue.popleft()
                             for _ in range(min(self._batch_size, len(self._queue)))]
                try:
                    delivered = self._send(batch)
                except Exception:
                    delivered = False
                with self._cv:
                    self._delivered += len(batch) if delivered else 0
                    self._dropped += 0 if delivered else len(batch)
                    self._pending -= len(batch)
                    self._finished += len(batch)
                    self._cv.notify_all()
        finally:
            self._client.close()

    def _send(self, batch):
        body = b'{"events":[' + b",".join(batch) + b"]}"
        ids = [json.loads(item)["event_id"] for item in batch]
        for attempt in range(self._max_retries + 1):
            retryable = False
            try:
                response = self._client.post(
                    self._url, content=body, headers={"Content-Type": "application/json"}
                )
                if response.status_code == 200:
                    results = response.json()["results"]
                    return (
                        isinstance(results, list) and len(results) == len(ids)
                        and all(row["event_id"] == eid and row["status"] in {"accepted", "duplicate"}
                                for row, eid in zip(results, ids))
                    )
                retryable = response.status_code in {408, 429} or 500 <= response.status_code <= 599
            except httpx.TransportError:
                retryable = True
            if not retryable or attempt == self._max_retries:
                return False
            with self._cv:
                self._retries += 1
            time.sleep(min(0.1 * 2**attempt, 1.0))
        return False
