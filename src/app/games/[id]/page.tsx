import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { RunForecastButton } from "@/components/actions";
import { DistributionBars, ProbBar } from "@/components/charts";
import { Badge, ErrorBox, Empty, PageHeader, Skeleton, ago, fmtTime, num, pct, signed, statusTone, teamCode } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type GameResp = { id: string; home_team_id: string; away_team_id: string; start_time_utc: string; status: string;
  home_score?: number; away_score?: number; venue_name?: string; predictions: { id: string; created_at: string; stage: string; status: string; prob_home_win?: number; kind: string }[] };

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<Skeleton rows={10} />}>
      <GameView params={params} />
    </Suspense>
  );
}

async function GameView({ params }: { params: Promise<{ id: string }> }) {
  const id = decodeURIComponent((await params).id);
  const g = await tryEngine<GameResp>(`/games/${encodeURIComponent(id)}`);
  if (g.error) return <ErrorBox error={g.error} />;
  const game = g.data!;
  const live = game.predictions.filter((p) => p.kind === "live");
  const latest = live[live.length - 1];
  const pr = latest ? await tryEngine<any>(`/predictions/${latest.id}`) : null;
  const fc = pr?.data?.payload;
  return (
    <>
      <PageHeader title={`${teamCode(game.away_team_id)} @ ${teamCode(game.home_team_id)}`}
        subtitle={<>{fmtTime(game.start_time_utc)} · {game.venue_name ?? ""} · {game.status === "final" ? `Final ${game.away_score}–${game.home_score}` : "scheduled"}</>}>
        {game.status === "scheduled" && <RunForecastButton gameId={id} label="Run new forecast" />}
      </PageHeader>
      {!fc ? <div className="card"><Empty>No stored forecast for this event yet.</Empty></div> :
        fc.status !== "published" ? <Insufficient fc={fc} /> : <Forecast fc={fc} result={pr?.data?.result} />}
      {live.length > 1 && (
        <div className="card mt-4">
          <h2 className="h2">Forecast history for this event (all stored, never edited)</h2>
          <table className="table"><thead><tr><th>Created</th><th>Stage</th><th>Status</th><th>P(home)</th></tr></thead>
            <tbody>{live.map((p) => <tr key={p.id}><td className="num">{fmtTime(p.created_at)}</td><td>{p.stage}</td><td><Badge tone={statusTone(p.status)}>{p.status}</Badge></td><td className="num">{pct(p.prob_home_win)}</td></tr>)}</tbody></table>
        </div>
      )}
    </>
  );
}

function Insufficient({ fc }: { fc: any }) {
  return (
    <div className="card" style={{ borderColor: "var(--bad)" }}>
      <p className="text-lg font-semibold" style={{ color: "var(--bad)" }}>INSUFFICIENT VERIFIED DATA</p>
      <p className="muted mt-1 text-sm">No forecast was published. Reasons found by the verification agent:</p>
      <ul className="mt-2 list-disc pl-5 text-sm">{(fc.reasons ?? []).map((r: string, i: number) => <li key={i}>{r}</li>)}</ul>
      <p className="muted mt-2 text-xs">Checked {fmtTime(fc.prediction_timestamp)}</p>
    </div>
  );
}

function Forecast({ fc, result }: { fc: any; result: any }) {
  const p = fc.probabilities, s = fc.projected_score, conf = fc.research_confidence;
  const H = teamCode(fc.home_team_id), A = teamCode(fc.away_team_id);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card lg:col-span-2">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="muted text-xs">{fc.sport} · {fc.stage} forecast · {fmtTime(fc.prediction_timestamp)}</div>
              <div className="mt-1 text-lg font-semibold">Projected winner: {teamCode(fc.projected_winner.team_id)} ({pct(fc.projected_winner.probability)})</div>
            </div>
            {result && <Badge tone={result.correct_winner ? "good" : "bad"}>Final {result.away_score}–{result.home_score} · {result.correct_winner ? "correct" : "incorrect"}</Badge>}
          </div>
          <div className="mt-4"><ProbBar home={p.home_win} away={p.away_win} tie={p.tie} homeLabel={H} awayLabel={A} /></div>
          <p className="muted mt-2 text-xs">{p.source}. Monte Carlo cross-check: P({H}) = {pct(p.simulation_home_win)}.</p>
          <p className="mt-4 text-sm leading-6">{fc.explanation_llm ?? fc.explanation}</p>
          {fc.explanation_llm && <p className="muted mt-1 text-xs">Narrative written by an LLM from the computed figures only (numeric grounding check passed).</p>}
        </div>
        <div className="card">
          <div className="muted text-xs">Research confidence (evidence quality, not win chance)</div>
          <div className="num mt-1 text-3xl font-semibold">{conf.score ?? "—"}</div>
          <div className="text-sm">{conf.label}</div>
          <table className="table mt-3"><tbody>
            {Object.entries(conf.components ?? {}).map(([k, v]) => <tr key={k}><td className="text-xs">{k.replaceAll("_", " ")}</td><td className="num text-right text-xs">{v === null ? "n/a" : pct(v as number, 0)}</td></tr>)}
          </tbody></table>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="h2">Projected score</h2>
          <table className="table"><thead><tr><th /><th>{A}</th><th>{H}</th></tr></thead><tbody>
            <tr><td>Mean</td><td className="num">{num(s.mean.away)}</td><td className="num">{num(s.mean.home)}</td></tr>
            <tr><td>Median</td><td className="num">{num(s.median.away, 0)}</td><td className="num">{num(s.median.home, 0)}</td></tr>
            <tr><td>80% interval</td><td className="num">{s.away_interval_80.map((x: number) => x.toFixed(0)).join("–")}</td><td className="num">{s.home_interval_80.map((x: number) => x.toFixed(0)).join("–")}</td></tr>
          </tbody></table>
          <p className="mt-2 text-sm">Margin ({H}) {signed(s.margin)} · 80% {s.margin_interval_80.map((x: number) => signed(x, 0)).join(" to ")} · 95% {s.margin_interval_95.map((x: number) => signed(x, 0)).join(" to ")}</p>
          <p className="text-sm">Total {num(s.total)} · 80% {s.total_interval_80.map((x: number) => x.toFixed(0)).join("–")}</p>
          <div className="mt-3"><DistributionBars data={(fc.simulation.margin_distribution ?? []).map((d: any) => ({ x: d.margin, p: d.p }))} xLabel={`${H} margin`} /></div>
          <p className="muted text-xs">{fc.simulation.n_simulations.toLocaleString()} simulations · MC standard error {num(fc.simulation.mc_standard_error.p_home_win, 4)} (precision of the simulation, not model accuracy). Blue = {H} wins, orange = {A} wins.</p>
        </div>
        <div className="card">
          <h2 className="h2">Key statistical advantages</h2>
          <p className="muted mb-2 text-xs">Contribution in points of the validated ridge margin model (feature weights learned from history).</p>
          <table className="table"><tbody>
            {fc.key_statistical_advantages.map((a: any) => <tr key={a.feature}><td>{a.feature}</td><td>{teamCode(a.favors)}</td><td className="num text-right">{signed(a.contribution_pts)} pts</td></tr>)}
          </tbody></table>
          <h2 className="h2 mt-4">Model agreement</h2>
          <p className="text-sm">SD across {fc.model_agreement.n_models} models: {num(fc.model_agreement.prob_sd, 3)} · range {fc.model_agreement.prob_range.map((x: number) => pct(x)).join(" – ")}</p>
          <p className="muted text-xs">{fc.model_agreement.independence_note}</p>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="h2">Injuries & availability</h2>
          {fc.injuries.official_report_published ? (
            <>
              <p className="muted mb-2 text-xs">Official week {fc.injuries.report_week} report{fc.injuries.report_last_modified ? `, updated ${ago(fc.injuries.report_last_modified)}` : ""}. Projected QBs: {A} {fc.injuries.away_projected_qb ?? "?"}, {H} {fc.injuries.home_projected_qb ?? "?"}.</p>
              <div className="max-h-64 overflow-y-auto"><table className="table"><tbody>
                {(fc.injuries.listed ?? []).filter((x: any) => x.report_status).map((x: any, i: number) => <tr key={i}><td>{teamCode(x.team_id)}</td><td>{x.player_name} <span className="muted text-xs">{x.position}</span></td><td><Badge tone={x.report_status === "Questionable" ? "warn" : "bad"}>{x.report_status}</Badge></td></tr>)}
              </tbody></table></div>
            </>
          ) : <Empty>No official injury report available.</Empty>}
          <p className="muted mt-2 text-xs">{fc.injuries.news_status ?? ""}</p>
        </div>
        <div className="card">
          <h2 className="h2">Potential risks</h2>
          {!fc.risks.length ? <Empty>No flags raised.</Empty> : (
            <ul className="space-y-1 text-sm">{fc.risks.map((r: any, i: number) => <li key={i}><Badge tone={r.severity === "warning" ? "warn" : "muted"}>{r.severity}</Badge> {r.message}</li>)}</ul>
          )}
          <h2 className="h2 mt-4">Data freshness & versions</h2>
          <table className="table"><tbody>
            {Object.entries(fc.data_freshness ?? {}).map(([k, v]) => <tr key={k}><td>{k}</td><td className="num text-right">{v === null ? "—" : `${(v as number).toFixed(1)} h old`}</td></tr>)}
            {Object.entries(fc.model_versions).map(([k, v]) => <tr key={k}><td>model · {k}</td><td className="text-right text-xs">{v as string}</td></tr>)}
          </tbody></table>
          {fc.weather && <p className="mt-2 text-sm">Kickoff forecast: {num(fc.weather.temperature_c)} °C, wind {num(fc.weather.wind_speed_kph)} km/h (Open-Meteo)</p>}
        </div>
      </div>

      {fc.projected_player_performance?.length > 0 && (
        <div className="card">
          <h2 className="h2">Projected player performance</h2>
          <p className="muted mb-2 text-xs">Historical validation: these projections are roughly as accurate as each player&apos;s season average (see Performance page); intervals are empirical 80% ranges.</p>
          <div className="overflow-x-auto"><table className="table"><thead><tr><th>Player</th><th>Team</th><th>Stat</th><th>Projection</th><th>80% range</th><th>Games used</th></tr></thead><tbody>
            {fc.projected_player_performance.map((x: any, i: number) => <tr key={i}><td>{x.name}</td><td>{teamCode(x.team_id)}</td><td>{x.stat.replaceAll("_", " ")}</td><td className="num">{num(x.projection)}</td><td className="num">{x.interval_80.map((v: number) => v.toFixed(0)).join("–")}</td><td className="num">{x.games_used}</td></tr>)}
          </tbody></table></div>
        </div>
      )}

      <details className="card">
        <summary className="cursor-pointer font-medium">Underlying data & methodology</summary>
        <div className="mt-3 space-y-4 text-sm">
          <div>
            <h3 className="font-medium">Probability by model (calibrated)</h3>
            <table className="table"><tbody>{Object.entries(fc.model_agreement.by_model).map(([k, v]) => <tr key={k}><td>{k}</td><td className="num text-right">{pct(v as number)}</td></tr>)}</tbody></table>
          </div>
          <div>
            <h3 className="font-medium">Matchup factors</h3>
            <pre className="mt-1 overflow-x-auto rounded p-2 text-xs" style={{ background: "var(--surface-2)" }}>{JSON.stringify(fc.matchup_factors, null, 2)}</pre>
          </div>
          <div>
            <h3 className="font-medium">Agent findings</h3>
            {Object.values(fc.agents).map((a: any) => (
              <details key={a.agent} className="mt-1">
                <summary className="cursor-pointer"><Badge tone={statusTone(a.status)}>{a.status}</Badge> {a.agent.replaceAll("_", " ")} — <span className="muted">{a.summary}</span></summary>
                <pre className="mt-1 max-h-80 overflow-auto rounded p-2 text-xs" style={{ background: "var(--surface-2)" }}>{JSON.stringify(a, null, 2)}</pre>
              </details>
            ))}
          </div>
          <div>
            <h3 className="font-medium">Sources</h3>
            <ul className="list-disc pl-5">{fc.sources.map((s: any, i: number) => <li key={i}>{s.source}{s.role ? ` — ${s.role}` : ""}{s.last_success_at ? `, refreshed ${ago(s.last_success_at)}` : ""}{s.source_updated_at ? `, updated ${ago(s.source_updated_at)}` : ""}</li>)}</ul>
          </div>
          <p className="muted text-xs">{fc.disclaimer}</p>
        </div>
      </details>
    </div>
  );
}
