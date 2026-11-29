import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { RollbackButton } from "@/components/actions";
import { Badge, ErrorBox, Empty, PageHeader, Skeleton, fmtTime, statusTone } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
export default function Page() {
  return (
    <>
      <PageHeader title="Models" subtitle="Version history with champion / challenger status. Any retired version can be re-activated (rollback)." />
      <Suspense fallback={<Skeleton rows={8} />}>
        <View />
      </Suspense>
    </>
  );
}

async function View() {
  const [m, sp] = await Promise.all([tryEngine<any[]>("/models"), tryEngine<any[]>("/sports")]);
  if (m.error) return <ErrorBox error={m.error} />;
  return (
    <div className="space-y-4">
      <div className="card overflow-x-auto">
        <h2 className="h2">Sports</h2>
        <table className="table"><thead><tr><th>Sport</th><th>Validated</th><th>Live forecasting</th><th>Reason</th></tr></thead><tbody>
          {(sp.data ?? []).map((s: any) => <tr key={s.id}><td>{s.name}</td><td><Badge tone={s.active ? "good" : "muted"}>{s.active ? "yes" : "no"}</Badge></td>
            <td><Badge tone={s.live_forecasting ? "good" : "muted"}>{s.live_forecasting ? "operational" : "not operational"}</Badge></td><td className="muted text-xs">{s.live_reason ?? s.activation_reason}</td></tr>)}
        </tbody></table>
      </div>
      <div className="card overflow-x-auto">
        <h2 className="h2">Model versions</h2>
        {!m.data!.length ? <Empty>No models deployed yet. Run the backtest, then `sportsintel deploy NFL`.</Empty> : (
          <table className="table"><thead><tr><th>Version</th><th>Sport</th><th>Target</th><th>Model</th><th>Status</th><th>Trained on</th><th>Created</th><th>Artifact SHA-256</th><th /></tr></thead><tbody>
            {m.data!.map((v: any) => <tr key={v.id}><td className="text-xs">{v.id}</td><td>{v.sport}</td><td>{v.target}</td><td>{v.model_type}</td>
              <td><Badge tone={statusTone(v.status)}>{v.status}</Badge></td><td className="num text-xs">{v.train_seasons?.join("–")}</td><td className="num text-xs">{fmtTime(v.created_at)}</td>
              <td className="muted text-xs">{v.artifact_sha256?.slice(0, 12)}…</td><td>{v.status !== "champion" && <RollbackButton versionId={v.id} />}</td></tr>)}
          </tbody></table>
        )}
      </div>
    </div>
  );
}
