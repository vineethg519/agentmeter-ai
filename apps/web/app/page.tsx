import { checkReadiness } from "../lib/health";
import Dashboard from "./dashboard";

export const dynamic = "force-dynamic";

export default async function Home() {
  const status = await checkReadiness(process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000");
  return <main>
    <header><span className="brand">AgentMeter<span className="accent"> / </span>Workspace</span>
      <span className="tag"><span className={status === "ready" ? "dot ready" : "dot"} />
        {status === "ready" ? "API and database ready" : "API or database unavailable"}</span></header>
    <div className="hero"><p className="eyebrow">LOCAL AI OBSERVABILITY</p>
      <h1>Agent performance</h1><p className="intro">Inspect traces, token consumption and estimated costs from your own applications.</p></div>
    <Dashboard />
  </main>;
}
