"""End-to-end operational pipeline.

Named entry points (as required by the specification):
fetch_sports_data, fetch_player_statistics, fetch_injury_reports, fetch_starting_lineups,
fetch_weather_data, fetch_historical_market_data, validate_data, build_model_features,
run_prediction_models, run_monte_carlo_simulation, calibrate_probabilities,
verify_prediction, save_prediction, collect_final_results, evaluate_model_performance,
backtest_model, train_challenger_model.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import logging
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select

from . import registry
from .agents.core import (
    ForecastContext,
    _jsonable,
    data_collection_agent,
    injury_news_agent,
    market_research_agent,
    matchup_agent,
    ml_agent,
    performance_optimization_agent,
    risk_agent,
    simulation_agent,
    statistical_analysis_agent,
    verification_agent,
)
from .backtest import backtest_model, fit_fold  # noqa: F401  (re-exported)
from .calibration import calibrate_probabilities  # noqa: F401  (re-exported)
from .config import get_settings
from .confidence import compute as compute_confidence
from .db.repo import read_df, upsert
from .db.schema import (
    Game,
    JobRun,
    ModelPerformance,
    Prediction,
    PredictionResult,
    SimulationResult,
    WeatherData,
)
from .db.session import session_scope
from .evaluation import brier, log_loss, paired_test, per_game_log_loss, prob_metrics, reliability
from .providers import PROVIDERS
from .providers.base import mark_failure
from .research import PROTOCOL, build_features, load_report
from .simulation import run_monte_carlo_simulation  # noqa: F401  (re-exported)
from .validation import validate_data  # noqa: F401  (re-exported)

log = logging.getLogger(__name__)
FRESHNESS_LIMITS_H = {"schedule_results": 26, "team_statistics": 24 * 8, "injury_report": 96, "weather": 6}
_FEATURE_CACHE: dict[str, tuple[dt.datetime, pd.DataFrame, dict]] = {}


# ---------------------------------------------------------------------------
# Job bookkeeping
# ---------------------------------------------------------------------------
class job:
    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        with session_scope() as s:
            r = JobRun(job=self.name, status="running")
            s.add(r)
            s.flush()
            self.id = r.id
        return self

    def __exit__(self, exc_type, exc, tb):
        with session_scope() as s:
            r = s.get(JobRun, self.id)
            r.finished_at = dt.datetime.now(dt.timezone.utc)
            r.status = "failed" if exc else "ok"
            r.error = f"{exc_type.__name__}: {exc}" if exc else None
            r.detail = _jsonable(getattr(self, "detail", None))
        return False


# ---------------------------------------------------------------------------
# Data collection
# ---------------------------------------------------------------------------
def fetch_sports_data(sport: str) -> dict:
    """Schedules, scores and team statistics for the current season."""
    if sport == "NFL":
        from .ingest import nfl

        try:
            out = nfl.refresh_current()
        except Exception as e:
            mark_failure("nflverse", str(e))
            raise
        out["cross_source"] = cross_verify_schedule(sport)
        return out
    if sport == "NBA":
        sd = PROVIDERS["sportsdataio"]
        if not sd.configured("NBA"):
            return {"status": "not_operational", "reason": "NBA current-season data requires SPORTSDATAIO_NBA_API_KEY (paid, non-trial)"}
        return ingest_sportsdataio_nba_day(dt.date.today())
    raise ValueError(sport)


def cross_verify_schedule(sport: str, days_ahead: int = 7) -> dict:
    """Compare upcoming events with the secondary provider (API-Sports) when configured."""
    ap = PROVIDERS["apisports"]
    if not ap.configured():
        return {"status": "not_configured"}
    today = dt.date.today()
    games = read_df(select(Game.id, Game.game_date, Game.home_team_id, Game.away_team_id, Game.extra)
                    .where(Game.league_id == sport, Game.status == "scheduled"))
    games["game_date"] = pd.to_datetime(games["game_date"]).dt.date
    games = games[(games.game_date >= today) & (games.game_date <= today + dt.timedelta(days=days_ahead))]
    results = {}
    for d in sorted(set(games.game_date)):
        try:
            sec = ap.games_by_date(sport, d)
        except Exception as e:
            return {"status": "failing", "error": str(e)}
        names = set()
        for gm in sec:
            teams = gm.get("teams", {})
            h = (teams.get("home") or {}).get("name", "")
            a = (teams.get("away") or {}).get("name", "")
            names.add((h.lower(), a.lower()))
        from .db.repo import load_teams

        tn = load_teams(sport).set_index("id")["name"].str.lower().to_dict()
        for g in games[games.game_date == d].itertuples():
            results[g.id] = (tn.get(g.home_team_id, ""), tn.get(g.away_team_id, "")) in names
    with session_scope() as s:
        for gid, ok in results.items():
            row = s.get(Game, gid)
            extra = dict(row.extra or {})
            extra["cross_source"] = {"apisports": bool(ok), "checked_at": dt.datetime.now(dt.timezone.utc).isoformat()}
            row.extra = extra
    return {"status": "ok", "checked": len(results), "matched": int(sum(results.values()))}


def ingest_sportsdataio_nba_day(day: dt.date) -> dict:  # pragma: no cover - requires credentials
    """Normalise SportsDataIO NBA games + team stats for one date into the canonical tables."""
    from .ingest.common import nba_team_id

    sd = PROVIDERS["sportsdataio"]
    games = sd.nba_games_by_date(day)
    stats = sd.nba_team_game_stats_by_date(day)
    now = dt.datetime.now(dt.timezone.utc)
    rows, trows = [], []
    for g in games:
        final = g.get("Status") in ("Final", "F/OT")
        rows.append({"id": f"NBA-SDIO-{g['GameID']}", "league_id": "NBA", "season": int(g["Season"]) - 1,
                     "season_type": "POST" if g.get("SeasonType") == 3 else "REG",
                     "start_time_utc": pd.Timestamp(g["DateTimeUTC"], tz="UTC").to_pydatetime() if g.get("DateTimeUTC") else None,
                     "game_date": pd.Timestamp(g["Day"]).date(), "home_team_id": nba_team_id(g["HomeTeam"]),
                     "away_team_id": nba_team_id(g["AwayTeam"]), "neutral_site": bool(g.get("NeutralVenue")),
                     "status": "final" if final else "scheduled",
                     "home_score": g.get("HomeTeamScore") if final else None,
                     "away_score": g.get("AwayTeamScore") if final else None,
                     "extra": {"sdio_game_id": g["GameID"]}, "source": "sportsdataio",
                     "source_updated_at": pd.Timestamp(g["Updated"]).to_pydatetime() if g.get("Updated") else None,
                     "retrieved_at": now})
    for t in stats:
        trows.append({"game_id": f"NBA-SDIO-{t['GameID']}", "team_id": nba_team_id(t["Team"]),
                      "stats": {"min": t.get("Minutes"), "fgm": t.get("FieldGoalsMade"), "fga": t.get("FieldGoalsAttempted"),
                                "fg3m": t.get("ThreePointersMade"), "fg3a": t.get("ThreePointersAttempted"),
                                "ftm": t.get("FreeThrowsMade"), "fta": t.get("FreeThrowsAttempted"),
                                "oreb": t.get("OffensiveRebounds"), "dreb": t.get("DefensiveRebounds"),
                                "reb": t.get("Rebounds"), "ast": t.get("Assists"), "tov": t.get("Turnovers"),
                                "stl": t.get("Steals"), "blk": t.get("BlockedShots"), "pf": t.get("PersonalFouls"),
                                "pts": t.get("Points")}, "source": "sportsdataio", "retrieved_at": now})
    with session_scope() as s:
        upsert(s, Game, rows, ["id"])
        from .db.schema import TeamStatistics

        upsert(s, TeamStatistics, [r for r in trows if r["stats"]["pts"] is not None], ["game_id", "team_id", "source"])
    return {"games": len(rows), "team_stats": len(trows)}


def fetch_player_statistics(sport: str) -> dict:
    if sport == "NFL":
        from .ingest import nfl

        sched = PROVIDERS["nflverse"].schedule()
        return nfl.ingest_player_stats([int(sched["season"].max())])
    return {"status": "not_operational", "reason": "NBA current-season player stats require SPORTSDATAIO_API_KEY"}


def fetch_injury_reports(sport: str) -> dict:
    if sport == "NFL":
        from .ingest import nfl

        sched = PROVIDERS["nflverse"].schedule()
        return nfl.ingest_injuries([int(sched["season"].max())])
    return {"status": "not_operational", "reason": "NBA injury reports require SPORTSDATAIO_API_KEY"}


def fetch_starting_lineups(sport: str) -> dict:
    """NFL: projected starting QBs come with the nflverse schedule (refreshed by fetch_sports_data);
    confirmed lineups/depth charts need SportsDataIO. NBA: SportsDataIO starting lineups."""
    sd = PROVIDERS["sportsdataio"]
    if sport == "NFL":
        return {"projected_qbs": "refreshed with schedule", "depth_charts": "configured" if sd.configured("NFL") else "not_configured"}
    if not sd.configured("NBA"):
        return {"status": "not_operational", "reason": "requires SPORTSDATAIO_API_KEY"}
    return {"lineups": len(sd.nba_starting_lineups_by_date(dt.date.today()))}  # pragma: no cover


def fetch_weather_data(sport: str, days_ahead: int = 7) -> dict:
    """Open-Meteo kickoff-hour forecast for upcoming outdoor NFL games (indoor sports: not applicable)."""
    if sport != "NFL":
        return {"status": "not_applicable", "reason": "indoor sport"}
    om = PROVIDERS["openmeteo"]
    now = pd.Timestamp.now(tz="UTC")
    g = read_df(select(Game).where(Game.league_id == "NFL", Game.status == "scheduled"))
    g["start_time_utc"] = pd.to_datetime(g["start_time_utc"], utc=True)
    g = g[(g.start_time_utc > now) & (g.start_time_utc < now + pd.Timedelta(days=days_ahead))]
    g = g[~g.roof.isin(["dome", "closed"])]
    rows, errors = [], []
    for r in g.itertuples():
        if r.venue_latitude is None or pd.isna(r.venue_latitude):
            errors.append(f"{r.id}: venue coordinates unknown")
            continue
        try:
            payload = om.forecast(r.venue_latitude, r.venue_longitude, r.start_time_utc.date())
            w = om.at_hour(payload, r.start_time_utc.to_pydatetime())
        except Exception as e:
            errors.append(f"{r.id}: {e}")
            continue
        if w:
            rows.append({"game_id": r.id, "kind": "forecast", "valid_time_utc": r.start_time_utc.floor("h").to_pydatetime(),
                         "temperature_c": w["temperature_c"], "wind_speed_kph": w["wind_speed_kph"],
                         "wind_direction_deg": w["wind_direction_deg"], "precipitation_mm": w["precipitation_mm"],
                         "humidity_pct": w["humidity_pct"], "source": "openmeteo",
                         "retrieved_at": dt.datetime.now(dt.timezone.utc)})
    with session_scope() as s:
        upsert(s, WeatherData, rows, ["game_id", "kind", "source", "valid_time_utc"])
    if errors and not rows:
        mark_failure("openmeteo", "; ".join(errors)[:1000])
    return {"forecasts": len(rows), "outdoor_games": int(len(g)), "errors": errors[:10]}


def fetch_historical_market_data(sport: str) -> dict:
    """Archived closing lines (nflverse, NFL) are ingested with the schedule. The Odds API historical
    snapshots require a paid plan and are fetched only when ODDS_API_KEY is configured."""
    oa = PROVIDERS["oddsapi"]
    out = {"nflverse_closing_lines": "ingested with schedule" if sport == "NFL" else "not available"}
    out["odds_api"] = "configured" if oa.configured() else "not_configured"
    return out


# ---------------------------------------------------------------------------
# Features / models
# ---------------------------------------------------------------------------
def build_model_features(sport: str, max_age_s: int = 600) -> tuple[pd.DataFrame, dict]:
    hit = _FEATURE_CACHE.get(sport)
    now = dt.datetime.now(dt.timezone.utc)
    if hit and (now - hit[0]).total_seconds() < max_age_s:
        return hit[1], hit[2]
    X, meta = build_features(sport)
    _FEATURE_CACHE[sport] = (now, X, meta)
    return X, meta


def invalidate_feature_cache() -> None:
    _FEATURE_CACHE.clear()


def live_season(sport: str, X: pd.DataFrame) -> int:
    return int(X["season"].max())


def deploy_champions(sport: str, n_trials: int = 15) -> dict:
    """Train the deployable bundle with the exact backtested protocol and register champions."""
    report = load_report(sport)
    if not report:
        raise RuntimeError(f"No backtest report for {sport}: run the backtest before deploying (never deploy untested models).")
    X, meta = build_model_features(sport, max_age_s=0)
    S = live_season(sport, X)
    fb, sp = fit_fold(X, meta, S, PROTOCOL[sport]["first_train"], n_trials)
    champs = {t: report["champions"][t] for t in ("home_win", "margin", "total")}
    ids = registry.save_bundle(fb, sport, "champion", champs, {"backtest_run_id": report["run_id"],
                                                                "selection": "complexity-ordered paired test, alpha=0.05"})
    return {"versions": ids, "live_season": S, "split_sizes": fb.trained_on}


def train_challenger_model(sport: str, n_trials: int = 15) -> dict:
    """Challenger = same model family retrained on the most recent data (train <= S-1, validate/calibrate
    on completed games of season S). It runs in shadow mode; promotion requires a statistically
    significant improvement on games it had not seen (see evaluate_model_performance)."""
    X, meta = build_model_features(sport, max_age_s=0)
    S = live_season(sport, X)
    done = X[(X.season == S) & X.home_score.notna()]
    if len(done) < 120:
        return {"status": "skipped", "reason": f"only {len(done)} completed games this season; need >=120 for validation/calibration"}
    Xc = X.copy()
    Xc.loc[Xc.season == S - 1, "season"] = S - 2  # shift so that S-1 joins training
    Xc.loc[(Xc.season == S) & Xc.home_score.notna(), "season"] = S - 1  # completed games become val/cal
    Xc.loc[(X.season == S) & X.home_score.isna(), "season"] = S
    report = load_report(sport)
    champs = {t: report["champions"][t] for t in ("home_win", "margin", "total")}
    fb, _ = fit_fold(Xc, meta, S, PROTOCOL[sport]["first_train"], n_trials)
    fb.season = S
    ids = registry.save_bundle(fb, sport, "challenger", champs, {"type": "recency_retrain", "completed_games_used": int(len(done))})
    return {"status": "ok", "versions": ids}


def run_prediction_models(bundle, row: pd.DataFrame) -> dict:
    return {"probabilities": {k: float(v[0]) for k, v in bundle.calibrated_probs(row).items()},
            "margin": {k: float(v[0]) for k, v in bundle.reg_candidates("margin", row).items()},
            "total": {k: float(v[0]) for k, v in bundle.reg_candidates("total", row).items()}}


# ---------------------------------------------------------------------------
# Live inputs, scenarios
# ---------------------------------------------------------------------------
def apply_live_inputs(sport: str, row: pd.DataFrame, game: dict) -> tuple[pd.DataFrame, dict]:
    row = row.copy()
    info: dict[str, Any] = {}
    if sport == "NFL" and row["outdoor"].iloc[0] == 1:
        w = read_df(select(WeatherData).where(WeatherData.game_id == game["id"], WeatherData.kind == "forecast")
                    .order_by(WeatherData.retrieved_at.desc()))
        if not w.empty:
            r = w.iloc[0]
            row["wind_speed_kph"], row["temperature_c"] = r.wind_speed_kph, r.temperature_c
            row["wind_kph_outdoor"] = r.wind_speed_kph
            row["cold_outdoor"] = float(r.temperature_c < 0)
            row["weather_missing"] = 0.0
            info["weather"] = {k: r[k] for k in ("temperature_c", "wind_speed_kph", "wind_direction_deg", "precipitation_mm",
                                                  "humidity_pct", "valid_time_utc", "retrieved_at")} | {"source": "openmeteo"}
            info["weather_age_h"] = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(r.retrieved_at)).total_seconds() / 3600
        else:
            info["weather"] = None
    return row, info


def questionable_play_rates() -> dict:
    """Empirical P(plays | listed Questionable) by position, from 2018+ reports vs weekly stats."""
    sql = ("select i.position, count(*) as n, sum(case when ps.player_id is not null then 1 else 0 end) as played "
           "from injuries i left join player_statistics ps on ps.player_id = i.player_id and ps.season = i.season "
           "and ps.week = i.week where i.league_id='NFL' and i.report_status='Questionable' and i.season >= 2018 "
           "and i.position in ('QB','RB','WR','TE') group by i.position")
    df = read_df(sql)
    return {r.position: {"n": int(r.n), "p_play": float(r.played / r.n)} for r in df.itertuples() if r.n > 30}


def lineup_scenarios(sport: str, ctx: ForecastContext) -> tuple[list | None, float | None, float | None]:
    """Mixture over availability of Questionable QB/RB/WR/TE (NFL). Returns scenarios, lineup certainty,
    max probability shift across scenarios (sensitivity)."""
    if sport != "NFL":
        return None, None, None
    inj = ctx.findings["injury_news"].data
    if not inj.get("official_report_published"):
        return None, 0.5, None
    rates = questionable_play_rates()
    listed = [p for p in inj.get("listed", []) if p.get("report_status") == "Questionable" and p.get("position") in rates]
    listed = sorted(listed, key=lambda p: {"QB": 0, "RB": 1, "WR": 2, "TE": 3}[p["position"]])[:4]
    certainty = 0.9
    for side in ("home", "away"):
        st = inj.get(f"{side}_qb_report_status")
        certainty -= {"Questionable": 0.25, "Doubtful": 0.5, "Out": 0.5}.get(st, 0.0)
    certainty -= 0.03 * len(listed)
    if not listed:
        return None, max(certainty, 0.0), 0.0
    b, base = ctx.bundle, ctx.row
    mname, tname = ctx.versions["margin"].model_type, ctx.versions["total"].model_type
    ch = ctx.versions["home_win"].model_type
    scen, probs = [], []
    import itertools

    for combo in itertools.product([True, False], repeat=len(listed)):
        p = 1.0
        r = base.copy()
        for plays, pl in zip(combo, listed):
            p *= rates[pl["position"]]["p_play"] if plays else 1 - rates[pl["position"]]["p_play"]
            if not plays:
                side = "home" if pl["team_id"] == ctx.game["home_team_id"] else "away"
                for c in ("inj_out",) + (("inj_qb_out",) if pl["position"] == "QB" else ()):
                    r[f"{side}_{c}"] = r[f"{side}_{c}"].fillna(0) + 1
                if pl["position"] == "QB":
                    r[f"{side}_qb_changed"] = 1.0
        for c in ("inj_out", "inj_qb_out", "inj_ol_out", "qb_changed"):
            if f"d_{c}" in r:
                r[f"d_{c}"] = r[f"home_{c}"] - r[f"away_{c}"]
        mm = float(b.reg_candidates("margin", r)[mname][0])
        mt = float(b.reg_candidates("total", r)[tname][0])
        pr = float(b.calibrated_probs(r)[ch][0])
        scen.append((p, mm, mt))
        probs.append(pr)
    shift = float(max(probs) - min(probs))
    return scen, max(certainty, 0.0), shift


def tie_after_regulation_prob() -> float:
    df = read_df("select home_score, away_score, overtime from games where league_id='NFL' and status='final' "
                 "and season >= 2012 and season_type='REG'")
    ot = df[df.overtime == True]  # noqa: E712
    return float((ot.home_score == ot.away_score).mean()) if len(ot) else 0.0


# ---------------------------------------------------------------------------
# Forecast
# ---------------------------------------------------------------------------
def verify_prediction(ctx: ForecastContext):
    return verification_agent(ctx)


def forecast_game(sport: str, game_id: str, stage: str = "manual", save: bool = True, explain: bool = True) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    versions = registry.active_versions(sport)
    if not versions or not {"home_win", "margin", "total"} <= set(versions):
        return _insufficient(sport, game_id, stage, ["no deployed champion models for this sport"], save=False)
    bundle = registry.load_bundle(versions["home_win"])
    chal_v = registry.active_versions(sport, "challenger")
    challenger = registry.load_bundle(chal_v["home_win"]) if chal_v.get("home_win") else None
    X, meta = build_model_features(sport)
    sel = X[X.id == game_id]
    with session_scope() as s:
        g = s.get(Game, game_id)
        if g is None:
            return _insufficient(sport, game_id, stage, ["event not found in schedule"], save=False)
        game = {c.name: getattr(g, c.name) for c in Game.__table__.columns}
    if sel.empty:
        return _insufficient(sport, game_id, stage, ["no feature row for event"], save=False)
    row, live_info = apply_live_inputs(sport, sel, game)
    ctx = ForecastContext(sport, game, X, row, meta, bundle, versions, load_report(sport), stage, now,
                          challenger=challenger, live_inputs=live_info)
    xs = (game.get("extra") or {}).get("cross_source")
    ctx.outputs["cross_source"] = None if not xs else bool(xs.get("apisports"))
    ctx.outputs["tie_after_regulation_prob"] = tie_after_regulation_prob() if sport == "NFL" else 0.0
    for agent in (data_collection_agent, statistical_analysis_agent, injury_news_agent, matchup_agent, ml_agent):
        fnd = agent(ctx)
        ctx.findings[fnd.agent] = fnd
    scen, certainty, shift = lineup_scenarios(sport, ctx)
    ctx.outputs["lineup_certainty"], ctx.outputs["sensitivity_max_shift"] = certainty, shift
    ctx.findings["simulation"] = simulation_agent(ctx, scen)
    ctx.findings["historical_market_research"] = market_research_agent(ctx)
    ctx.findings["risk_uncertainty"] = risk_agent(ctx)
    ctx.findings["independent_verification"] = verify_prediction(ctx)
    return decide_and_publish(ctx, save=save, explain=explain)


@functools.lru_cache(maxsize=8)
def _pooled_champion_stats(path: str | None, champion: str) -> dict | None:
    """Brier skill and ECE of the champion over ALL out-of-sample backtest games (thousands of games;
    a single season is too small for a stable calibration-error estimate)."""
    if not path:
        return None
    try:
        pg = pd.read_parquet(path)
    except Exception:
        return None
    d = pg[(pg.target == "home_win") & (pg.model == champion) & (pg.actual != 0.5)]
    if len(d) < 200:
        return None
    m = prob_metrics(d.pred.values, d.actual.values)
    return {"brier_skill": m["brier_skill_vs_climatology"], "ece": m["ece"], "n": m["n"]}


def _confidence(ctx: ForecastContext) -> dict:
    rep = ctx.report or {}
    ch = ctx.versions["home_win"].model_type
    skill = ece = None
    pooled = _pooled_champion_stats(rep.get("per_game_path"), ch) if rep else None
    if pooled:
        skill, ece = pooled["brier_skill"], pooled["ece"]
    fresh = dict(ctx.findings["data_collection"].data.get("freshness_hours", {}))
    inj = ctx.findings["injury_news"].data
    if "report_age_hours" in inj:
        fresh["injury_report"] = inj["report_age_hours"]
    if ctx.live_inputs.get("weather_age_h") is not None:
        fresh["weather"] = ctx.live_inputs["weather_age_h"]
    r = ctx.row.iloc[0]
    return compute_confidence({
        "completeness": ctx.findings["risk_uncertainty"].data["completeness"],
        "freshness_hours": fresh, "freshness_limits": FRESHNESS_LIMITS_H,
        "backtest_skill": skill, "holdout_ece": ece,
        "min_games": r.get("min_games_played"), "games_for_full": 6 if ctx.sport == "NFL" else 20,
        "lineup_certainty": ctx.outputs.get("lineup_certainty"),
        "model_prob_sd": ctx.findings["machine_learning"].data["agreement"]["prob_sd"],
        "sensitivity_max_shift": ctx.outputs.get("sensitivity_max_shift"),
        "mc_se": ctx.findings["simulation"].data.get("mc_standard_error", {}).get("p_home_win"),
        "cross_source": ctx.outputs.get("cross_source"),
    })


def template_explanation(fc: dict) -> str:
    w = fc["projected_winner"]
    code = lambda t: str(t).split("-", 1)[-1]  # noqa: E731
    p = fc["probabilities"]
    s = fc["projected_score"]
    adv = fc.get("key_statistical_advantages", [])[:2]
    advs = "; ".join(f"{a['feature']} ({a['contribution_pts']:+.1f} pts toward {code(a['favors'])})" for a in adv)
    return (f"The champion model gives {code(w['team_id'])} a {100*w['probability']:.1f}% win probability. "
            f"Simulated median score {code(fc['home_team_id'])} {s['median']['home']:.0f} – {code(fc['away_team_id'])} {s['median']['away']:.0f} "
            f"(80% margin interval {s['margin_interval_80'][0]:+.0f} to {s['margin_interval_80'][1]:+.0f}). "
            f"Largest validated factors: {advs or 'n/a'}. Research confidence: {fc['research_confidence']['label']}. "
            "This is a probability estimate, not a guaranteed outcome.")


def decide_and_publish(ctx: ForecastContext, save: bool = True, explain: bool = True) -> dict:
    ver = ctx.findings["independent_verification"]
    ml, sim = ctx.findings["machine_learning"].data, ctx.findings["simulation"].data
    g = ctx.game
    critical = [fl["message"] for fl in ver.flags if fl["severity"] == "critical"]
    if critical or ver.status == "fail":
        return _insufficient(ctx.sport, g["id"], ctx.stage, critical, ctx=ctx, save=save)
    p_home = ml["p_home_win"]
    conf = _confidence(ctx)
    payload = {
        "status": "published", "sport": ctx.sport, "league": ctx.sport, "game_id": g["id"],
        "matchup": f"{g['away_team_id']} @ {g['home_team_id']}" + (" (neutral site)" if g.get("neutral_site") else ""),
        "home_team_id": g["home_team_id"], "away_team_id": g["away_team_id"],
        "event_time_utc": g.get("start_time_utc"), "venue": g.get("venue_name"), "stage": ctx.stage,
        "projected_winner": {"team_id": g["home_team_id"] if p_home >= 0.5 else g["away_team_id"],
                             "probability": max(p_home, 1 - p_home)},
        "probabilities": {"home_win": p_home, "away_win": 1 - p_home - (sim.get("p_tie") or 0) if ctx.sport == "NFL" else 1 - p_home,
                          "tie": sim.get("p_tie") if ctx.sport == "NFL" else 0.0,
                          "simulation_home_win": sim.get("p_home_win"),
                          "source": f"calibrated champion ({ml['champions']['home_win']}, {ml.get('calibration_method')})"},
        "projected_score": {"mean": sim["expected_score"], "median": sim["median_score"],
                            "home_interval_80": sim["home_score_interval_80"], "away_interval_80": sim["away_score_interval_80"],
                            "margin": ml["champion_margin"], "total": ml["champion_total"],
                            "margin_interval_80": sim["margin"]["interval_80"], "margin_interval_95": sim["margin"]["interval_95"],
                            "total_interval_80": sim["total"]["interval_80"], "total_interval_95": sim["total"]["interval_95"]},
        "projected_team_performance": ctx.findings["statistical_analysis"].data.get("team_profile_pre_game"),
        "projected_player_performance": _player_projections(ctx),
        "research_confidence": conf,
        "key_statistical_advantages": ctx.findings["statistical_analysis"].data.get("key_advantages", []),
        "injuries": ctx.findings["injury_news"].data,
        "matchup_factors": ctx.findings["matchup"].data,
        "model_agreement": ml["agreement"] | {"by_model": ml["prob_by_model"]},
        "risks": ctx.findings["risk_uncertainty"].flags + ver.flags,
        "data_freshness": ctx.findings["data_collection"].data.get("freshness_hours"),
        "weather": ctx.live_inputs.get("weather"),
        "sources": sum((f.sources for f in ctx.findings.values()), []),
        "model_versions": {t: v.id for t, v in ctx.versions.items()},
        "simulation": {k: sim[k] for k in ("n_simulations", "mc_standard_error", "margin_distribution", "total_histogram",
                                           "scenarios", "notes", "seed")},
        "agents": {k: v.to_dict() for k, v in ctx.findings.items()},
        "shadow_challenger": ml.get("shadow_challenger"),
        "prediction_timestamp": ctx.now.isoformat(),
        "disclaimer": "Research forecast for analytics and simulation only. No outcome is guaranteed. No wagering.",
    }
    payload["explanation"] = template_explanation(payload)
    if explain:
        from .providers.llm import AnthropicProvider

        facts = {k: payload[k] for k in ("matchup", "projected_winner", "probabilities", "projected_score",
                                          "key_statistical_advantages")} | {"confidence": conf["label"]}
        llm = AnthropicProvider().explain(_jsonable(facts))
        if llm:
            payload["explanation_llm"] = llm
    payload = _jsonable(payload)
    if save:
        save_prediction(ctx, payload, "published")
    return payload


def _player_projections(ctx: ForecastContext) -> list[dict]:
    from .players import project_for_game
    from .research import reports_dir

    p = reports_dir() / f"{ctx.sport}_players.json"
    val = json.loads(p.read_text()) if p.exists() else None
    try:
        return project_for_game(ctx.sport, [ctx.game["home_team_id"], ctx.game["away_team_id"]],
                                pd.Timestamp(ctx.game["game_date"]), val)
    except Exception as e:  # projections are supplementary; never block the forecast
        log.warning("player projections failed: %s", e)
        return []


def _insufficient(sport, game_id, stage, reasons, ctx: ForecastContext | None = None, save: bool = True) -> dict:
    payload = {"status": "INSUFFICIENT VERIFIED DATA", "sport": sport, "game_id": game_id, "stage": stage,
               "reasons": reasons, "prediction_timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
    if ctx is not None:
        payload["agents"] = {k: v.to_dict() for k, v in ctx.findings.items()}
        payload["matchup"] = f"{ctx.game['away_team_id']} @ {ctx.game['home_team_id']}"
        payload["event_time_utc"] = ctx.game.get("start_time_utc")
        if save:
            save_prediction(ctx, _jsonable(payload), "insufficient_data")
    return _jsonable(payload)


def save_prediction(ctx: ForecastContext, payload: dict, status: str) -> str:
    g = ctx.game
    start = g.get("start_time_utc")
    if start is not None and pd.Timestamp(start) <= pd.Timestamp(ctx.now):
        raise RuntimeError("refusing to store a live prediction for an event that has already started")
    inputs = ctx.row.drop(columns=[c for c in ctx.row.columns if c in ("home_score", "away_score")]).iloc[0].to_dict()
    digest = hashlib.sha256(json.dumps(_jsonable(inputs), sort_keys=True, default=str).encode()).hexdigest()
    pub = status == "published"
    with session_scope() as s:
        pr = Prediction(
            game_id=g["id"], sport_id=ctx.sport, kind="live", stage=ctx.stage, status=status,
            model_version_id=ctx.versions["home_win"].id if ctx.versions.get("home_win") else None,
            input_data_version=digest, event_start_utc=start,
            projected_winner_team_id=payload.get("projected_winner", {}).get("team_id") if pub else None,
            prob_home_win=payload["probabilities"]["home_win"] if pub else None,
            prob_away_win=payload["probabilities"]["away_win"] if pub else None,
            prob_tie=payload["probabilities"].get("tie") if pub else None,
            proj_home_score=payload["projected_score"]["mean"]["home"] if pub else None,
            proj_away_score=payload["projected_score"]["mean"]["away"] if pub else None,
            proj_margin=payload["projected_score"]["margin"] if pub else None,
            proj_total=payload["projected_score"]["total"] if pub else None,
            research_confidence=payload["research_confidence"]["score"] if pub else None,
            confidence_label=payload["research_confidence"]["label"] if pub else None,
            payload=payload, verification=payload.get("agents", {}).get("independent_verification"))
        s.add(pr)
        s.flush()
        pid = pr.id
        if pub:
            sim = ctx.findings["simulation"].data
            s.add(SimulationResult(prediction_id=pid, game_id=g["id"], sport_id=ctx.sport, is_hypothetical=False,
                                   n_simulations=sim["n_simulations"], seed=sim["seed"],
                                   inputs={"mu_margin": payload["projected_score"]["margin"],
                                           "mu_total": payload["projected_score"]["total"],
                                           "scenarios": sim.get("scenarios")},
                                   summary=_jsonable({k: v for k, v in sim.items() if k != "margin_distribution"})))
    payload["prediction_id"] = pid
    return pid


# ---------------------------------------------------------------------------
# Results & performance
# ---------------------------------------------------------------------------
def collect_final_results(sport: str | None = None) -> dict:
    q = ("select p.id, p.game_id, p.prob_home_win, p.proj_margin, p.proj_total, g.home_score, g.away_score, g.source "
         "from predictions p join games g on g.id = p.game_id left join prediction_results r on r.prediction_id = p.id "
         "where r.id is null and p.status = 'published' and g.status = 'final'")
    df = read_df(q + (f" and p.sport_id = '{sport}'" if sport in ("NFL", "NBA") else ""))
    rows = []
    for r in df.itertuples():
        hw = 1.0 if r.home_score > r.away_score else (0.0 if r.home_score < r.away_score else 0.5)
        p = r.prob_home_win
        rows.append({"prediction_id": r.id, "home_score": int(r.home_score), "away_score": int(r.away_score),
                     "home_won": hw, "correct_winner": None if hw == 0.5 else bool((p > 0.5) == (hw == 1)),
                     "brier": float((p - hw) ** 2), "log_loss": float(per_game_log_loss([p], [hw])[0]),
                     "margin_error": float(r.proj_margin - (r.home_score - r.away_score)) if r.proj_margin is not None else None,
                     "total_error": float(r.proj_total - (r.home_score + r.away_score)) if r.proj_total is not None else None,
                     "result_source": r.source})
    with session_scope() as s:
        upsert(s, PredictionResult, rows, ["prediction_id"])
    return {"evaluated": len(rows)}


def _final_live(sport: str | None) -> pd.DataFrame:
    """One prediction per game: the latest published live prediction before the event started."""
    q = ("select p.id, p.game_id, p.sport_id, p.kind, p.created_at, p.prob_home_win, p.research_confidence, "
         "p.confidence_label, p.model_version_id, r.home_won, r.brier, r.log_loss, r.margin_error, r.total_error, p.payload "
         "from predictions p join prediction_results r on r.prediction_id = p.id where p.status='published'")
    df = read_df(q)
    if sport:
        df = df[df.sport_id == sport]
    if df.empty:
        return df
    df = df.sort_values("created_at").groupby(["kind", "game_id"]).tail(1)
    return df


def performance_summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"n": 0}
    d = df[df.home_won != 0.5]
    out = prob_metrics(d.prob_home_win.values, d.home_won.values) if len(d) else {"n": 0}
    out["mae_margin"] = float(df.margin_error.abs().mean()) if df.margin_error.notna().any() else None
    out["rmse_margin"] = float(np.sqrt((df.margin_error ** 2).mean())) if df.margin_error.notna().any() else None
    out["mae_total"] = float(df.total_error.abs().mean()) if df.total_error.notna().any() else None
    out["rmse_total"] = float(np.sqrt((df.total_error ** 2).mean())) if df.total_error.notna().any() else None
    out["reliability"] = reliability(d.prob_home_win.values, d.home_won.values) if len(d) else None
    return out


def evaluate_model_performance(sport: str | None = None, persist: bool = True) -> dict:
    df = _final_live(sport)
    res: dict[str, Any] = {}
    for kind in ("live", "backtest"):
        dk = df[df.kind == kind] if not df.empty else df
        k: dict[str, Any] = {"overall": performance_summary(dk)}
        if not dk.empty:
            k["by_sport"] = {s: performance_summary(x) for s, x in dk.groupby("sport_id")}
            k["by_confidence"] = {c: performance_summary(x) for c, x in dk.groupby("confidence_label")}
            dk = dk.assign(month=pd.to_datetime(dk.created_at, utc=True).dt.strftime("%Y-%m"))
            if kind == "backtest":
                dk = dk.assign(month=dk.payload.map(lambda p: str((p or {}).get("season", "")) if isinstance(p, dict) else ""))
            k["rolling"] = [{"period": m, **{kk: vv for kk, vv in performance_summary(x).items() if kk != "reliability"}}
                            for m, x in dk.groupby("month")]
        res[kind] = k
    # champion vs shadow challenger on live games (unseen by both at prediction time)
    res["challenger"] = compare_challenger(df[df.kind == "live"] if not df.empty else df)
    agent = performance_optimization_agent(res["live"]["overall"], load_report(sport) if sport else None, res["challenger"])
    res["optimization"] = agent.to_dict()
    if persist:
        with session_scope() as s:
            for kind in ("live", "backtest"):
                ov = res[kind]["overall"]
                if ov.get("n"):
                    s.add(ModelPerformance(sport_id=sport or "ALL", kind=kind, window="all", n=ov["n"],
                                           metrics=_jsonable({k: v for k, v in ov.items() if k != "reliability"})))
    return _jsonable(res)


def compare_challenger(live: pd.DataFrame, min_games: int = 100, alpha: float = 0.05) -> dict | None:
    if live is None or live.empty:
        return None
    rows = []
    for r in live.itertuples():
        sc = (r.payload or {}).get("shadow_challenger") if isinstance(r.payload, dict) else None
        ch = ((r.payload or {}).get("probabilities") or {}).get("source", "") if isinstance(r.payload, dict) else ""
        if not sc or r.home_won == 0.5:
            continue
        name = ch.split("(")[1].split(",")[0] if "(" in ch else None
        if name and name in sc:
            rows.append((r.prob_home_win, sc[name], r.home_won))
    if not rows:
        return {"n": 0, "promote": False, "reason": "no shadow predictions yet"}
    a = np.array(rows)
    t = paired_test(per_game_log_loss(a[:, 0], a[:, 2]), per_game_log_loss(a[:, 1], a[:, 2]))
    promote = len(a) >= min_games and t["p_value"] < alpha and t["mean_diff"] > 0
    return {"n": int(len(a)), "champion_log_loss": log_loss(a[:, 0], a[:, 2]), "challenger_log_loss": log_loss(a[:, 1], a[:, 2]),
            "champion_brier": brier(a[:, 0], a[:, 2]), "challenger_brier": brier(a[:, 1], a[:, 2]), "test": t,
            "promote": bool(promote),
            "reason": (f"challenger better on {len(a)} unseen games (p={t['p_value']:.3f})" if promote else
                       f"keep champion (n={len(a)}, need >={min_games} and p<{alpha})")}


def promote_challenger_if_justified(sport: str) -> dict:
    res = evaluate_model_performance(sport, persist=False)
    c = res.get("challenger") or {}
    if not c.get("promote"):
        return {"promoted": False, "reason": c.get("reason", "no evidence")}
    chal = registry.active_versions(sport, "challenger")
    out = {}
    for target, v in chal.items():
        out[target] = registry.rollback(v.id)  # re-uses the promotion path: retires champion, activates version
    return {"promoted": True, "versions": out, "evidence": c}


# ---------------------------------------------------------------------------
# Backtest history publication (kept separate from live predictions: kind='backtest')
# ---------------------------------------------------------------------------
def publish_backtest_history(sport: str) -> dict:
    rep = load_report(sport)
    if not rep:
        return {"status": "no_report"}
    pg = pd.read_parquet(rep["per_game_path"])
    champs = rep["champions"]
    hw = pg[(pg.target == "home_win") & (pg.model == champs["home_win"]["champion"])][["game_id", "season", "pred", "actual"]]
    mg = pg[(pg.target == "margin") & (pg.model == champs["margin"]["champion"])][["game_id", "pred"]].rename(columns={"pred": "pm"})
    tt = pg[(pg.target == "total") & (pg.model == champs["total"]["champion"])][["game_id", "pred"]].rename(columns={"pred": "pt"})
    d = hw.merge(mg, on="game_id").merge(tt, on="game_id")
    games = read_df(select(Game.id, Game.home_team_id, Game.away_team_id, Game.home_score, Game.away_score,
                           Game.start_time_utc).where(Game.league_id == sport))
    d = d.merge(games, left_on="game_id", right_on="id")
    existing = set(read_df(f"select game_id from predictions where kind='backtest' and sport_id='{sport}'").game_id)
    d = d[~d.game_id.isin(existing)]
    now = dt.datetime.now(dt.timezone.utc)
    preds, results = [], []
    import uuid

    for r in d.itertuples():
        pid = str(uuid.uuid4())
        hs, as_ = (r.pt + r.pm) / 2, (r.pt - r.pm) / 2
        preds.append({"id": pid, "game_id": r.game_id, "sport_id": sport, "kind": "backtest", "stage": "backtest",
                      "status": "published", "model_version_id": f"backtest:{rep['run_id']}",
                      "input_data_version": rep["run_id"], "created_at": now, "event_start_utc": r.start_time_utc,
                      "projected_winner_team_id": r.home_team_id if r.pred >= 0.5 else r.away_team_id,
                      "prob_home_win": float(r.pred), "prob_away_win": float(1 - r.pred), "proj_margin": float(r.pm),
                      "proj_total": float(r.pt), "proj_home_score": float(hs), "proj_away_score": float(as_),
                      "payload": {"kind": "backtest", "season": int(r.season), "run_id": rep["run_id"],
                                  "models": {t: champs[t]["champion"] for t in champs},
                                  "note": "Walk-forward backtest prediction (generated after the fact from point-in-time data); "
                                          "not a live pre-event forecast."}})
        hwv = float(r.actual)
        results.append({"prediction_id": pid, "home_score": int(r.home_score), "away_score": int(r.away_score),
                        "home_won": hwv, "correct_winner": None if hwv == 0.5 else bool((r.pred > 0.5) == (hwv == 1)),
                        "brier": float((r.pred - hwv) ** 2), "log_loss": float(per_game_log_loss([r.pred], [hwv])[0]),
                        "margin_error": float(r.pm - (r.home_score - r.away_score)),
                        "total_error": float(r.pt - (r.home_score + r.away_score)), "result_source": "backtest"})
    with session_scope() as s:
        upsert(s, Prediction, preds, ["id"])
        upsert(s, PredictionResult, results, ["prediction_id"])
    return {"inserted": len(preds)}


# ---------------------------------------------------------------------------
# Scheduled stages
# ---------------------------------------------------------------------------
STAGES = [("t-15m", 0.25), ("t-1h", 1.0), ("t-3h", 3.0)]


def upcoming_games(sport: str, hours: float = 24 * 7) -> pd.DataFrame:
    g = read_df(select(Game.id, Game.start_time_utc, Game.home_team_id, Game.away_team_id, Game.week, Game.season,
                       Game.game_date, Game.venue_name).where(Game.league_id == sport, Game.status == "scheduled"))
    if g.empty:
        return g
    g["start_time_utc"] = pd.to_datetime(g["start_time_utc"], utc=True)
    now = pd.Timestamp.now(tz="UTC")
    return g[(g.start_time_utc > now) & (g.start_time_utc <= now + pd.Timedelta(hours=hours))].sort_values("start_time_utc")


def run_stage_predictions(sport: str, stage: str | None = None) -> dict:
    """Called every 15 minutes: publishes t-3h / t-1h / t-15m refreshes when a game enters that window;
    with stage='morning' it forecasts every game in the next 7 days."""
    out = []
    now = pd.Timestamp.now(tz="UTC")
    games = upcoming_games(sport, 24 * 7 if stage == "morning" else 3.25)
    done = read_df("select game_id, stage from predictions where kind='live'")
    have = set(zip(done.game_id, done.stage)) if not done.empty else set()
    for g in games.itertuples():
        hrs = (g.start_time_utc - now).total_seconds() / 3600
        st = stage if stage == "morning" else next((name for name, h in STAGES if hrs <= h), None)
        if st is None or (g.id, st) in have:
            continue
        if st in ("t-1h", "t-15m"):
            fetch_injury_reports(sport)
        try:
            fc = forecast_game(sport, g.id, stage=st)
            out.append({"game_id": g.id, "stage": st, "status": fc.get("status")})
        except Exception as e:
            log.exception("forecast failed for %s", g.id)
            out.append({"game_id": g.id, "stage": st, "status": "error", "error": str(e)})
    return {"forecasts": out}


__all__ = [n for n in dir() if not n.startswith("_")] + ["calibrate_probabilities", "backtest_model",
                                                         "run_monte_carlo_simulation", "validate_data"]
