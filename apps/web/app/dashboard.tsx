"use client";

import { useEffect, useState } from "react";
import { coverage, money, spanTree, formatCount, callLabel, formatStatus } from "../lib/telemetry";
import type { Detail, Overview, Project, TracePage } from "../lib/telemetry";

async function read<T>(token: string, params: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/dashboard?" + new URLSearchParams(params), {
    headers: { Authorization: "Bearer " + token }, cache: "no-store", signal,
  });
  if (!response.ok) throw new Error("Request failed (" + response.status + ")");
  return response.json() as Promise<T>;
}

export default function Dashboard() {
  const [draft, setDraft] = useState("");
  const [token, setToken] = useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState("");
  const [days, setDays] = useState("7");
  const [refresh, setRefresh] = useState(0);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [page, setPage] = useState<TracePage | null>(null);
  const [cursor, setCursor] = useState("");
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    setBusy(true); setError("");
    read<Project[]>(token, { view: "projects" }, controller.signal).then(rows => {
      if (controller.signal.aborted) return;
      setProjects(rows); setProject(rows[0]?.id ?? "");
    }).catch(e => { if (!controller.signal.aborted) setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    if (!token || !project) return;
    const controller = new AbortController();
    const end = new Date();
    const start = new Date(end.getTime() - Number(days) * 86400000);
    setOverview(null); setPage(null); setError(""); setBusy(true);
    Promise.all([
      read<Overview>(token, { view: "overview", project_id: project,
        start: start.toISOString(), end: end.toISOString() }, controller.signal),
      read<TracePage>(token, { view: "traces", project_id: project, cursor }, controller.signal),
    ]).then(([o, p]) => {
      if (!controller.signal.aborted) { setOverview(o); setPage(p); }
    }).catch(e => { if (!controller.signal.aborted) setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [token, project, days, cursor, refresh]);

  useEffect(() => {
    if (!selected || !project || !token) return;
    const controller = new AbortController();
    setDetail(null);
    read<Detail>(token, { view: "detail", project_id: project, trace_id: selected },
      controller.signal).then(d => { if (!controller.signal.aborted) setDetail(d); })
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [selected, project, token, refresh]);

  function resetSelection() { setCursor(""); setSelected(""); setDetail(null); }
  function logout() {
    setToken(""); setDraft(""); setProjects([]); setProject(""); setOverview(null);
    resetSelection(); setPage(null); setError(""); setBusy(false);
  }
  return <section className="workspace">
    {!token ? <div className="panel login">
      <h2>Connect your workspace</h2>
      <p>Use your local administrator token. It stays in memory for this tab only.</p>
      <form onSubmit={e => { e.preventDefault(); setToken(draft.trim()); setDraft(""); }}>
        <label htmlFor="admin">Administrator token</label>
        <input id="admin" type="password" autoComplete="off" value={draft}
          onChange={e => setDraft(e.target.value)} required />
        <button type="submit">Connect</button>
      </form>
    </div> : <>
      <div className="toolbar">
        <label>Project<select value={project} onChange={e => {
          setOverview(null); setPage(null); resetSelection(); setProject(e.target.value);
        }}>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>Overview window<select value={days} onChange={e => {
          setOverview(null); setSelected(""); setDetail(null); setDays(e.target.value);
        }}><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
          <option value="90">Last 90 days</option></select></label>
        <button onClick={() => { setCursor(""); setRefresh(v => v + 1); }}>Refresh</button>
        <button className="secondary" onClick={logout}>Disconnect</button>
      </div>
      {busy && <p role="status">Loading workspace…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {!busy && !error && !projects.length && <p>No projects. Create one in the API first.</p>}
      {overview && <>
        <div className="kpis">
          <article><small>Traces in window</small><strong>{formatCount(overview.trace_count)}</strong></article>
          <article><small>LLM executions</small><strong>{formatCount(overview.llm_calls)}</strong></article>
          <article><small>Known estimated spend</small><strong className="money-value">{money(overview.known_cost_usd)}</strong>
            <small>{formatCount(overview.unknown_cost_calls)} {callLabel(overview.unknown_cost_calls)} with unknown cost</small></article>
          <article><small>Cost coverage</small><strong>{coverage(overview.priced_calls, overview.llm_calls)}</strong>
            <small>{formatCount(overview.priced_calls)} of {formatCount(overview.llm_calls)} {callLabel(overview.llm_calls)} priced</small></article>
        </div>
        <div className="panel"><h2>Token usage</h2><div className="kpis">
          {([
            ["Input", overview.known_input_tokens, overview.input_count_coverage],
            ["Output", overview.known_output_tokens, overview.output_count_coverage],
            ["Cached subset", overview.known_cached_tokens, overview.cached_count_coverage],
          ] as const).map(([name, value, known]) => <article key={name}><small>{name}</small>
            <strong>{formatCount(value)}</strong><small>{coverage(known, overview.llm_calls)} count coverage</small>
          </article>)}
        </div></div>
        <div className="panel"><h2>Daily known spend · UTC</h2>
          {!overview.daily.length && <p>No LLM events in this window.</p>}
          {overview.daily.map(d => <div className="daily" key={d.day}>
            <span>{d.day.slice(0, 10)}</span><div className="bar" title="Share of priced calls">
              <i style={{ width: d.llm_calls ? 100*d.priced_calls/d.llm_calls + "%" : "0%" }} /></div>
            <span>{money(d.known_cost_usd)}</span><small>{coverage(d.priced_calls,d.llm_calls)} priced</small>
          </div>)}
          <small>Bars indicate cost coverage, not spend magnitude.</small>
        </div>
        <div className="panel"><h2>Model breakdown</h2><div className="table-scroll"><table>
          <thead><tr><th>Provider / model</th><th>Calls</th><th>Known spend</th><th>Coverage</th></tr></thead>
          <tbody>{overview.models.map(m => <tr key={JSON.stringify([m.provider,m.model])}>
            <td>{m.provider ?? "Unknown"} / {m.model ?? "Unknown"}</td><td>{formatCount(m.llm_calls)}</td>
            <td>{money(m.known_cost_usd)}</td><td>{coverage(m.priced_calls,m.llm_calls)}</td>
          </tr>)}</tbody></table></div><small>Up to 100 model groups, ordered by calls.</small></div>
      </>}
      {page && <div className="panel"><h2>Recent traces</h2><small>All dates · select a trace to inspect spans</small>
        {!page.items.length && <p>No traces on this page.</p>}
        <div className="table-scroll"><table><thead><tr><th>Workflow / trace</th><th>Started</th><th>Status</th></tr></thead>
          <tbody>{page.items.map(t => <tr key={t.trace_id}><td><button className="trace-link"
            aria-pressed={selected === t.trace_id} onClick={() => { if (selected !== t.trace_id) { setDetail(null); setSelected(t.trace_id); } }}>
            {t.workflow ?? t.trace_id}</button><small className="id">{t.trace_id}</small></td>
            <td>{t.started_at ? new Date(t.started_at).toLocaleString() : "Unknown"}</td>
            <td>{formatStatus(t.status)}</td></tr>)}</tbody></table></div>
        <div className="actions"><button disabled={!cursor} onClick={resetSelection}>First page</button>
          <button disabled={!page.next_cursor} onClick={() => {
            setSelected(""); setDetail(null); setCursor(page.next_cursor ?? "");
          }}>Next page</button></div>
      </div>}
      {detail && <div className="panel"><h2>Trace detail</h2><p className="id">{detail.trace_id}</p>
        <p>Known spend: {money(detail.known_cost_usd)} · {coverage(detail.priced_calls,detail.llm_calls)} priced</p>
        {detail.spans_truncated && <p role="status">Showing first 500 spans by ID.</p>}
        <div className="span-tree">{spanTree(detail.spans).map(({span,depth,detached}) =>
          <div className="span-row" key={span.span_id} style={{ paddingLeft: Math.min(depth,8)*14+12 }}>
            <div><strong>{span.name ?? span.span_id}</strong><small className="id">{span.span_id}</small>
              {detached && <small>Missing parent or cycle</small>}</div>
            <span>{formatStatus(span.status)}</span><span>{span.duration_ms === null ? "—" : formatCount(span.duration_ms)+" ms"}</span>
          </div>)}</div>
      </div>}
    </>}
  </section>;
}
