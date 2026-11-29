"use client";

import { useState, useTransition } from "react";
import { runSimulation } from "@/app/actions";
import { DistributionBars, ProbBar } from "./charts";
import { num, pct, signed, teamCode } from "./ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Team = { id: string; name: string };

const LABELS: Record<string, string> = {
  home_rest_days: "Home rest days", away_rest_days: "Away rest days", home_inj_out: "Home players Out/Doubtful",
  away_inj_out: "Away players Out/Doubtful", home_inj_qb_out: "Home QB out (0/1)", away_inj_qb_out: "Away QB out (0/1)",
  home_inj_ol_out: "Home OL out", away_inj_ol_out: "Away OL out", home_qb_changed: "Home QB change (0/1)",
  away_qb_changed: "Away QB change (0/1)", wind_kph_outdoor: "Wind km/h (outdoor)", cold_outdoor: "Freezing (0/1)",
  home_travel_km: "Home travel km", away_travel_km: "Away travel km", neutral: "Neutral site (0/1)",
  home_b2b: "Home back-to-back (0/1)", away_b2b: "Away back-to-back (0/1)", home_miss_min_share: "Home missing rotation minutes (0–0.9)",
  away_miss_min_share: "Away missing rotation minutes (0–0.9)", home_miss_prod_share: "Home missing production (0–0.9)",
  away_miss_prod_share: "Away missing production (0–0.9)", home_star_out: "Home top player out (0/1)",
  away_star_out: "Away top player out (0/1)", home_games_last_7d: "Home games in last 7 days", away_games_last_7d: "Away games in last 7 days",
};

export function Simulator({ sport, teams, mode, overridable }: {
  sport: string; teams: Team[]; mode: "matchup" | "scenario"; overridable?: Record<string, { min: number; max: number }>;
}) {
  const [home, setHome] = useState(teams[0]?.id ?? "");
  const [away, setAway] = useState(teams[1]?.id ?? "");
  const [neutral, setNeutral] = useState(false);
  const [nSims, setNSims] = useState(20000);
  const [ov, setOv] = useState<Record<string, string>>({});
  const [res, setRes] = useState<any>(null);
  const [base, setBase] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [pending, start] = useTransition();

  const submit = () => start(async () => {
    setErr(null);
    const overrides: Record<string, number> = {};
    for (const [k, v] of Object.entries(ov)) if (v !== "") overrides[k] = Number(v);
    const r = await runSimulation({ sport, home, away, neutral, overrides, n_sims: nSims });
    if (!r.ok) { setErr(r.error ?? "failed"); return; }
    const d = r.data as any;
    if (d.status !== "ok") { setErr(d.reason ?? d.status); return; }
    if (mode === "scenario" && Object.keys(overrides).length) {
      const b = await runSimulation({ sport, home, away, neutral, n_sims: nSims });
      setBase(b.ok ? b.data : null);
    } else setBase(null);
    setRes(d);
  });

  return (
    <div className="space-y-4">
      <div className="card">
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="text-sm">Away team
            <select className="input mt-1 w-full" value={away} onChange={(e) => setAway(e.target.value)}>
              {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select></label>
          <label className="text-sm">Home team
            <select className="input mt-1 w-full" value={home} onChange={(e) => setHome(e.target.value)}>
              {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select></label>
          <label className="text-sm">Simulations
            <input className="input mt-1 w-full" type="number" min={1000} max={200000} step={1000} value={nSims}
              onChange={(e) => setNSims(Number(e.target.value))} /></label>
          <label className="mt-6 flex items-center gap-2 text-sm"><input type="checkbox" checked={neutral} onChange={(e) => setNeutral(e.target.checked)} /> Neutral site</label>
        </div>
        {mode === "scenario" && overridable && (
          <>
            <p className="muted mt-4 text-xs">Hypothetical inputs (leave blank to use the real point-in-time value). Values are clipped to realistic ranges.</p>
            <div className="mt-2 grid gap-2 sm:grid-cols-3 lg:grid-cols-4">
              {Object.entries(overridable).map(([k, r]) => (
                <label key={k} className="text-xs">{LABELS[k] ?? k}
                  <input className="input mt-1 w-full" type="number" step="any" min={r.min} max={r.max} placeholder={`${r.min}–${r.max}`}
                    value={ov[k] ?? ""} onChange={(e) => setOv({ ...ov, [k]: e.target.value })} /></label>
              ))}
            </div>
          </>
        )}
        <button className="btn mt-4" disabled={pending || home === away} onClick={submit}>
          {pending ? "Computing features, models and simulations… (≈20–40 s)" : mode === "matchup" ? "Compare teams" : "Run simulation"}
        </button>
        {home === away && <span className="muted ml-2 text-xs">Choose two different teams.</span>}
        {err && <p className="mt-2 text-sm" style={{ color: "var(--bad)" }}>{err}</p>}
      </div>
      {res && <Result res={res} base={base} />}
    </div>
  );
}

function Result({ res, base }: { res: any; base: any }) {
  const H = teamCode(res.home_team_id), A = teamCode(res.away_team_id), sim = res.simulation;
  const prof = res.team_profiles ?? {};
  return (
    <div className="space-y-4">
      <div className="card">
        <div className="muted text-xs">Virtual simulation · {res.as_of} · not stored as a prediction</div>
        <div className="mt-3"><ProbBar home={res.p_home_win} away={1 - res.p_home_win} homeLabel={H} awayLabel={A} /></div>
        <div className="mt-3 grid gap-3 text-sm sm:grid-cols-4">
          <div><div className="muted text-xs">Champion P({H})</div><div className="num font-semibold">{pct(res.p_home_win)}</div></div>
          <div><div className="muted text-xs">Simulated P({H})</div><div className="num font-semibold">{pct(sim.p_home_win)}</div></div>
          <div><div className="muted text-xs">Median score {A}–{H}</div><div className="num font-semibold">{num(sim.median_score.away, 0)}–{num(sim.median_score.home, 0)}</div></div>
          <div><div className="muted text-xs">Margin 80% interval</div><div className="num font-semibold">{sim.margin.interval_80.map((x: number) => signed(x, 0)).join(" to ")}</div></div>
        </div>
        {base && (
          <p className="mt-3 text-sm">Scenario effect vs. real inputs: P({H}) {pct(base.p_home_win)} → {pct(res.p_home_win)} ({signed(100 * (res.p_home_win - base.p_home_win))} pts); margin {signed(base.margin)} → {signed(res.margin)}.</p>
        )}
        {Object.keys(res.overrides_applied ?? {}).length > 0 && (
          <p className="muted mt-1 text-xs">Overrides: {Object.entries(res.overrides_applied).map(([k, v]) => `${k}=${v}`).join(", ")}.</p>
        )}
        {(res.assumptions ?? []).length > 0 && <p className="muted mt-1 text-xs">Assumptions: {res.assumptions.join("; ")}.</p>}
        <div className="mt-3"><DistributionBars data={sim.margin_distribution.map((d: any) => ({ x: d.margin, p: d.p }))} xLabel={`${H} margin`} /></div>
        <p className="muted text-xs">{sim.n_simulations.toLocaleString()} simulations · MC s.e. {num(sim.mc_standard_error.p_home_win, 4)}. {res.note}</p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="h2">Statistical comparison (pre-game, shrunk estimates)</h2>
          <div className="max-h-[28rem] overflow-y-auto"><table className="table"><thead><tr><th>Metric</th><th>{A}</th><th>{H}</th></tr></thead><tbody>
            {Object.entries(prof).map(([k, v]: any) => <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{num(v.away, 3)}</td><td className="num">{num(v.home, 3)}</td></tr>)}
            {res.ratings && <><tr><td>Elo</td><td className="num">{num(res.ratings.elo_away, 0)}</td><td className="num">{num(res.ratings.elo_home, 0)}</td></tr>
              <tr><td>State-space strength (pts)</td><td className="num">{num(res.ratings.kalman_away_pts)}</td><td className="num">{num(res.ratings.kalman_home_pts)}</td></tr></>}
          </tbody></table></div>
        </div>
        <div className="card">
          <h2 className="h2">Key advantages (validated model contributions)</h2>
          <table className="table"><tbody>
            {(res.key_advantages ?? []).map((a: any) => <tr key={a.feature}><td>{a.feature}</td><td>{teamCode(a.favors)}</td><td className="num text-right">{signed(a.contribution_pts)} pts</td></tr>)}
          </tbody></table>
          <h2 className="h2 mt-4">All models</h2>
          <table className="table"><thead><tr><th>Model</th><th>P({H})</th></tr></thead><tbody>
            {Object.entries(res.prob_by_model).map(([k, v]) => <tr key={k}><td className="text-xs">{k}{k === res.champions.home_win ? " (champion)" : ""}</td><td className="num">{pct(v as number)}</td></tr>)}
          </tbody></table>
        </div>
      </div>
    </div>
  );
}
