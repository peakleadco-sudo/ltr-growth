import Link from "next/link";
import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { Badge, ErrorBox, Empty, PageHeader, Skeleton, fmtTime, num, pct, statusTone, teamCode } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type SP = Promise<{ sport?: string; kind?: string; page?: string }>;
const PER = 100;

export default function Page({ searchParams }: { searchParams: SP }) {
  return (
    <Suspense fallback={<Skeleton rows={12} />}>
      <View searchParams={searchParams} />
    </Suspense>
  );
}

async function View({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const sport = (sp.sport ?? "NFL").toUpperCase();
  const kind = sp.kind === "backtest" ? "backtest" : "live";
  const page = Math.max(0, Number(sp.page ?? 0));
  const r = await tryEngine<any>(`/predictions?sport=${sport}&kind=${kind}&limit=${PER}&offset=${page * PER}`);
  const link = (o: Record<string, string | number>) => `/history?${new URLSearchParams({ sport, kind, page: String(page), ...Object.fromEntries(Object.entries(o).map(([k, v]) => [k, String(v)])) })}`;
  return (
    <>
      <PageHeader title="Prediction History" subtitle="Every stored forecast and its outcome. Incorrect predictions are never removed.">
        <div className="flex gap-2">
          {["NFL", "NBA"].map((s) => <Link key={s} href={link({ sport: s, page: 0 })} className="btn-ghost" style={{ background: s === sport ? "var(--surface-2)" : undefined }}>{s}</Link>)}
          {["live", "backtest"].map((k) => <Link key={k} href={link({ kind: k, page: 0 })} className="btn-ghost" style={{ background: k === kind ? "var(--surface-2)" : undefined }}>{k === "live" ? "Live (pre-event)" : "Backtest"}</Link>)}
        </div>
      </PageHeader>
      {r.error ? <ErrorBox error={r.error} /> : (
        <div className="card">
          <p className="muted mb-2 text-xs">{r.data.note} {r.data.total} rows.</p>
          {!r.data.items.length ? <Empty>No {kind} predictions stored for {sport} yet.</Empty> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>Event date</th><th>Matchup</th><th>Status</th><th>Forecast</th><th>Proj.</th><th>Result</th><th>Brier</th><th>Margin err.</th><th>Confidence</th><th>Model</th></tr></thead>
                <tbody>
                  {r.data.items.map((p: any) => (
                    <tr key={p.id}>
                      <td className="num whitespace-nowrap">{kind === "live" ? fmtTime(p.event_start_utc) : String(p.game_date).slice(0, 10)}</td>
                      <td><Link href={`/games/${encodeURIComponent(p.game_id)}`} className="hover:underline">{teamCode(p.away_team_id)} @ {teamCode(p.home_team_id)}</Link>
                        {kind === "live" && <div className="muted text-xs">{p.stage} · {fmtTime(p.created_at)}</div>}</td>
                      <td><Badge tone={statusTone(p.status)}>{p.status === "insufficient_data" ? "insufficient data" : p.status}</Badge></td>
                      <td className="num">{p.prob_home_win != null ? `${teamCode(p.projected_winner_team_id)} ${pct(Math.max(p.prob_home_win, 1 - p.prob_home_win))}` : "—"}</td>
                      <td className="num">{p.proj_home_score != null ? `${num(p.proj_away_score, 0)}–${num(p.proj_home_score, 0)}` : "—"}</td>
                      <td className="num">{p.home_score != null ? <>{p.away_score}–{p.home_score} {p.correct_winner === null ? <Badge>tie</Badge> : <Badge tone={p.correct_winner ? "good" : "bad"}>{p.correct_winner ? "✓" : "✗"}</Badge>}</> : <span className="muted">pending</span>}</td>
                      <td className="num">{num(p.brier, 3)}</td>
                      <td className="num">{num(p.margin_error)}</td>
                      <td className="text-xs">{p.confidence_label ?? "—"}</td>
                      <td className="muted text-xs">{p.model_version_id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="mt-3 flex gap-2">
            {page > 0 && <Link className="btn-ghost" href={link({ page: page - 1 })}>← Newer</Link>}
            {(page + 1) * PER < r.data.total && <Link className="btn-ghost" href={link({ page: page + 1 })}>Older →</Link>}
          </div>
        </div>
      )}
    </>
  );
}
