"""Matchup Analyzer and Simulation Center: hypothetical (virtual) games.

A hypothetical game is appended to the real schedule as an unplayed event,
so its features are computed by exactly the same point-in-time pipeline as
real forecasts. User overrides (rest, injuries, QB change, weather, ...)
are applied to a whitelist of inputs, derived differences are recomputed,
and the deployed champion models + Monte Carlo engine are run. Results are
stored as hypothetical simulations — never as predictions.
"""

from __future__ import annotations

import datetime as dt
import functools

import numpy as np
import pandas as pd

from . import registry
from .agents.core import _jsonable
from .config import get_settings
from .db.repo import load_games, load_teams
from .db.schema import SimulationResult
from .db.session import session_scope
from .simulation import SimInputs, run_monte_carlo_simulation

OVERRIDABLE = {
    "NFL": {"home_rest_days": (3, 21), "away_rest_days": (3, 21), "home_inj_out": (0, 25), "away_inj_out": (0, 25),
            "home_inj_qb_out": (0, 1), "away_inj_qb_out": (0, 1), "home_inj_ol_out": (0, 5), "away_inj_ol_out": (0, 5),
            "home_qb_changed": (0, 1), "away_qb_changed": (0, 1), "wind_kph_outdoor": (0, 80), "cold_outdoor": (0, 1),
            "home_travel_km": (0, 12000), "away_travel_km": (0, 12000), "neutral": (0, 1)},
    "NBA": {"home_rest_days": (1, 10), "away_rest_days": (1, 10), "home_b2b": (0, 1), "away_b2b": (0, 1),
            "home_miss_min_share": (0, 0.9), "away_miss_min_share": (0, 0.9), "home_miss_prod_share": (0, 0.9),
            "away_miss_prod_share": (0, 0.9), "home_star_out": (0, 1), "away_star_out": (0, 1),
            "home_games_last_7d": (0, 5), "away_games_last_7d": (0, 5), "home_travel_km": (0, 6000),
            "away_travel_km": (0, 6000), "neutral": (0, 1)},
}


def _recompute_derived(sport: str, r: pd.DataFrame) -> pd.DataFrame:
    for c in [c for c in r.columns if c.startswith("d_")]:
        suf = c[2:]
        if f"home_{suf}" in r and f"away_{suf}" in r:
            r[c] = r[f"home_{suf}"] - r[f"away_{suf}"]
    if sport == "NFL":
        r["rest_diff"] = (r["home_rest_days"] - r["away_rest_days"]).fillna(0)
    else:
        r["rest_diff"] = (r["home_rest_days"].clip(upper=5) - r["away_rest_days"].clip(upper=5)).fillna(0)
        r["b2b_diff"] = r["home_b2b"] - r["away_b2b"]
        r["congestion_diff"] = r["home_games_last_7d"] - r["away_games_last_7d"]
    r["travel_diff_km"] = (r["away_travel_km"] - r["home_travel_km"]).fillna(0)
    return r


@functools.lru_cache(maxsize=64)
def _features_for(sport: str, home: str, away: str, neutral: bool, date_iso: str) -> tuple[pd.DataFrame, str]:
    games = load_games(sport)
    teams = load_teams(sport).set_index("id")
    if home not in teams.index or away not in teams.index or home == away:
        raise ValueError("choose two different valid teams")
    last_data = games.loc[games.status == "final", "game_date"].max()
    d = pd.Timestamp(date_iso)
    as_of_note = None
    if d <= last_data:
        d = last_data + pd.Timedelta(days=1)
    if d - last_data > pd.Timedelta(days=200):
        d = last_data + pd.Timedelta(days=2)
        as_of_note = f"No current-season data: team ratings are as of the last stored game ({last_data.date()})."
    season = int(games.loc[games.game_date <= d, "season"].max())
    hid = f"HYPO-{sport}-{home}-{away}"
    syn = {c: None for c in games.columns}
    syn.update(id=hid, league_id=sport, season=season, season_type="REG",
               week=int(games.loc[games.season == season, "week"].max() or 0) + 1 if sport == "NFL" else None,
               game_date=d, start_time_utc=pd.Timestamp(d).tz_localize("UTC") + pd.Timedelta(hours=18),
               home_team_id=home, away_team_id=away, neutral_site=bool(neutral), status="scheduled",
               venue_latitude=teams.loc[home, "latitude"], venue_longitude=teams.loc[home, "longitude"],
               roof=None, surface=None, extra={}, source="hypothetical")
    g2 = pd.concat([games, pd.DataFrame([syn])], ignore_index=True)
    if sport == "NFL":
        from .features.nfl import build_features
    else:
        from .features.nba import build_features
    X, _ = build_features(g2)
    return X[X.id == hid].copy(), as_of_note or f"Ratings use all games through {last_data.date()}."


def simulate_hypothetical(sport: str, home: str, away: str, neutral: bool = False, date: str | None = None,
                          overrides: dict | None = None, n_sims: int | None = None, seed: int = 2024,
                          save: bool = True) -> dict:
    versions = registry.active_versions(sport)
    if not versions or not {"home_win", "margin", "total"} <= set(versions):
        return {"status": "unavailable", "reason": f"no deployed {sport} champion models"}
    b = registry.load_bundle(versions["home_win"])
    row, note = _features_for(sport, home, away, bool(neutral), date or dt.date.today().isoformat())
    row = row.copy()
    applied = {}
    for k, v in (overrides or {}).items():
        if k not in OVERRIDABLE[sport]:
            raise ValueError(f"'{k}' cannot be overridden; allowed: {sorted(OVERRIDABLE[sport])}")
        lo, hi = OVERRIDABLE[sport][k]
        v = float(np.clip(float(v), lo, hi))
        row[k] = v
        applied[k] = v
    assumptions = []
    for k in list(applied):
        for a, b_ in (("home_", "away_"), ("away_", "home_")):
            if k.startswith(a):
                other = b_ + k[len(a):]
                if other in row and row[other].isna().all() and other not in applied:
                    row[other] = 0.0
                    assumptions.append(f"{other} unknown for a hypothetical game; set to 0 so the scenario difference is defined")
        if k.startswith(("home_inj", "away_inj")):
            for side in ("home_", "away_"):
                for c in ("inj_out", "inj_qb_out", "inj_ol_out"):
                    if row[side + c].isna().all() and side + c not in applied:
                        row[side + c] = 0.0
                        assumptions.append(f"{side + c} unknown (no injury report for a hypothetical game); set to 0")
    assumptions = sorted(set(assumptions))
    if "neutral" in applied:
        row["neutral_site"] = bool(applied["neutral"])
    row = _recompute_derived(sport, row)
    probs = {k: float(v[0]) for k, v in b.calibrated_probs(row).items()}
    margins = {k: float(v[0]) for k, v in b.reg_candidates("margin", row).items()}
    totals = {k: float(v[0]) for k, v in b.reg_candidates("total", row).items()}
    ch = {t: v.model_type for t, v in versions.items()}
    mm = registry.score_margin_model(ch)
    rm = np.asarray(b.resid[mm]["margin"], float)
    rt = np.asarray(b.resid[ch["total"]]["total"], float)
    n = min(len(rm), len(rt))
    s = get_settings()
    nmin = int(np.clip(n_sims or s.monte_carlo_min_sims, 1000, s.monte_carlo_max_sims))
    sim = run_monte_carlo_simulation(SimInputs(sport, margins[mm], totals[ch["total"]], rm[:n], rt[:n],
                                               0.0, probs[ch["home_win"]]),
                                     min_sims=nmin, max_sims=max(nmin, s.monte_carlo_max_sims) if n_sims is None else nmin,
                                     target_se=s.monte_carlo_target_se, seed=seed)
    from .agents.core import statistical_analysis_agent, ForecastContext  # reuse explanatory logic

    ctx = ForecastContext(sport, {"id": row.id.iloc[0], "home_team_id": home, "away_team_id": away,
                                  "season": int(row.season.iloc[0]), "game_date": row.game_date.iloc[0]},
                          row, row, {}, b, versions, None, "hypothetical", dt.datetime.now(dt.timezone.utc))
    stat = statistical_analysis_agent(ctx)
    out = {"status": "ok", "hypothetical": True, "sport": sport, "home_team_id": home, "away_team_id": away,
           "neutral": bool(neutral), "as_of": note, "overrides_applied": applied, "assumptions": assumptions,
           "champions": ch, "p_home_win": probs[ch["home_win"]], "prob_by_model": probs,
           "margin": margins[mm], "score_margin_model": mm, "total": totals[ch["total"]], "margin_by_model": margins,
           "total_by_model": totals, "simulation": sim,
           "team_profiles": stat.data.get("team_profile_pre_game"), "ratings": stat.data.get("ratings"),
           "key_advantages": stat.data.get("key_advantages"), "season_to_date": stat.data.get("season_to_date"),
           "note": "Virtual simulation for research. Not a forecast of a scheduled event and not stored as a prediction."}
    out = _jsonable(out)
    if save:
        with session_scope() as sess:
            r = SimulationResult(game_id=None, sport_id=sport, is_hypothetical=True, n_simulations=sim["n_simulations"],
                                 seed=seed, inputs={"home": home, "away": away, "neutral": bool(neutral), "overrides": applied},
                                 summary={k: out[k] for k in ("p_home_win", "margin", "total")} |
                                         {"p_home_win_sim": sim["p_home_win"], "n": sim["n_simulations"]})
            sess.add(r)
            sess.flush()
            out["simulation_id"] = r.id
    return out
