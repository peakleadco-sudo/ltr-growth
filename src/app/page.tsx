import Link from "next/link";
import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { Badge, ErrorBox, Empty, PageHeader, Skeleton, SportTabs, ago, fmtTime, pct, statusTone, teamCode } from "@/components/ui";
import { RunForecastButton } from "@/components/actions";

type Game = {
  id: string; start_time_utc: string; home_team_id: string; away_team_id: string; venue_name?: string; week?: number;
  prediction_id?: string; status?: string; prob_home_win?: number; proj_home_score?: number; proj_away_score?: number;
  research_confidence?: number; confidence_label?: string; created_at?: string; stage?: string;
};
type Overview = {
  sport: string; upcoming: Game[];
  injuries: { team_id: string; player_name: string; position: string; report_status: string; injury: string; week: number; source_updated_at?: string }[];
  freshness: { id: string; status: string; last_success_at?: string }[];
};
type SportRow = { id: string; name: string; active: boolean; live_forecasting: boolean; activation_reason?: string; live_reason?: string };

export default function Page({ searchParams }: { searchParams: Promise<{ sport?: string }> }) {
  return (
    <>
      <Suspense fallback={<Skeleton rows={8} />}>
        <Overview searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Overview({ searchParams }: { searchParams: Promise<{ sport?: string }> }) {
  const sport = ((await searchParams).sport ?? "NFL").toUpperCase();
  const [ov, sp] = await Promise.all([tryEngine<Overview>(`/overview?sport=${sport}`), tryEngine<SportRow[]>("/sports")]);
  const sportRow = sp.data?.find((s) => s.id === sport);
  return (
    <>
      <PageHeader title="Daily Overview" subtitle="Upcoming events with the latest stored forecast, injuries and data freshness.">
        <SportTabs current={sport} base="/" />
      </PageHeader>
      {sportRow && !sportRow.live_forecasting && (
        <div className="card mb-4" style={{ borderColor: "var(--warn)" }}>
          <p className="text-sm font-medium" style={{ color: "var(--warn)" }}>Live forecasting not operational for {sport}</p>
          <p className="muted mt-1 text-sm">{sportRow.live_reason ?? sportRow.activation_reason ?? "Sport not activated."}</p>
        </div>
      )}
      {ov.error ? <ErrorBox error={ov.error} /> : (
        <div className="grid gap-4 xl:grid-cols-3">
          <div className="card xl:col-span-2">
            <h2 className="h2">Upcoming (next 7 days)</h2>
            {!ov.data!.upcoming.length ? <Empty>No scheduled {sport} events in the next 7 days in the stored schedule.</Empty> : (
              <div className="overflow-x-auto">
                <table className="table">
                  <thead><tr><th>Kickoff / tip</th><th>Matchup</th><th>Forecast</th><th>Proj. score</th><th>Confidence</th><th /></tr></thead>
                  <tbody>
                    {ov.data!.upcoming.map((g) => (
                      <tr key={g.id}>
                        <td className="num whitespace-nowrap">{fmtTime(g.start_time_utc)}</td>
                        <td><Link href={`/games/${encodeURIComponent(g.id)}`} className="font-medium hover:underline">{teamCode(g.away_team_id)} @ {teamCode(g.home_team_id)}</Link>
                          <div className="muted text-xs">{g.venue_name}</div></td>
                        <td className="num">
                          {g.status === "published" ? (
                            <>{(g.prob_home_win ?? 0) >= 0.5 ? teamCode(g.home_team_id) : teamCode(g.away_team_id)}{" "}
                              {pct(Math.max(g.prob_home_win ?? 0, 1 - (g.prob_home_win ?? 0)))}
                              <div className="muted text-xs">{g.stage} · {ago(g.created_at)}</div></>
                          ) : g.status ? <Badge tone="bad">Insufficient verified data</Badge> : <span className="muted">not yet run</span>}
                        </td>
                        <td className="num">{g.status === "published" ? `${g.proj_away_score?.toFixed(1)} – ${g.proj_home_score?.toFixed(1)}` : "—"}</td>
                        <td>{g.confidence_label ? <span className="text-xs">{g.research_confidence?.toFixed(0)} · {g.confidence_label}</span> : "—"}</td>
                        <td><RunForecastButton gameId={g.id} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <div className="space-y-4">
            <div className="card">
              <h2 className="h2">Data freshness</h2>
              <table className="table">
                <tbody>
                  {ov.data!.freshness.map((f) => (
                    <tr key={f.id}><td>{f.id}</td><td><Badge tone={statusTone(f.status)}>{f.status}</Badge></td><td className="muted text-xs">{ago(f.last_success_at)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="card">
              <h2 className="h2">Official injury report {ov.data!.injuries[0] ? `(week ${ov.data!.injuries[0].week})` : ""}</h2>
              {!ov.data!.injuries.length ? <Empty>No official injury report stored for {sport}.</Empty> : (
                <div className="max-h-96 overflow-y-auto">
                  <table className="table">
                    <tbody>
                      {ov.data!.injuries.filter((i) => ["Out", "Doubtful", "Questionable"].includes(i.report_status)).slice(0, 120).map((i, k) => (
                        <tr key={k}><td className="whitespace-nowrap">{teamCode(i.team_id)}</td><td>{i.player_name} <span className="muted text-xs">{i.position}</span></td>
                          <td><Badge tone={i.report_status === "Questionable" ? "warn" : "bad"}>{i.report_status}</Badge></td><td className="muted text-xs">{i.injury}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="muted mt-2 text-xs">Source: official NFL injury report (via nflverse). Confirmed statuses only; no rumors.</p>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
