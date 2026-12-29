export type Metrics = {
  llm_calls: number; priced_calls: number; unknown_cost_calls: number;
  known_cost_usd: string | null; known_input_tokens: string | null;
  known_output_tokens: string | null; known_cached_tokens: string | null;
  input_count_coverage: number; output_count_coverage: number; cached_count_coverage: number;
};
export type Overview = Metrics & {
  trace_count: number; start: string; end: string;
  daily: (Metrics & { day: string })[];
  models: (Metrics & { provider: string | null; model: string | null })[];
};
export type Trace = {
  trace_id: string; workflow: string | null; task_id: string | null;
  started_at: string | null; ended_at: string | null; status: string | null;
};
export type Span = {
  span_id: string; parent_span_id: string | null; name: string | null;
  status: string | null; duration_ms: string | null;
};
export type Detail = Trace & Metrics & { spans: Span[]; spans_truncated: boolean };
export type Project = { id: string; name: string };
export type TracePage = { items: Trace[]; next_cursor: string | null };

export function coverage(known: number, total: number) {
  return total ? (100 * known / total).toFixed(1) + "%" : "N/A";
}
// Format decimal strings directly: never coerce money or bigint totals to Number.
function groupDigits(value: string) {
  return value.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function money(value: string | null) {
  if (value === null) return "Unknown";
  // Python Decimal may serialize tiny values as scientific notation (e.g. 1E-12).
  const match = /^(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(value);
  if (!match) return "Unknown";
  const exponent = Number(match[3] ?? "0");
  if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > 100) return "Unknown";
  const digits = match[1] + (match[2] ?? "");
  const point = match[1].length + exponent;
  const whole = (point <= 0 ? "0" : digits.slice(0, point).padEnd(point, "0"))
    .replace(/^0+(?=\d)/, "");
  const fraction = (point <= 0 ? "0".repeat(-point) + digits : digits.slice(point))
    .replace(/0+$/, "").padEnd(2, "0");
  return "$" + groupDigits(whole) + "." + fraction;
}

export function formatCount(value: string | number | null) {
  return value === null ? "Unknown" : groupDigits(String(value));
}

export function callLabel(count: number) {
  return count === 1 ? "call" : "calls";
}

export function formatStatus(value: string | null) {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : "Incomplete";
}
export function spanTree(spans: Span[]) {
  const ids = new Set(spans.map(s => s.span_id));
  const children = new Map<string, Span[]>();
  for (const span of spans) {
    if (span.parent_span_id && ids.has(span.parent_span_id)) {
      const list = children.get(span.parent_span_id) ?? [];
      list.push(span);
      children.set(span.parent_span_id, list);
    }
  }
  const seen = new Set<string>();
  const result: { span: Span; depth: number; detached: boolean }[] = [];
  function visit(span: Span, depth: number, detached: boolean) {
    if (seen.has(span.span_id)) return;
    seen.add(span.span_id);
    result.push({ span, depth, detached });
    for (const child of children.get(span.span_id) ?? []) visit(child, depth + 1, detached);
  }
  for (const span of spans) {
    if (!span.parent_span_id || !ids.has(span.parent_span_id)) {
      visit(span, 0, Boolean(span.parent_span_id));
    }
  }
  for (const span of spans) visit(span, 0, true);
  return result;
}
