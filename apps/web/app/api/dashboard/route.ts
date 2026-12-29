import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const token = request.headers.get("authorization") ?? "";
  const params = request.nextUrl.searchParams;
  const view = params.get("view");
  const paths: Record<string, string> = {
    projects: "/api/v1/projects", overview: "/api/v1/analytics/overview",
    traces: "/api/v1/traces", detail: "/api/v1/traces/",
  };
  if (!/^Bearer am_admin_[A-Za-z0-9_-]{43}$/.test(token)) {
    return NextResponse.json({ detail: "Admin token required" }, { status: 401 });
  }
  if (!view || !Object.hasOwn(paths, view)) {
    return NextResponse.json({ detail: "Invalid view" }, { status: 400 });
  }
  const trace = params.get("trace_id") ?? "";
  if (view === "detail" && (!/^[A-Za-z0-9_.:-]{1,128}$/.test(trace) || trace === "." || trace === "..")) {
    return NextResponse.json({ detail: "Invalid trace ID" }, { status: 400 });
  }
  const query = new URLSearchParams();
  for (const key of ["project_id", "start", "end", "cursor", "limit"]) {
    const value = params.get(key);
    if (value !== null) query.set(key, value);
  }
  try {
    const base = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";
    const path = paths[view] + (view === "detail" ? encodeURIComponent(trace) : "");
    const upstream = await fetch(base.replace(/\/$/, "") + path + "?" + query.toString(), {
      headers: { Authorization: token }, cache: "no-store",
      redirect: "error", signal: AbortSignal.timeout(10000),
    });
    return NextResponse.json(await upstream.json(), {
      status: upstream.status, headers: { "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ detail: "Backend unavailable" }, {
      status: 503, headers: { "Cache-Control": "no-store" },
    });
  }
}
