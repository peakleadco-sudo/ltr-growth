import { Suspense } from "react";
import { tryEngine } from "@/lib/engine";
import { PlayerSearch } from "@/components/player-search";
import { ErrorBox, PageHeader, Skeleton, SportTabs, num, teamCode } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
type SP = Promise<{ sport?: string; id?: string }>;

export default function Page({ searchParams }: { searchParams: SP }) {
  return (
    <Suspense fallback={<Skeleton />}>
      <View searchParams={searchParams} />
    </Suspense>
  );
}

async function View({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const sport = (sp.sport ?? "NFL").toUpperCase();
  return (
    <>
      <PageHeader title="Player Analytics" subtitle="Historical performance, recent trends, outcome distributions and projection accuracy.">
        <SportTabs current={sport} base="/players" />
      </PageHeader>
      <PlayerSearch sport={sport} />
      {sp.id && (
        <Suspense fallback={<div className="mt-4"><Skeleton rows={8} /></div>}>
          <Profile sport={sport} id={sp.id} />
        </Suspense>
      )}
    </>
  );
}

async function Profile({ sport, id }: { sport: string; id: string }) {
  const r = await tryEngine<any>(`/players/${encodeURIComponent(id)}?sport=${sport}`);
  if (r.error) return <div className="mt-4"><ErrorBox error={r.error} /></div>;
  const p = r.data;
  if (!p.found) return <div className="card mt-4">Player not found.</div>;
  const val = p.projection_validation?.stats ?? {};
  const statCols = Object.keys(p.recent_distribution ?? {});
  return (
    <div className="mt-4 space-y-4">
      <div className="card">
        <h2 className="text-lg font-semibold">{p.name}</h2>
        <p className="muted text-sm">{teamCode(p.team_id)} · {p.games} games in database · source: {p.source}</p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card">
          <h2 className="h2">Season averages</h2>
          <div className="overflow-x-auto"><table className="table"><thead><tr><th>Season</th>{statCols.map((s) => <th key={s}>{s.replaceAll("_", " ")}</th>)}{sport === "NBA" && <th>min</th>}</tr></thead><tbody>
            {p.season_averages.map((r: any) => <tr key={r.season}><td>{r.season}</td>{statCols.map((s) => <td key={s} className="num">{num(r[s])}</td>)}{sport === "NBA" && <td className="num">{num(r.minutes)}</td>}</tr>)}
          </tbody></table></div>
        </div>
        <div className="card">
          <h2 className="h2">Performance distribution (last 40 games)</h2>
          <table className="table"><thead><tr><th>Stat</th><th>Mean</th><th>SD</th><th>10th</th><th>Median</th><th>90th</th></tr></thead><tbody>
            {Object.entries(p.recent_distribution).map(([k, d]: any) => <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{num(d.mean)}</td><td className="num">{num(d.sd)}</td><td className="num">{num(d.p10)}</td><td className="num">{num(d.p50)}</td><td className="num">{num(d.p90)}</td></tr>)}
          </tbody></table>
          {Object.keys(val).length > 0 && (
            <>
              <h2 className="h2 mt-4">Projection accuracy (all players, historical)</h2>
              <table className="table"><thead><tr><th>Stat</th><th>Model MAE</th><th>Season-avg MAE</th><th>80% interval coverage</th></tr></thead><tbody>
                {Object.entries(val).map(([k, v]: any) => <tr key={k}><td>{k.replaceAll("_", " ")}</td><td className="num">{num(v.mae_model, 2)}</td><td className="num">{num(v.mae_naive_season_avg, 2)}</td><td className="num">{num(100 * v.interval80_coverage, 0)}%</td></tr>)}
              </tbody></table>
              <p className="muted mt-1 text-xs">Projections use opponent-adjusted, shrunk recent form. They do not meaningfully beat a season-average baseline yet, so they are shown as context, not as an edge.</p>
            </>
          )}
        </div>
      </div>
      <div className="card">
        <h2 className="h2">Recent games (opponent shown for opponent-adjusted context)</h2>
        <div className="overflow-x-auto"><table className="table"><thead><tr><th>Date</th><th>Opponent</th>{statCols.map((s) => <th key={s}>{s.replaceAll("_", " ")}</th>)}{sport === "NBA" && <th>min</th>}</tr></thead><tbody>
          {[...p.recent_games].reverse().map((g: any) => <tr key={g.game_id}><td className="num">{g.game_date}</td><td>{teamCode(g.opp_id)}</td>{statCols.map((s) => <td key={s} className="num">{num(g[s], 0)}</td>)}{sport === "NBA" && <td className="num">{num(g.minutes)}</td>}</tr>)}
        </tbody></table></div>
      </div>
    </div>
  );
}
