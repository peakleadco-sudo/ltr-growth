"""NFL matchup features (point-in-time)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..db.repo import load_games, load_team_stats, load_teams, read_df
from ..validation import excluded_game_ids
import warnings

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

from .common import (  # noqa: E402
    add_schedule_features,
    elo_ratings,
    era_flags,
    kalman_ratings,
    rolling_features,
    team_game_long,
    to_game_level,
)

ELO = dict(k=20.0, hfa=48.0, season_regress=1 / 3)
KAL = dict(obs_var=13.5 ** 2, drift_var_per_day=0.02, hfa_init=2.5, season_carry=0.65)
METRICS = ["pts_for", "pts_against", "margin", "off_epa_play", "def_epa_play", "off_ypp", "def_ypp",
           "off_turnovers", "def_takeaways", "off_sack_rate", "def_sack_rate", "off_explosive", "def_explosive",
           "off_cpoe", "opp_adj_margin"]


def _expand_extra(games: pd.DataFrame) -> pd.DataFrame:
    ex = games["extra"].map(lambda e: json.loads(e) if isinstance(e, str) else (e or {}))
    for k in ("home_qb_id", "away_qb_id", "home_qb_name", "away_qb_name", "div_game", "venue_tz",
              "venue_elevation_m", "home_coach", "away_coach"):
        games[k] = ex.map(lambda e: e.get(k))
    return games


def _team_stat_metrics(ts: pd.DataFrame) -> pd.DataFrame:
    ts = ts.copy()
    num = lambda c: pd.to_numeric(ts.get(c), errors="coerce")  # noqa: E731
    plays = num("attempts") + num("carries") + num("sacks_suffered")
    ts["plays"] = plays
    ts["epa_play"] = (num("passing_epa") + num("rushing_epa")) / plays
    ts["ypp"] = (num("passing_yards") + num("rushing_yards") - num("sack_yards_lost").fillna(0)) / plays
    ts["turnovers"] = num("passing_interceptions") + num("rushing_fumbles_lost").fillna(0) + \
        num("sack_fumbles_lost").fillna(0) + num("receiving_fumbles_lost").fillna(0)
    ts["sack_rate"] = num("sacks_suffered") / (num("attempts") + num("sacks_suffered"))
    ts["explosive"] = (num("passing_20").fillna(0) + num("rushing_20").fillna(0)) / plays
    ts["cpoe"] = num("passing_cpoe")
    return ts[["game_id", "team_id", "epa_play", "ypp", "turnovers", "sack_rate", "explosive", "cpoe"]]


def _injury_features(long: pd.DataFrame) -> pd.DataFrame:
    """Official injury-report counts for the game week (published before kickoff)."""
    inj = read_df("select team_id, season, week, position, report_status from injuries where league_id='NFL'")
    if inj.empty:
        return pd.DataFrame(index=long.index, data={"inj_out": np.nan, "inj_qb_out": np.nan, "inj_ol_out": np.nan})
    inj["out"] = inj.report_status.isin(["Out", "Doubtful"]).astype(int)
    inj["qb_out"] = (inj.out & (inj.position == "QB")).astype(int)
    inj["ol_out"] = (inj.out & inj.position.isin(["T", "G", "C", "OL", "OT", "OG"])).astype(int)
    agg = inj.groupby(["team_id", "season", "week"])[["out", "qb_out", "ol_out"]].sum().reset_index()
    # a (season, week) counts as covered only if that week's official report was ingested;
    # otherwise the value stays NaN (an unpublished report is never read as "no injuries")
    covered = set(zip(agg.season, agg.week))
    m = long[["team_id", "season", "week"]].merge(agg, on=["team_id", "season", "week"], how="left")
    m.index = long.index
    is_cov = pd.Series([(s_, w_) in covered for s_, w_ in zip(m.season, m.week)], index=m.index)
    for c in ("out", "qb_out", "ol_out"):
        m[c] = m[c].where(is_cov)
        m.loc[is_cov & m[c].isna(), c] = 0
    return m.rename(columns={"out": "inj_out", "qb_out": "inj_qb_out", "ol_out": "inj_ol_out"})[["inj_out", "inj_qb_out", "inj_ol_out"]]


def build_features(games: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    games = load_games("NFL") if games is None else games
    games = _expand_extra(games)
    ex = excluded_game_ids(games)
    games["_excluded"] = games["id"].isin(ex)
    games = games.sort_values(["game_date", "start_time_utc", "id"], na_position="last").reset_index(drop=True)
    teams = load_teams("NFL")

    elo = elo_ratings(games, **ELO)
    kal = kalman_ratings(games, **KAL)

    long = team_game_long(games, teams)
    long = long.merge(games[["id", "week"]], left_on="game_id", right_on="id", how="left").drop(columns="id")
    tm = _team_stat_metrics(load_team_stats("NFL", "nflverse"))
    long = long.merge(tm, on=["game_id", "team_id"], how="left")
    opp = tm.rename(columns={c: f"opp_{c}" for c in tm.columns if c not in ("game_id",)}).rename(columns={"opp_team_id": "opp_id"})
    long = long.merge(opp, on=["game_id", "opp_id"], how="left")
    long["off_epa_play"], long["def_epa_play"] = long["epa_play"], long["opp_epa_play"]
    long["off_ypp"], long["def_ypp"] = long["ypp"], long["opp_ypp"]
    long["off_turnovers"], long["def_takeaways"] = long["turnovers"], long["opp_turnovers"]
    long["off_sack_rate"], long["def_sack_rate"] = long["sack_rate"], long["opp_sack_rate"]
    long["off_explosive"], long["def_explosive"] = long["explosive"], long["opp_explosive"]
    long["off_cpoe"] = long["cpoe"]
    # opponent-adjusted margin: margin + opponent's pre-game Kalman strength
    kal_long = pd.concat([
        pd.DataFrame({"game_id": games["id"], "team_id": games["away_team_id"], "opp_strength": kal["kal_home"]}),
        pd.DataFrame({"game_id": games["id"], "team_id": games["home_team_id"], "opp_strength": kal["kal_away"]})])
    long = long.merge(kal_long, on=["game_id", "team_id"], how="left")
    long["opp_adj_margin"] = long["margin"] + long["opp_strength"]
    long = long.sort_values(["team_id", "game_date", "game_id"]).reset_index(drop=True)
    long = add_schedule_features(long)
    roll = rolling_features(long, METRICS, halflife=8.0, shrink_k=4.0)
    long = pd.concat([long, roll], axis=1)
    # strength of schedule: mean pre-game opponent strength faced so far (shifted)
    long["sos"] = long.groupby("team_id")["opp_strength"].transform(
        lambda s: s.shift(1).ewm(halflife=8, ignore_na=True, min_periods=1).mean()).fillna(0)
    # quarterback continuity
    qb = pd.concat([pd.DataFrame({"game_id": games["id"], "team_id": games["home_team_id"], "qb": games["home_qb_id"]}),
                    pd.DataFrame({"game_id": games["id"], "team_id": games["away_team_id"], "qb": games["away_qb_id"]})])
    long = long.merge(qb, on=["game_id", "team_id"], how="left")
    long["prev_qb"] = long.groupby("team_id")["qb"].shift(1)
    long["qb_changed"] = ((long["qb"] != long["prev_qb"]) & long["qb"].notna() & long["prev_qb"].notna()).astype(float)
    long["qb_starts"] = long.groupby(["qb"]).cumcount().where(long["qb"].notna())  # prior starts in data
    long["qb_starts_log"] = np.log1p(long["qb_starts"].fillna(0))
    long = pd.concat([long, _injury_features(long)], axis=1)

    team_cols = [c for c in roll.columns if not c.startswith("n_")] + [
        "rest_days", "travel_km", "tz_shift_h", "sos", "qb_changed", "qb_starts_log", "inj_out", "inj_qb_out",
        "inj_ol_out", "n_margin"]
    gl = to_game_level(long, team_cols, games)
    X = pd.concat([games[["id", "season", "season_type", "week", "game_date", "start_time_utc", "home_team_id",
                          "away_team_id", "home_score", "away_score", "status", "neutral_site", "roof", "surface",
                          "div_game", "home_qb_name", "away_qb_name", "_excluded"]], elo, kal, gl], axis=1)
    X["neutral"] = X["neutral_site"].astype(float)
    X["playoff"] = (X["season_type"] == "POST").astype(float)
    X["div_game"] = pd.to_numeric(X["div_game"], errors="coerce").fillna(0)
    X["dome"] = X["roof"].isin(["dome", "closed"]).astype(float)
    X["grass"] = X["surface"].fillna("").str.contains("grass").astype(float)
    X["limited_attendance"] = era_flags(X, "NFL")
    X["altitude_m"] = long.loc[long.is_home].set_index("game_id")["altitude_m"].reindex(X["id"]).values
    w = read_df("select game_id, temperature_c, wind_speed_kph from weather_data where kind='observed'")
    X = X.merge(w.drop_duplicates("game_id"), left_on="id", right_on="game_id", how="left").drop(columns="game_id")
    X["outdoor"] = 1 - X["dome"]
    # indoor games: wind 0 by construction; outdoor games without a reading stay NaN (never assumed calm)
    X["wind_kph_outdoor"] = np.where(X["outdoor"] == 1, X["wind_speed_kph"], 0.0)
    X["cold_outdoor"] = np.where(X["outdoor"] == 1, np.where(X["temperature_c"].isna(), np.nan,
                                                             (X["temperature_c"] < 0).astype(float)), 0.0)
    X["weather_missing"] = ((X["outdoor"] == 1) & X["wind_speed_kph"].isna()).astype(float)
    X["rest_diff"] = (X["home_rest_days"] - X["away_rest_days"]).fillna(0)
    X["travel_diff_km"] = (X["away_travel_km"] - X["home_travel_km"]).fillna(0)
    X["tz_diff_h"] = (X["away_tz_shift_h"].abs() - X["home_tz_shift_h"].abs()).fillna(0)
    for m in METRICS + ["sos", "qb_changed", "qb_starts_log", "inj_out", "inj_qb_out", "inj_ol_out"]:
        hc = f"home_ewm_{m}" if f"home_ewm_{m}" in X else f"home_{m}"
        ac = hc.replace("home_", "away_", 1)
        X[f"d_{hc[5:]}"] = X[hc] - X[ac]
    for m in ("pts_for", "margin"):
        X[f"d_std_{m}"] = X[f"home_std_{m}"] - X[f"away_std_{m}"]
    for w_ in (5, 10, 20):
        X[f"d_last{w_}_margin"] = X[f"home_last{w_}_margin"] - X[f"away_last{w_}_margin"]
    X["home_win"] = np.where(X.home_score.isna(), np.nan, (X.home_score > X.away_score).astype(float))
    X.loc[(X.home_score == X.away_score) & X.home_score.notna(), "home_win"] = 0.5
    X["margin"] = X.home_score - X.away_score
    X["total"] = X.home_score + X.away_score
    X["min_games_played"] = np.minimum(X["home_n_margin"].fillna(0), X["away_n_margin"].fillna(0))

    side = ["d_ewm_off_epa_play", "d_ewm_def_epa_play", "d_ewm_off_ypp", "d_ewm_def_ypp", "d_ewm_off_turnovers",
            "d_ewm_def_takeaways", "d_ewm_off_sack_rate", "d_ewm_def_sack_rate", "d_ewm_off_explosive",
            "d_ewm_def_explosive", "d_ewm_margin", "d_ewm_opp_adj_margin", "d_std_margin", "d_last5_margin",
            "d_last10_margin", "d_last20_margin", "d_sos", "d_qb_changed", "d_qb_starts_log"]
    rating = ["elo_diff", "kal_pred_margin"]
    context = ["neutral", "playoff", "div_game", "limited_attendance", "rest_diff", "travel_diff_km", "tz_diff_h"]
    injury = ["d_inj_out", "d_inj_qb_out", "d_inj_ol_out"]
    total_feats = ["home_ewm_pts_for", "away_ewm_pts_for", "home_ewm_pts_against", "away_ewm_pts_against",
                   "home_ewm_off_epa_play", "away_ewm_off_epa_play", "home_ewm_def_epa_play", "away_ewm_def_epa_play",
                   "home_ewm_off_ypp", "away_ewm_off_ypp", "home_ewm_def_ypp", "away_ewm_def_ypp",
                   "dome", "grass", "wind_kph_outdoor", "cold_outdoor", "playoff", "div_game", "limited_attendance",
                   "home_inj_out", "away_inj_out"]
    meta = {
        "sport": "NFL",
        "feature_sets": {
            "home_win": rating + side + context + injury,
            "margin": rating + side + context + injury,
            "total": total_feats,
        },
        "groups": {"rest_travel": ["rest_diff", "travel_diff_km", "tz_diff_h"], "injuries": injury,
                   "weather": ["wind_kph_outdoor", "cold_outdoor"], "recent_form": ["d_last5_margin", "d_last10_margin"],
                   "qb": ["d_qb_changed", "d_qb_starts_log"]},
        "ratings": {"elo": ELO, "kalman": KAL},
        "notes": ["Kickoff weather uses recorded game-time conditions in backtests; live forecasts come from Open-Meteo.",
                  "Injury features exist from 2015 (official reports ingested); earlier seasons are NaN."],
    }
    return X, meta
