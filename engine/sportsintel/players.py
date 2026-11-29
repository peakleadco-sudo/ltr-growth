"""Player analytics and projections.

Projection for player p in game G (point-in-time):
    rate_p    = EWMA of the stat over p's previous games (halflife h), shrunk toward
                the role mean with weight k/(n+k)
    opp_adj   = opponent's EWMA of that stat allowed per game / league mean (shrunk)
    proj      = rate_p * opp_adj
Uncertainty comes from the empirical distribution of actual/proj ratios in
historical games; correlation with team scoring is the measured elasticity
of the player's ratio to the team's points ratio. All parameters are
estimated from data and validated against a naive season-average baseline.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .db.repo import read_df

STATS = {
    "NFL": {"passing_yards": "QB", "passing_tds": "QB", "rushing_yards": "RB", "receiving_yards": "WR",
            "receptions": "WR"},
    "NBA": {"pts": None, "reb": None, "ast": None, "fg3m": None},
}
HALFLIFE = {"NFL": 4.0, "NBA": 8.0}
SHRINK_K = {"NFL": 3.0, "NBA": 5.0}


def _load(sport: str, min_season: int | None = None) -> pd.DataFrame:
    q = ("select ps.player_id, ps.team_id, ps.game_id, ps.season, ps.week, coalesce(ps.game_date, g.game_date) as game_date, "
         "ps.minutes, ps.stats, g.home_team_id, g.away_team_id, g.home_score, g.away_score from player_statistics ps "
         "join games g on g.id = ps.game_id where g.league_id = %(lg)s")
    params = {"lg": sport}
    if min_season:
        q += " and ps.season >= %(ms)s"
        params["ms"] = min_season
    from .db.session import get_engine

    if get_engine().dialect.name == "sqlite":
        q = q.replace("%(lg)s", ":lg").replace("%(ms)s", ":ms")
        from sqlalchemy import text

        df = read_df(text(q), params)
    else:
        df = read_df(q, params)
    if df.empty:
        return df
    st = pd.json_normalize(df["stats"].map(lambda x: json.loads(x) if isinstance(x, str) else x))
    df = pd.concat([df.drop(columns="stats").reset_index(drop=True), st], axis=1)
    df["game_date"] = pd.to_datetime(df["game_date"])
    df["opp_id"] = np.where(df.team_id == df.home_team_id, df.away_team_id, df.home_team_id)
    df["team_pts"] = np.where(df.team_id == df.home_team_id, df.home_score, df.away_score)
    if sport == "NBA":
        df = df[~df.get("dnp", False).fillna(False).astype(bool) & (df.minutes > 0)]
    return df.sort_values(["player_id", "game_date"]).reset_index(drop=True)


def _role(sport: str, df: pd.DataFrame) -> pd.Series:
    if sport == "NFL":
        pos = df["position"].fillna("")
        return pos.map(lambda p: "QB" if p == "QB" else "RB" if p in ("RB", "FB") else "WR" if p in ("WR", "TE") else "OTHER")
    return pd.Series("ALL", index=df.index)


def projection_table(sport: str, min_season: int | None = None) -> pd.DataFrame:
    """Point-in-time projections for every historical player-game (used for validation)."""
    df = _load(sport, min_season)
    if df.empty:
        return df
    df["role"] = _role(sport, df)
    h, k = HALFLIFE[sport], SHRINK_K[sport]
    out = []
    for stat, role in STATS[sport].items():
        if stat not in df:
            continue
        d = df if role is None else df[df.role == role]
        d = d[[c for c in d.columns if c in ("player_id", "team_id", "opp_id", "game_id", "season", "game_date",
                                              "minutes", "team_pts", "name", "role")] + [stat]].copy()
        d[stat] = pd.to_numeric(d[stat], errors="coerce").fillna(0)
        g = d.groupby("player_id", sort=False)[stat]
        prev = g.shift(1)
        ew = prev.groupby(d["player_id"], sort=False).transform(lambda s: s.ewm(halflife=h, ignore_na=True).mean())
        n = prev.groupby(d["player_id"], sort=False).transform(lambda s: s.notna().cumsum())
        role_mean = d.sort_values("game_date")[stat].expanding().mean().shift(1).reindex(d.index).fillna(0)
        rate = (ew.fillna(0) * n + k * role_mean) / (n + k)
        # naive baseline: player's season-to-date mean
        season_mean = d.groupby(["player_id", "season"])[stat].transform(lambda s: s.shift(1).expanding().mean())
        # opponent allowance (per team-game total of this stat for the role)
        tg = d.groupby(["game_id", "opp_id", "game_date"], as_index=False)[stat].sum().sort_values("game_date")
        tg["allowed_prev"] = tg.groupby("opp_id")[stat].transform(lambda s: s.shift(1).ewm(halflife=8, ignore_na=True).mean())
        tg["n_allowed"] = tg.groupby("opp_id").cumcount()
        lg = tg[stat].expanding().mean().shift(1)
        tg["opp_factor"] = ((tg["allowed_prev"] * tg["n_allowed"] + 4 * lg) / (tg["n_allowed"] + 4) / lg).clip(0.6, 1.5)
        d = d.merge(tg[["game_id", "opp_id", "opp_factor"]], on=["game_id", "opp_id"], how="left")
        d["proj"] = rate.values * d["opp_factor"].fillna(1.0).values
        d["naive"] = season_mean.values
        d["stat"], d["actual"], d["n_prior"] = stat, d[stat], n.values
        out.append(d.drop(columns=[stat]))
    return pd.concat(out, ignore_index=True)


def validate_projections(sport: str, min_season: int | None = None) -> dict:
    t = projection_table(sport, min_season)
    if t.empty:
        return {"sport": sport, "available": False}
    t = t[(t.n_prior >= 3) & t.naive.notna()]
    res = {"sport": sport, "available": True, "stats": {}}
    # elasticity of player outcome to team scoring (for correlated simulation)
    team_mu = t.groupby("team_id")["team_pts"].transform("mean")
    for stat, d in t.groupby("stat"):
        e_p, e_n = (d.proj - d.actual).abs(), (d.naive - d.actual).abs()
        ratio = (d.actual + 1) / (d.proj + 1)
        tr = (d.team_pts / team_mu.loc[d.index]).replace([np.inf, -np.inf], np.nan)
        ok = tr.notna() & ratio.notna()
        beta = float(np.polyfit(tr[ok] - 1, ratio[ok] - 1, 1)[0]) if ok.sum() > 100 else 0.0
        resid = (ratio - beta * (tr - 1)).dropna()
        res["stats"][stat] = {
            "n": int(len(d)), "mae_model": float(e_p.mean()), "mae_naive_season_avg": float(e_n.mean()),
            "improvement_pct": float(100 * (1 - e_p.mean() / e_n.mean())),
            "elasticity_to_team_points": beta,
            "ratio_quantiles": {str(q): float(np.quantile(resid, q)) for q in (0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95)},
            "interval80_coverage": float(np.mean((d.actual >= d.proj * np.quantile(resid, 0.1) - 1) &
                                                 (d.actual <= d.proj * np.quantile(resid, 0.9) + 1))),
        }
    return res


def project_for_game(sport: str, team_ids: list[str], as_of: pd.Timestamp, validation: dict | None,
                     max_players: int = 6) -> list[dict]:
    """Projections for players of `team_ids` using games strictly before `as_of`."""
    if not validation or not validation.get("available"):
        return []
    df = _load(sport, int(as_of.year) - 2)
    df = df[(df.game_date < as_of.tz_localize(None) if as_of.tzinfo else df.game_date < as_of) & df.team_id.isin(team_ids)]
    if df.empty:
        return []
    df["role"] = _role(sport, df)
    out = []
    h, k = HALFLIFE[sport], SHRINK_K[sport]
    for team in team_ids:
        td = df[df.team_id == team]
        last_games = td.drop_duplicates("game_id").sort_values("game_date").game_id.tail(4)
        recent = td[td.game_id.isin(last_games)]
        for stat, role in STATS[sport].items():
            if stat not in td or stat not in validation["stats"]:
                continue
            pool = recent if role is None else recent[recent.role == role]
            top = pool.groupby("player_id")[stat].sum().sort_values(ascending=False)
            n_take = {"QB": 1, "RB": 1, "WR": 3, None: 3}[role]
            for pid in top.index[:n_take]:
                hist = pd.to_numeric(td[td.player_id == pid][stat], errors="coerce").fillna(0)
                n = len(hist)
                rate = (hist.ewm(halflife=h).mean().iloc[-1] * n + k * hist.mean()) / (n + k)
                v = validation["stats"][stat]
                q = v["ratio_quantiles"]
                name = td[td.player_id == pid]["name"].dropna().iloc[-1] if "name" in td else pid
                out.append({"player_id": pid, "name": name, "team_id": team, "stat": stat,
                            "projection": float(rate), "interval_80": [float(rate * q["0.1"]), float(rate * q["0.9"])],
                            "games_used": int(n), "elasticity_to_team_points": v["elasticity_to_team_points"],
                            "validated_mae": v["mae_model"], "naive_mae": v["mae_naive_season_avg"]})
            if len(out) > max_players * 6:
                break
    return out


def player_profile(sport: str, player_id: str) -> dict:
    df = _load(sport)
    d = df[df.player_id == player_id]
    if d.empty:
        return {"player_id": player_id, "found": False}
    stats = list(STATS[sport])
    for s in stats:
        if s in d:
            d[s] = pd.to_numeric(d[s], errors="coerce")
    # opponent-adjusted: player's value relative to what that opponent allowed to everyone (prior to that game)
    seasons = d.groupby("season")[[s for s in stats if s in d] + (["minutes"] if sport == "NBA" else [])].mean().round(2)
    log = d.sort_values("game_date").tail(25)
    cols = ["game_date", "game_id", "team_id", "opp_id"] + [s for s in stats if s in d] + (["minutes"] if sport == "NBA" else [])
    recent = log[cols].copy()
    recent["game_date"] = recent.game_date.dt.strftime("%Y-%m-%d")
    dist = {}
    for s in stats:
        if s in d:
            v = d[s].dropna().tail(40)
            dist[s] = {"mean": float(v.mean()), "sd": float(v.std()), "p10": float(v.quantile(0.1)),
                       "p50": float(v.median()), "p90": float(v.quantile(0.9)), "n": int(len(v))}
    return {"player_id": player_id, "found": True, "name": d["name"].dropna().iloc[-1] if "name" in d else player_id,
            "team_id": d.team_id.iloc[-1], "games": int(len(d)), "season_averages": json.loads(seasons.reset_index().to_json(orient="records")),
            "recent_games": json.loads(recent.to_json(orient="records")), "recent_distribution": dist,
            "source": "nflverse" if sport == "NFL" else "nba_public"}


def search_players(sport: str, q: str, limit: int = 20) -> list[dict]:
    from .db.session import get_engine

    like = f"%{q.lower()}%"
    if get_engine().dialect.name == "postgresql":
        sql = ("select ps.player_id, max(ps.stats->>'name') as name, max(ps.team_id) as team_id, count(*) as games, "
               "max(ps.season) as last_season from player_statistics ps join games g on g.id=ps.game_id "
               "where g.league_id=%(lg)s and lower(ps.stats->>'name') like %(q)s group by ps.player_id "
               "order by max(ps.season) desc, count(*) desc limit %(n)s")
        return read_df(sql, {"lg": sport, "q": like, "n": limit}).to_dict("records")
    df = _load(sport)
    m = df[df["name"].str.lower().str.contains(q.lower(), na=False)]
    g = m.groupby("player_id").agg(name=("name", "last"), team_id=("team_id", "last"), games=("game_id", "count"),
                                   last_season=("season", "max")).reset_index()
    return g.sort_values(["last_season", "games"], ascending=False).head(limit).to_dict("records")
