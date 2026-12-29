import { describe, expect, it } from "vitest";
import { coverage, money, spanTree, formatCount, callLabel, formatStatus } from "./telemetry";
import type { Span } from "./telemetry";

const span = (id: string, parent: string | null): Span => ({
  span_id: id, parent_span_id: parent, name: null, status: null, duration_ms: null,
});
describe("telemetry presentation", () => {
  it("distinguishes zero and unknown", () => {
    expect(money(null)).toBe("Unknown");
    expect(money("0.000000000000")).toBe("$0.00");
    expect(coverage(0, 0)).toBe("N/A");
    expect(coverage(1, 2)).toBe("50.0%");
  });
  it("formats exact USD without floating point rounding", () => {
    expect(money("0.010500000000")).toBe("$0.0105");
    expect(money("12.300000000000")).toBe("$12.30");
    expect(money("1E-12")).toBe("$0.000000000001");
    expect(money("0E-12")).toBe("$0.00");
    expect(money("1.05E+3")).toBe("$1,050.00");
    expect(money("9007199254740993.123456789012")).toBe("$9,007,199,254,740,993.123456789012");
    expect(money("0.000000000001")).not.toBe("$0.00");
    expect(money("NaN")).toBe("Unknown");
  });
  it("groups token counts without integer precision loss", () => {
    expect(formatCount("4800")).toBe("4,800");
    expect(formatCount("9007199254740993")).toBe("9,007,199,254,740,993");
    expect(formatCount(0)).toBe("0");
    expect(formatCount(null)).toBe("Unknown");
  });
  it("formats labels and status consistently", () => {
    expect(callLabel(1)).toBe("call");
    expect(callLabel(0)).toBe("calls");
    expect(callLabel(2)).toBe("calls");
    expect(formatStatus("success")).toBe("Success");
    expect(formatStatus("cancelled")).toBe("Cancelled");
    expect(formatStatus("error")).toBe("Error");
    expect(formatStatus(null)).toBe("Incomplete");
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
