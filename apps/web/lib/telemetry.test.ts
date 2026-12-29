import { describe, expect, it } from "vitest";
import { coverage, money, spanTree } from "./telemetry";
import type { Span } from "./telemetry";

const span = (id: string, parent: string | null): Span => ({
  span_id: id, parent_span_id: parent, name: null, status: null, duration_ms: null,
});
describe("telemetry presentation", () => {
  it("distinguishes zero and unknown", () => {
    expect(money(null)).toBe("Unknown");
    expect(money("0.000000000000")).toBe("$0.000000000000");
    expect(coverage(0, 0)).toBe("N/A");
    expect(coverage(1, 2)).toBe("50.0%");
  });
  it("orders child after parent despite arrival order", () => {
    const rows = spanTree([span("child", "root"), span("root", null)]);
    expect(rows.map(r => [r.span.span_id, r.depth])).toEqual([["root", 0], ["child", 1]]);
  });
  it("renders missing parents and cycles once", () => {
    const rows = spanTree([span("a", "b"), span("b", "a"), span("c", "missing")]);
    expect(rows).toHaveLength(3);
    expect(new Set(rows.map(r => r.span.span_id)).size).toBe(3);
    expect(rows.every(r => r.detached)).toBe(true);
  });
});
