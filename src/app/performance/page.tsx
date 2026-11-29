import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { LineChart, ReliabilityChart } from "@/components/charts";
import { Badge, Empty, PageHeader, Skeleton, SportTabs, Stat, num, pct } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type SP = Promise<{ sport?: string }>;

export default function Page({ searchParams }: { searchParams: SP }) {
  return (
    <Suspense fallback={<Skeleton rows={12} />}>
      <View searchParams={searchParams} />
    </Suspense>
  );
}

const MODEL_LABEL = (m: string) => m.replace("margin:", "margin→prob: ").replaceAll("_", " ");

async function View({ searchParams }: { searchParams: SP }) {
  const sport = ((await searchParams).sport ?? "NFL").toUpperCase();
  const [perf, bt, fac, wx, pl] = await Promise.all([
    tryEngine<any>(`/performance?sport=${sport}`), tryEngine<any>(`/backtests/${sport}`),
    tryEngine<any>(`/research/${sport}/factors`), tryEngine<any>(`/research/${sport}/weather`), tryEngine<any>(`/research/${sport}/players`),
  ]);
  const live = perf.data?.live?.overall;
  return (
    <>
      <PageHeader title="Performance" subtitle="Live pre-event results and walk-forward backtests are always reported separately.">
        <SportTabs current={sport} base="/performance" />
      </PageHeader>

      <section className="mb-6">
        <h2 className="h2">Live forecasts (stored before the event)</h2>
        {!live?.n ? <div className="card"><Empty>No evaluated live {sport} forecasts yet. Results appear after events finish and the post-event job runs.</Empty></div> : (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <Stat label="Evaluated games" value={live.n} />
              <Stat label="Winner accuracy" value={pct(live.accuracy)} />
              <Stat label="Brier score" value={num(live.brier, 4)} hint="lower is better; 0.25 = coin flip" />
              <Stat label="Log loss" value={num(live.log_loss, 4)} />
              <Stat label="Calibration error (ECE)" value={num(live.ece, 3)} />
              <Stat label="Margin MAE / RMSE" value={`${num(live.mae_margin)} / ${num(live.rmse_margin)}`} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="card">{live.reliability?.bins?.length ? <ReliabilityChart bins={live.reliability.bins} title="Live calibration" /> : <Empty>Not enough games</Empty>}</div>
              <div className="card">
                <h3 className="h2">Accuracy by confidence category</h3>
                <table className="table"><thead><tr><th>Category</th><th>n</th><th>Accuracy</th><th>Brier</th></tr></thead><tbody>
                  {Object.entries(perf.data.live.by_confidence ?? {}).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{v.n}</td><td className="num">{pct(v.accuracy)}</td><td className="num">{num(v.brier, 4)}</td></tr>)}
                </tbody></table>
                <h3 className="h2 mt-4">Champion vs shadow challenger</h3>
                <p className="text-sm">{perf.data.challenger?.reason ?? "No challenger running."}</p>
                <h3 className="h2 mt-4">Optimization agent</h3>
                <ul className="list-disc pl-5 text-sm">{(perf.data.optimization?.data?.proposals ?? []).map((p: any, i: number) => <li key={i}><b>{p.type}</b>: {p.reason}</li>)}</ul>
              </div>
            </div>
          </div>
        )}
      </section>

      <section className="space-y-4">
        <h2 className="h2">Walk-forward backtest (retrospective, point-in-time data)</h2>
        {bt.error ? <div className="card"><Empty>No backtest report: {bt.error}</Empty></div> : <Backtest bt={bt.data} />}
        {fac.data && (
          <div className="card">
            <h3 className="h2">Which factors matter? (walk-forward ablation, {fac.data.seasons[0]}–{fac.data.seasons.at(-1)})</h3>
            <p className="muted mb-2 text-xs">{fac.data.method}. A factor is kept as a model input because it helps out of sample, not because it sounds important.</p>
            <div className="overflow-x-auto"><table className="table"><thead><tr><th>Target</th><th>Factor group</th><th>RMSE with</th><th>RMSE without</th><th>p-value</th><th>Verdict</th></tr></thead><tbody>
              {Object.values(fac.data.results).map((r: any) => <tr key={r.target + r.group}><td>{r.target}</td><td>{r.group.replaceAll("_", " ")}</td><td className="num">{num(r.rmse_with, 3)}</td><td className="num">{num(r.rmse_without, 3)}</td><td className="num">{num(r.p_value, 3)}</td>
                <td><Badge tone={r.verdict.startsWith("significant") ? "good" : "muted"}>{r.verdict}</Badge></td></tr>)}
            </tbody></table></div>
          </div>
        )}
        {wx.data && (
          <div className="card">
            <h3 className="h2">Weather impact study</h3>
            {wx.data.applicable ? (
              <>
                <p className="text-sm">{wx.data.conclusion}</p>
                <table className="table mt-2"><thead><tr><th>Outcome</th><th>Wind effect / km/h</th><th>p</th><th>Freezing effect</th><th>p</th></tr></thead><tbody>
                  {["total_points", "total_minus_pregame_expectation"].map((k) => <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{num(wx.data[k].coef_per_kph_wind, 3)}</td><td className="num">{wx.data[k].p_wind.toExponential(1)}</td><td className="num">{num(wx.data[k].coef_freezing, 2)}</td><td className="num">{num(wx.data[k].p_freezing, 3)}</td></tr>)}
                </tbody></table>
                <p className="muted mt-1 text-xs">{wx.data.n_outdoor_games} outdoor games, {wx.data.seasons.join("–")}. {wx.data.note}</p>
              </>
            ) : <p className="text-sm">{wx.data.reason}</p>}
          </div>
        )}
        {pl.data?.stats && (
          <div className="card">
            <h3 className="h2">Player projection validation</h3>
            <table className="table"><thead><tr><th>Stat</th><th>n</th><th>Model MAE</th><th>Season-avg MAE</th><th>Improvement</th><th>80% coverage</th></tr></thead><tbody>
              {Object.entries(pl.data.stats).map(([k, v]: any) => <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{v.n}</td><td className="num">{num(v.mae_model, 2)}</td><td className="num">{num(v.mae_naive_season_avg, 2)}</td><td className="num">{num(v.improvement_pct, 1)}%</td><td className="num">{num(100 * v.interval80_coverage, 0)}%</td></tr>)}
            </tbody></table>
          </div>
        )}
      </section>
    </>
  );
}

function Backtest({ bt }: { bt: any }) {
  const hw = bt.champions.home_win;
  const champ = hw.champion;
  const seasons = bt.by_season.filter((r: any) => r.target === "home_win");
  const series = [champ, "elo"].filter((m, i, a) => a.indexOf(m) === i).map((m) => ({
    name: m === champ ? `${MODEL_LABEL(m)} (champion)` : MODEL_LABEL(m),
    points: seasons.filter((r: any) => r.model === m).map((r: any) => ({ x: r.season, y: r.log_loss })),
  }));
  const pooled = bt.pooled.home_win ?? {};
  const rows = Object.entries(pooled).sort((a: any, b: any) => a[1].log_loss - b[1].log_loss);
  const mk = bt.market_benchmark;
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Win-probability champion" value={<span className="text-base">{MODEL_LABEL(champ)}</span>} hint={`chosen on ${hw.selection_seasons[0]}–${hw.selection_seasons.at(-1)}`} />
        <Stat label="Champion log loss (holdout)" value={num(hw.holdout_mean_loss[champ], 4)} hint={`seasons ${hw.holdout_seasons.join(", ")}; home-rate baseline ${num(hw.holdout_mean_loss.home_rate_baseline, 4)}`} />
        <Stat label="Margin champion" value={<span className="text-base">{MODEL_LABEL(bt.champions.margin.champion)}</span>} hint={`RMSE ${num(bt.pooled.margin?.[bt.champions.margin.champion]?.rmse, 2)} pts`} />
        <Stat label="Sport status" value={<Badge tone={bt.activation.active ? "good" : "bad"}>{bt.activation.active ? "validated" : "not validated"}</Badge>} hint={bt.activation.reason} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h3 className="h2">Log loss by test season (lower is better)</h3>
          <LineChart series={series} yLabel="log loss" format={(v) => v.toFixed(3)} />
          <p className="muted text-xs">Each season is predicted by models trained only on earlier seasons.</p>
        </div>
        <div className="card">
          {bt.champion_pooled?.home_win?.reliability?.bins ? <ReliabilityChart bins={bt.champion_pooled.home_win.reliability.bins} title={`Calibration, all test seasons (ECE ${num(bt.champion_pooled.home_win.reliability.ece, 3)})`} /> : <Empty>Calibration data unavailable</Empty>}
        </div>
      </div>
      <div className="card">
        <h3 className="h2">Model comparison — pooled over {bt.protocol.test_seasons[0]}–{bt.protocol.test_seasons.at(-1)}</h3>
        <div className="overflow-x-auto"><table className="table"><thead><tr><th>Win-probability model</th><th>Games</th><th>Log loss</th><th>Brier</th><th>Accuracy</th></tr></thead><tbody>
          {rows.map(([m, v]: any) => <tr key={m}><td>{MODEL_LABEL(m)} {m === champ && <Badge tone="good">champion</Badge>}</td><td className="num">{v.n}</td><td className="num">{num(v.log_loss, 4)}</td><td className="num">{num(v.brier, 4)}</td><td className="num">{pct(v.accuracy)}</td></tr>)}
        </tbody></table></div>
        <p className="muted mt-2 text-xs">Champion rule: start from the simplest model; a more complex one replaces it only with a statistically significant improvement (paired one-sided test, p&lt;0.05) on the selection seasons. Ensembles compete like any other model.</p>
        <details className="mt-2 text-sm"><summary className="cursor-pointer">Significance trail</summary>
          <table className="table mt-2"><thead><tr><th>Challenger</th><th>vs</th><th>Δ loss</th><th>p</th></tr></thead><tbody>
            {hw.test_trail.map((t: any, i: number) => <tr key={i}><td>{MODEL_LABEL(t.challenger)}</td><td>{MODEL_LABEL(t.vs)}</td><td className="num">{num(t.mean_diff, 5)}</td><td className="num">{num(t.p_value, 3)}</td></tr>)}
          </tbody></table>
        </details>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h3 className="h2">Score projection errors (all test seasons)</h3>
          <table className="table"><thead><tr><th>Target</th><th>Model</th><th>RMSE</th><th>MAE</th></tr></thead><tbody>
            {["margin", "total"].map((t) => { const m = bt.champions[t].champion; const v = bt.pooled[t]?.[m] ?? {}; return <tr key={t}><td>{t}</td><td>{MODEL_LABEL(m)}</td><td className="num">{num(v.rmse, 2)}</td><td className="num">{num(v.mae, 2)}</td></tr>; })}
          </tbody></table>
        </div>
        <div className="card">
          <h3 className="h2">Historical market efficiency benchmark</h3>
          {mk ? (
            <>
              <table className="table"><tbody>
                <tr><td>Games compared</td><td className="num">{mk.n}</td></tr>
                <tr><td>Model log loss</td><td className="num">{num(mk.model_log_loss, 4)}</td></tr>
                <tr><td>Archived closing-market log loss</td><td className="num">{num(mk.market_log_loss, 4)}</td></tr>
                <tr><td>Correlation</td><td className="num">{num(mk.correlation, 3)}</td></tr>
              </tbody></table>
              <p className="muted mt-2 text-xs">{mk.note} A lower market log loss means the archived market was the better forecaster.</p>
            </>
          ) : <Empty>No archived market data for this sport (requires a paid Odds API plan for NBA).</Empty>}
        </div>
      </div>
    </>
  );
}
