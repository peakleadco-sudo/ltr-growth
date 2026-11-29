import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { JobButton, TestIntegrationsButton } from "@/components/actions";
import { Badge, ErrorBox, PageHeader, Skeleton, ago, fmtTime, num, statusTone } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function Page() {
  return (
    <>
      <PageHeader title="Integrations" subtitle="A provider is shown as operational only after a live connection test succeeds.">
        <TestIntegrationsButton />
      </PageHeader>
      <Suspense fallback={<Skeleton rows={10} />}>
        <View />
      </Suspense>
    </>
  );
}

async function View() {
  const [i, jobs, health] = await Promise.all([tryEngine<any>("/integrations"), tryEngine<any[]>("/jobs?limit=30"), tryEngine<any>("/health")]);
  if (i.error) return <ErrorBox error={i.error} />;
  return (
    <div className="space-y-4">
      <div className="card">
        <p className="text-sm">Engine: <Badge tone={health.data?.status === "ok" ? "good" : "bad"}>{health.data?.status ?? "unreachable"}</Badge> · database {health.data?.database ? "connected" : "unavailable"} · v{health.data?.version}</p>
        {i.data.missing_integrations.length > 0 && <p className="mt-2 text-sm" style={{ color: "var(--warn)" }}>Not configured: {i.data.missing_integrations.join(", ")}. See docs/SETUP_API_KEYS.md for step-by-step instructions.</p>}
      </div>
      <div className="card overflow-x-auto">
        <table className="table">
          <thead><tr><th>Provider</th><th>Status</th><th>Last success</th><th>Last test</th><th>Calls 24h</th><th>Errors 24h</th><th>Latency</th><th>Rate limit left</th><th>Coverage</th></tr></thead>
          <tbody>
            {i.data.providers.map((p: any) => (
              <tr key={p.id}>
                <td><div className="font-medium">{p.name}</div><div className="muted max-w-xs text-xs">{p.purpose}</div>
                  {p.last_error && p.status !== "operational" && <div className="mt-1 max-w-xs text-xs" style={{ color: "var(--bad)" }}>{String(p.last_error).slice(0, 200)}</div>}</td>
                <td><Badge tone={statusTone(p.status)}>{p.status.replace("_", " ")}</Badge>{p.requires_key && <div className="muted mt-1 text-xs">key {p.configured ? "set" : "missing"}</div>}</td>
                <td className="text-xs">{ago(p.last_success_at)}</td>
                <td className="text-xs">{p.last_test_at ? fmtTime(p.last_test_at) : "never"}</td>
                <td className="num">{p.calls_24h}</td>
                <td className="num">{p.errors_24h}</td>
                <td className="num">{p.avg_latency_ms ? `${num(p.avg_latency_ms, 0)} ms` : "—"}</td>
                <td className="num">{p.rate_limit_remaining ?? "—"}</td>
                <td className="muted text-xs">{p.coverage ? JSON.stringify(p.coverage) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted mt-2 text-xs">{i.data.official_sources_note}</p>
      </div>
      <div className="card">
        <h2 className="h2">Automation</h2>
        <p className="muted mb-2 text-xs">Normally triggered on schedule by n8n (or the built-in scheduler). Manual runs are recorded the same way.</p>
        <div className="flex flex-wrap gap-2">
          <JobButton name="refresh_data" sport="NFL" label="Refresh NFL data" />
          <JobButton name="morning" sport="NFL" label="Morning run (forecast next 7 days)" />
          <JobButton name="post_event" sport="NFL" label="Collect results" />
          <JobButton name="weekly_report" sport="NFL" label="Weekly report" />
        </div>
        <div className="mt-3 overflow-x-auto"><table className="table"><thead><tr><th>Job</th><th>Status</th><th>Started</th><th>Finished</th><th>Error</th></tr></thead><tbody>
          {(jobs.data ?? []).map((j: any) => <tr key={j.id}><td>{j.job}</td><td><Badge tone={statusTone(j.status)}>{j.status}</Badge></td><td className="num text-xs">{fmtTime(j.started_at)}</td><td className="num text-xs">{fmtTime(j.finished_at)}</td><td className="text-xs" style={{ color: "var(--bad)" }}>{j.error?.slice(0, 160)}</td></tr>)}
        </tbody></table></div>
      </div>
    </div>
  );
}
