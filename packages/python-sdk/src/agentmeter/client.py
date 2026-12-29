"""Explicit trace/span instrumentation without provider monkey-patching."""
import asyncio
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

from .transport import Delivery
from .usage import count, normalize_usage


def _id():
    return uuid4().hex


def _label(value, limit=200, pattern=r"[A-Za-z0-9_.:/-]+"):
    return value if isinstance(value, str) and len(value) <= limit and re.fullmatch(
        pattern, value
    ) else None


class Span:
    def __init__(self, meter, trace_id, span_id, parent_id, workflow, task_id, name):
        self._meter = meter
        self.trace_id, self.span_id = trace_id, span_id
        self._parent, self._workflow, self._task_id, self._name = parent_id, workflow, task_id, name

    def _emit(self, event_type, **fields):
        self._meter._emit(self, event_type, fields)

    def record_usage(self, usage, *, model, provider="openai", api="responses",
                     duration_ms=None, status="success"):
        """Record one completed provider call; never send response or exception text."""
        try:
            provider = _label(provider, 64, r"[A-Za-z0-9_.-]+")
            model = _label(model)
            if provider is None or model is None or status not in {
                "success", "failure", "error", "cancelled"
            }:
                self._meter._delivery.drop()
                return
            self._emit("llm.completed", provider=provider, model=model,
                       usage=normalize_usage(usage, provider=provider, api=api),
                       duration_ms=count(duration_ms), status=status)
        except Exception:
            self._meter._delivery.drop()

    def record_tool(self, *, duration_ms=None, status="success"):
        """Record a completed local tool execution without arguments or results."""
        if status not in ("success", "failure", "error", "cancelled"):
            self._meter._delivery.drop()
            return
        self._emit("tool.completed", duration_ms=count(duration_ms), status=status)

    def record_task(self, success):
        """Explicit business outcome; exceptions/transport success are not task outcomes."""
        if self._task_id is None or type(success) is not bool:
            self._meter._delivery.drop()
            return
        self._emit("task.completed", status="success" if success else "failure")


class AgentMeter:
    def __init__(self, *, endpoint="http://localhost:8000", api_key,
                 capacity=1000, batch_size=50, timeout=2.0, max_retries=2, transport=None):
        if not isinstance(api_key, str) or not re.fullmatch(r"am_pk_[A-Za-z0-9_-]{43}", api_key):
            raise ValueError("A project API key is required")
        self._context = ContextVar("agentmeter_span", default=None)
        self._delivery = Delivery(endpoint, api_key, capacity=capacity, batch_size=batch_size,
                                  timeout=timeout, max_retries=max_retries, transport=transport)

    def _emit(self, span, event_type, fields):
        try:
            self._delivery.enqueue({
                "schema_version": "1.0", "event_id": _id(), "trace_id": span.trace_id,
                "span_id": span.span_id, "parent_span_id": span._parent,
                "workflow": span._workflow, "task_id": span._task_id, "name": span._name,
                "event_type": event_type, "occurred_at": datetime.now(timezone.utc).isoformat(),
                **fields,
            })
        except Exception:
            self._delivery.drop()

    @contextmanager
    def _scope(self, span, kind):
        token = self._context.set(span)
        started = time.monotonic()
        status = "success"
        try:
            span._emit(kind + ".started")
            yield span
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except BaseException:
            status = "error"
            raise
        finally:
            try:
                span._emit(kind + ".completed",
                           duration_ms=int((time.monotonic() - started) * 1000), status=status)
            finally:
                self._context.reset(token)

    def trace(self, workflow, *, task_id=None):
        root = Span(self, _id(), _id(), None, _label(workflow),
                    _label(task_id, 128, r"[A-Za-z0-9_.:-]+"), None)
        return self._scope(root, "trace")

    def span(self, name):
        parent = self._context.get()
        if parent is None:
            # Standalone span is a new trace with no explicit trace lifecycle.
            child = Span(self, _id(), _id(), None, None, None, _label(name))
        else:
            child = Span(self, parent.trace_id, _id(), parent.span_id,
                         parent._workflow, parent._task_id, _label(name))
        return self._scope(child, "span")

    def stats(self):
        return self._delivery.stats()

    def flush(self, timeout=5.0):
        return self._delivery.flush(timeout)

    def shutdown(self, timeout=5.0):
        return self._delivery.shutdown(timeout)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.shutdown()
        return False
