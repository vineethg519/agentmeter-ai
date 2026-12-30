"""Bounded offline adapter for OTLP JSON trace exports (not an OTLP receiver)."""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from evaluate import unique_object


def require(ok, message):
    if not ok:
        raise ValueError(message)


def id_hex(value, length):
    require(isinstance(value, str) and re.fullmatch(f"[0-9a-fA-F]{{{length}}}", value)
            and int(value, 16) != 0, "invalid OTLP identifier")
    return value.lower()


def nanos(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value),
            "invalid OTLP timestamp")
    number = int(value)
    require(0 < number <= 2**64 - 1, "timestamp outside uint64")
    return number


def stamp(value):
    seconds, ns = divmod(value, 10**9)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(
        microsecond=ns // 1000).isoformat()


def event_id(trace, span, kind):
    return hashlib.sha256(f"otlp-v1:{trace}:{span}:{kind}".encode()).hexdigest()


def convert(data):
    require(isinstance(data, dict), "expected OTLP object")
    resources = data.get("resourceSpans")
    require(isinstance(resources, list), "expected resourceSpans")
    events = []
    seen = set()
    for resource in resources:
        for scope in resource["scopeSpans"]:
            for span in scope["spans"]:
                require(len(seen) < 1000, "too many spans")
                trace = id_hex(span["traceId"], 32)
                sid = id_hex(span["spanId"], 16)
                parent = span.get("parentSpanId")
                parent = id_hex(parent, 16) if parent else None
                require(parent != sid and (trace, sid) not in seen, "duplicate/self parent span")
                seen.add((trace, sid))
                start, end = nanos(span["startTimeUnixNano"]), nanos(span["endTimeUnixNano"])
                require(end >= start, "span time reversed")
                status = span.get("status", {}).get("code", 0)
                require(status in (0, 1, 2, "STATUS_CODE_UNSET", "STATUS_CODE_OK",
                                   "STATUS_CODE_ERROR"), "invalid status")
                mapped = ("error" if status in (2, "STATUS_CODE_ERROR") else
                          "success" if status in (1, "STATUS_CODE_OK") else None)
                # Never import arbitrary names, attributes, links, events or status text.
                base = {"schema_version": "1.0", "trace_id": trace, "span_id": sid,
                        "parent_span_id": parent, "workflow": "otlp-import",
                        "name": "otel-span"}
                for kind, when in (("span.started", start), ("span.completed", end)):
                    item = dict(base, event_id=event_id(trace, sid, kind),
                                event_type=kind, occurred_at=stamp(when))
                    if kind == "span.completed":
                        item.update(duration_ms=(end - start) // 10**6, status=mapped)
                    events.append(item)
    require(bool(events), "empty export")
    return sorted(events, key=lambda e: (e["trace_id"], e["span_id"], e["event_type"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(1048577)
        require(len(raw) <= 1048576, "export too large")
        events = convert(json.loads(raw, object_pairs_hook=unique_object))
        batches = [{"events": events[i:i + 100]} for i in range(0, len(events), 100)]
        args.output.write_text(json.dumps(batches, indent=2, sort_keys=True) + "\n")
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError):
        parser.exit(2, "Invalid or unsupported OTLP JSON export\n")


if __name__ == "__main__":
    main()
