"""NBA matchup features (point-in-time), including player-availability features."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from ..db.repo import load_games, load_team_stats, load_teams, read_df
from ..validation import excluded_game_ids
from .common import (
    add_schedule_features,
    elo_ratings,
    era_flags,
    kalman_ratings,
    rolling_features,
    team_game_long,
    to_game_level,
)

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

ELO = dict(k=20.0, hfa=100.0, season_regress=0.25)
KAL = dict(obs_var=12.0 ** 2, drift_var_per_day=0.03, hfa_init=2.8, season_carry=0.7)
METRICS = ["pts_for", "pts_against", "margin", "ortg", "drtg", "net_rtg", "pace", "efg", "opp_efg", "tov_pct",
           "opp_tov_pct", "orb_pct", "drb_pct", "ftr", "opp_ftr", "three_rate", "ts_pct", "opp_adj_margin"]


def _box_metrics(ts: pd.DataFrame) -> pd.DataFrame:
    t = ts.copy()
    for c in ("fga", "fta", "oreb", "dreb", "tov", "fgm", "fg3m", "fg3a", "pts", "min"):
        t[c] = pd.to_numeric(t[c], errors="coerce")
    t["poss_raw"] = t.fga + 0.44 * t.fta - t.oreb + t.tov
    o = t[["game_id", "team_id", "poss_raw", "pts", "fga", "fgm", "fg3m", "fta", "oreb", "dreb", "tov"]].copy()
    o = o.rename(columns={c: f"o_{c}" for c in o.columns if c not in ("game_id",)})
    m = t.merge(o, on="game_id")
    m = m[m.team_id != m.o_team_id].copy()
    minutes = (m["min"] / 5).clip(lower=48)  # team minutes / 5 players
    m["poss"] = (m.poss_raw + m.o_poss_raw) / 2
    m["pace"] = 48 * m.poss / minutes
    m["ortg"] = 100 * m.pts / m.poss
    m["drtg"] = 100 * m.o_pts / m.poss
    m["net_rtg"] = m.ortg - m.drtg
    m["efg"] = (m.fgm + 0.5 * m.fg3m) / m.fga
    m["opp_efg"] = (m.o_fgm + 0.5 * m.o_fg3m) / m.o_fga
    m["tov_pct"] = m.tov / m.poss
    m["opp_tov_pct"] = m.o_tov / m.poss
    m["orb_pct"] = m.oreb / (m.oreb + m.o_dreb)
    m["drb_pct"] = m.dreb / (m.dreb + m.o_oreb)
    m["ftr"] = m.fta / m.fga
    m["opp_ftr"] = m.o_fta / m.o_fga
    m["three_rate"] = m.fg3a / m.fga
    m["ts_pct"] = m.pts / (2 * (m.fga + 0.44 * m.fta))
    return m[["game_id", "team_id", "pace", "ortg", "drtg", "net_rtg", "efg", "opp_efg", "tov_pct", "opp_tov_pct",
              "orb_pct", "drb_pct", "ftr", "opp_ftr", "three_rate", "ts_pct"]]


def availability_features(long: pd.DataFrame, window: int = 10) -> pd.DataFrame:
    """Share of the team's recent rotation (minutes and production) that did not play.

    For game G, each player's average minutes and game-score per minute over
    the team's previous `window` games are computed from box scores of
    earlier games only. A player is "unavailable" if he has recent minutes
    but logged 0 minutes in G. In live use this requires the confirmed
    pre-game inactive list / starting lineups (SportsDataIO), so these
    features are tagged lineup-dependent.
    """
    ps = read_df(
        "select ps.game_id, ps.team_id, ps.player_id, ps.minutes, ps.stats from player_statistics ps "
        "join games g on g.id = ps.game_id where g.league_id = 'NBA'")
    if ps.empty:
        return pd.DataFrame(index=long.index, data={"miss_min_share": np.nan, "miss_prod_share": np.nan, "star_out": np.nan})
    st = pd.json_normalize(ps["stats"])
    ps = pd.concat([ps.drop(columns="stats"), st[["pts", "reb", "ast", "stl", "blk", "tov", "fga", "fgm", "fta", "ftm"]]], axis=1)
    ps["gmsc"] = (ps.pts + 0.4 * ps.fgm - 0.7 * ps.fga - 0.4 * (ps.fta - ps.ftm) + 0.5 * ps.reb + ps.stl
                  + 0.7 * ps.ast + 0.7 * ps.blk - ps.tov)
    order = long[["game_id", "team_id", "game_date"]].copy()
    order["seq"] = order.groupby("team_id")["game_date"].rank(method="first")
    ps = ps.merge(order, on=["game_id", "team_id"])
    ps["minutes"] = ps["minutes"].fillna(0)
    # player x team-game matrix of minutes over the team's sequence
    out = []
    for team, grp in ps.groupby("team_id"):
        mins = grp.pivot_table(index="seq", columns="player_id", values="minutes", aggfunc="sum")
        gms = grp.pivot_table(index="seq", columns="player_id", values="gmsc", aggfunc="sum")
        mins = mins.reindex(range(1, int(order[order.team_id == team].seq.max()) + 1))
        gms = gms.reindex(mins.index)
        played = mins.fillna(0) > 0
        prior_min = mins.fillna(0).shift(1).rolling(window, min_periods=1).mean()
        prior_gs = gms.fillna(0).shift(1).rolling(window, min_periods=1).sum() / \
            mins.fillna(0).shift(1).rolling(window, min_periods=1).sum().replace(0, np.nan)
        prod = (prior_min * prior_gs.clip(lower=0).fillna(0))
        has_data = mins.notna().any(axis=1)  # box score exists for this game
        missing_min = (prior_min * (~played)).sum(axis=1)
        missing_prod = (prod * (~played)).sum(axis=1)
        tot_min = prior_min.sum(axis=1).replace(0, np.nan)
        tot_prod = prod.sum(axis=1).replace(0, np.nan)
        pm = prior_min.fillna(0)
        top = pm.columns.values[pm.values.argmax(axis=1)] if pm.shape[1] else []
        star_out = [float(not played.loc[i, p]) if pm.loc[i].max() > 0 else np.nan for i, p in zip(pm.index, top)]
        df = pd.DataFrame({"team_id": team, "seq": mins.index, "miss_min_share": (missing_min / tot_min).values,
                           "miss_prod_share": (missing_prod / tot_prod).values, "star_out": star_out})
        df.loc[~has_data.values, ["miss_min_share", "miss_prod_share", "star_out"]] = np.nan
        out.append(df)
    av = pd.concat(out)
    m = order.merge(av, on=["team_id", "seq"], how="left")
    m.index = order.index
    return m[["miss_min_share", "miss_prod_share", "star_out"]]


def build_features(games: pd.DataFrame | None = None, with_availability: bool = True) -> tuple[pd.DataFrame, dict]:
    games = load_games("NBA") if games is None else games
    ex = excluded_game_ids(games)
    games["_excluded"] = games["id"].isin(ex)
    games = games.sort_values(["game_date", "id"]).reset_index(drop=True)
    teams = load_teams("NBA")
    elo = elo_ratings(games, **ELO)
    kal = kalman_ratings(games, **KAL)
    long = team_game_long(games, teams)
    bm = _box_metrics(load_team_stats("NBA", "nba_public"))
    long = long.merge(bm, on=["game_id", "team_id"], how="left")
    kal_long = pd.concat([
        pd.DataFrame({"game_id": games["id"], "team_id": games["away_team_id"], "opp_strength": kal["kal_home"]}),
        pd.DataFrame({"game_id": games["id"], "team_id": games["home_team_id"], "opp_strength": kal["kal_away"]})])
    long = long.merge(kal_long, on=["game_id", "team_id"], how="left")
    long["opp_adj_margin"] = long["margin"] + long["opp_strength"]
    long = long.sort_values(["team_id", "game_date", "game_id"]).reset_index(drop=True)
    long = add_schedule_features(long)
    roll = rolling_features(long, METRICS, halflife=10.0, shrink_k=6.0)
    long = pd.concat([long, roll], axis=1)
    long["sos"] = long.groupby("team_id")["opp_strength"].transform(
        lambda s: s.shift(1).ewm(halflife=15, ignore_na=True, min_periods=1).mean()).fillna(0)
    if with_availability:
        long = pd.concat([long, availability_features(long)], axis=1)
    else:
        long[["miss_min_share", "miss_prod_share", "star_out"]] = np.nan
    team_cols = [c for c in roll.columns if not c.startswith("n_")] + [
        "rest_days", "b2b", "games_last_4d", "games_last_7d", "travel_km", "tz_shift_h", "altitude_m", "sos",
        "miss_min_share", "miss_prod_share", "star_out", "n_margin"]
    gl = to_game_level(long, team_cols, games)
    X = pd.concat([games[["id", "season", "season_type", "game_date", "home_team_id", "away_team_id", "home_score",
                          "away_score", "status", "neutral_site", "_excluded"]], elo, kal, gl], axis=1).copy()
    X["neutral"] = X["neutral_site"].astype(float)
    X["playoff"] = (X["season_type"] == "POST").astype(float)
    X["limited_attendance"] = era_flags(X, "NBA")
    X["altitude_m"] = X["home_altitude_m"]
    X["high_altitude"] = (X["altitude_m"] > 1000).astype(float) * (1 - X["neutral"])
    X["rest_diff"] = (X["home_rest_days"].clip(upper=5) - X["away_rest_days"].clip(upper=5)).fillna(0)
    X["b2b_diff"] = X["home_b2b"] - X["away_b2b"]
    X["congestion_diff"] = X["home_games_last_7d"] - X["away_games_last_7d"]
    X["travel_diff_km"] = (X["away_travel_km"] - X["home_travel_km"]).fillna(0)
    X["tz_diff_h"] = (X["away_tz_shift_h"].abs() - X["home_tz_shift_h"].abs()).fillna(0)
    d = {}
    for m in METRICS + ["sos", "miss_min_share", "miss_prod_share", "star_out"]:
        hc = f"home_ewm_{m}" if f"home_ewm_{m}" in X else f"home_{m}"
        d[f"d_{hc[5:]}"] = X[hc] - X[hc.replace("home_", "away_", 1)]
    for m in ("net_rtg", "margin"):
        d[f"d_std_{m}"] = X[f"home_std_{m}"] - X[f"away_std_{m}"]
    for w in (5, 10, 20):
        d[f"d_last{w}_margin"] = X[f"home_last{w}_margin"] - X[f"away_last{w}_margin"]
    X = pd.concat([X, pd.DataFrame(d)], axis=1)
    X["home_win"] = np.where(X.home_score.isna(), np.nan, (X.home_score > X.away_score).astype(float))
    X["margin"] = X.home_score - X.away_score
    X["total"] = X.home_score + X.away_score
    X["exp_pace"] = (X["home_ewm_pace"] + X["away_ewm_pace"]) / 2
    X["min_games_played"] = np.minimum(X["home_n_margin"].fillna(0), X["away_n_margin"].fillna(0))

    side = ["d_ewm_net_rtg", "d_ewm_ortg", "d_ewm_drtg", "d_ewm_efg", "d_ewm_opp_efg", "d_ewm_tov_pct",
            "d_ewm_opp_tov_pct", "d_ewm_orb_pct", "d_ewm_drb_pct", "d_ewm_ftr", "d_ewm_opp_ftr", "d_ewm_three_rate",
            "d_ewm_margin", "d_ewm_opp_adj_margin", "d_std_net_rtg", "d_last5_margin", "d_last10_margin",
            "d_last20_margin", "d_sos"]
    rating = ["elo_diff", "kal_pred_margin"]
    context = ["neutral", "playoff", "limited_attendance", "rest_diff", "b2b_diff", "congestion_diff",
               "travel_diff_km", "tz_diff_h", "high_altitude"]
    avail = ["d_miss_min_share", "d_miss_prod_share", "d_star_out"]
    total_feats = ["exp_pace", "home_ewm_ortg", "away_ewm_ortg", "home_ewm_drtg", "away_ewm_drtg", "home_ewm_pts_for",
                   "away_ewm_pts_for", "home_ewm_pts_against", "away_ewm_pts_against", "home_ewm_three_rate",
                   "away_ewm_three_rate", "home_b2b", "away_b2b", "playoff", "limited_attendance", "high_altitude",
                   "home_miss_prod_share", "away_miss_prod_share"]
    meta = {
        "sport": "NBA",
        "feature_sets": {"home_win": rating + side + context + avail, "margin": rating + side + context + avail,
                         "total": total_feats},
        "groups": {"rest_travel": ["rest_diff", "b2b_diff", "congestion_diff", "travel_diff_km", "tz_diff_h"],
                   "availability": avail, "altitude": ["high_altitude"], "recent_form": ["d_last5_margin", "d_last10_margin"]},
        "lineup_dependent": avail + ["home_miss_prod_share", "away_miss_prod_share"],
        "ratings": {"elo": ELO, "kalman": KAL},
        "notes": ["Availability features use confirmed participation (inactive lists are public before tip-off)."],
    }
    return X, meta
