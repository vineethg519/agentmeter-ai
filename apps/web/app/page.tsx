import { checkReadiness } from "../lib/health";

export const dynamic = "force-dynamic";

export default async function Home() {
  const status = await checkReadiness(process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000");
  return (
    <main>
      <header><span className="brand">AgentMeter</span><span className="tag">LOCAL FOUNDATION</span></header>
      <section>
        <p className="eyebrow">AI ENGINEERING WORKSPACE</p>
        <h1>Observe. Evaluate.<br />Optimize.</h1>
        <p className="intro">A self-hosted platform for understanding AI agent cost, quality and performance.</p>
        <article>
          <h2>System readiness</h2>
          <p role="status"><span className={status === "ready" ? "dot ready" : "dot"} />{status === "ready" ? "API and database ready" : "API or database unavailable"}</p>
          <p>Foundation only. Telemetry, traces and evaluations are not implemented yet.</p>
        </article>
      </section>
    </main>
  );
}
