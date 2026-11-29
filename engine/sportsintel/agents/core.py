"""Multi-agent research layer.

Each agent works from the shared, verified data store and returns a
structured Finding. Agents do not vote: the central decision engine uses
the champion model's calibrated output and treats agents as evidence and
challenges. Agreement between agents that read the same underlying data is
explicitly NOT counted as independent confirmation.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ..db.repo import read_df
from ..db.session import get_engine


@dataclass
class Finding:
    agent: str
    status: str = "ok"  # ok | warning | fail
    summary: str = ""
    data: dict = field(default_factory=dict)
    flags: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)

    def flag(self, code: str, severity: str, message: str) -> None:
        self.flags.append({"code": code, "severity": severity, "message": message})
        if severity == "critical":
            self.status = "fail"
        elif severity == "warning" and self.status == "ok":
            self.status = "warning"

    def to_dict(self) -> dict:
        return {"agent": self.agent, "status": self.status, "summary": self.summary, "data": _jsonable(self.data),
                "flags": self.flags, "sources": self.sources}


def _jsonable(x: Any):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if (isinstance(x, float) and math.isnan(x)) or (isinstance(x, np.floating) and np.isnan(x)) else float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if x is pd.NaT:
        return None
    if isinstance(x, (pd.Timestamp, dt.datetime, dt.date)):
        return None if pd.isna(x) else x.isoformat()
    return x


@dataclass
class ForecastContext:
    sport: str
    game: dict
    X_all: pd.DataFrame
    row: pd.DataFrame  # single-row features (point-in-time, live inputs applied)
    meta: dict
    bundle: Any
    versions: dict
    report: dict | None
    stage: str
    now: dt.datetime
    challenger: Any = None
    live_inputs: dict = field(default_factory=dict)
    findings: dict[str, Finding] = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)


def _score_margin(champs) -> str:
    from ..registry import score_margin_model

    return score_margin_model(champs)


def _q(sql: str, params: dict) -> pd.DataFrame:
    if get_engine().dialect.name == "sqlite":
        from sqlalchemy import text

        for k in params:
            sql = sql.replace(f"%({k})s", f":{k}")
        return read_df(text(sql), params)
    return read_df(sql, params)


def _hours_since(ts) -> float | None:
    if ts is None or (isinstance(ts, float) and math.isnan(ts)) or pd.isna(ts):
        return None
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    return float((pd.Timestamp.now(tz="UTC") - t).total_seconds() / 3600)


# ---------------------------------------------------------------------------
# Agent 1 — Data collection (freshness / provenance of every input)
# ---------------------------------------------------------------------------
def data_collection_agent(ctx: ForecastContext) -> Finding:
    f = Finding("data_collection")
    g = ctx.game
    src = _q("select id, status, last_success_at, last_error_at, last_error, configured from data_sources", {})
    src_map = {r.id: r for r in src.itertuples()}
    primary = "nflverse" if ctx.sport == "NFL" else "sportsdataio"
    p = src_map.get(primary)
    fresh = {}
    if p is not None:
        fresh["schedule_results"] = _hours_since(p.last_success_at)
        f.sources.append({"source": primary, "role": "schedule/results/stats", "last_success_at": p.last_success_at})
        if p.status == "failing":
            f.flag("primary_source_failing", "critical", f"{primary} last refresh failed: {p.last_error}")
    ts = _q("select max(ts.retrieved_at) as r from team_statistics ts join games g on g.id = ts.game_id "
            "where g.league_id = %(lg)s and g.season = %(s)s", {"lg": ctx.sport, "s": int(g["season"])})
    fresh["team_statistics"] = _hours_since(ts.r.iloc[0]) if not ts.empty else None
    # every team's most recent completed game must have box-score stats in the store
    for side in ("home", "away"):
        tid = g[f"{side}_team_id"]
        last = _q("select g.id, g.game_date, (select count(*) from team_statistics t where t.game_id = g.id and t.team_id = %(t)s) as has "
                  "from games g where (g.home_team_id = %(t)s or g.away_team_id = %(t)s) and g.status = 'final' "
                  "and g.game_date < %(d)s order by g.game_date desc limit 1", {"t": tid, "d": pd.Timestamp(g["game_date"]).date()})
        if not last.empty and int(last.has.iloc[0]) == 0:
            f.flag("latest_game_stats_missing", "warning", f"{tid}: stats for last game {last.id.iloc[0]} not yet available")
        f.data[f"{side}_last_completed_game"] = None if last.empty else str(last.id.iloc[0])
    f.data["freshness_hours"] = fresh
    f.data["sources_configured"] = {r.id: bool(r.configured) for r in src.itertuples()}
    f.summary = f"inputs refreshed; schedule age {fresh.get('schedule_results') or 0:.1f}h"
    return f


# ---------------------------------------------------------------------------
# Agent 2 — Statistical analysis
# ---------------------------------------------------------------------------
def statistical_analysis_agent(ctx: ForecastContext) -> Finding:
    f = Finding("statistical_analysis")
    r = ctx.row.iloc[0]
    g = ctx.game
    keys = {"NFL": ["ewm_pts_for", "ewm_pts_against", "ewm_margin", "ewm_opp_adj_margin", "ewm_off_epa_play",
                    "ewm_def_epa_play", "ewm_off_ypp", "ewm_def_ypp", "ewm_off_turnovers", "ewm_def_takeaways",
                    "ewm_off_sack_rate", "ewm_def_sack_rate", "ewm_off_explosive", "last5_margin", "last10_margin",
                    "last20_margin", "std_margin", "sos"],
            "NBA": ["ewm_ortg", "ewm_drtg", "ewm_net_rtg", "ewm_pace", "ewm_efg", "ewm_opp_efg", "ewm_tov_pct",
                    "ewm_orb_pct", "ewm_ftr", "ewm_three_rate", "ewm_ts_pct", "last5_margin", "last10_margin",
                    "last20_margin", "std_net_rtg", "sos"]}[ctx.sport]
    table = {k: {"home": r.get(f"home_{k}"), "away": r.get(f"away_{k}")} for k in keys if f"home_{k}" in r}
    f.data["team_profile_pre_game"] = table
    f.data["ratings"] = {"elo_home": r.get("elo_home"), "elo_away": r.get("elo_away"),
                         "kalman_home_pts": r.get("kal_home"), "kalman_away_pts": r.get("kal_away"),
                         "kalman_hfa_pts": r.get("kal_hfa")}
    # season-to-date splits and significance of margin difference (Welch t-test)
    from scipy import stats

    splits = {}
    margins = {}
    for side in ("home", "away"):
        tid = g[f"{side}_team_id"]
        d = _q("select home_team_id, away_team_id, home_score, away_score from games where status='final' and "
               "season = %(s)s and game_date < %(d)s and (home_team_id = %(t)s or away_team_id = %(t)s)",
               {"s": int(g["season"]), "d": pd.Timestamp(g["game_date"]).date(), "t": tid})
        if d.empty:
            splits[side] = {"games": 0}
            continue
        is_home = d.home_team_id == tid
        m = np.where(is_home, d.home_score - d.away_score, d.away_score - d.home_score).astype(float)
        margins[side] = m
        splits[side] = {"games": int(len(d)), "wins": int((m > 0).sum()), "losses": int((m < 0).sum()),
                        "avg_margin": float(m.mean()), "home_avg_margin": float(m[is_home].mean()) if is_home.any() else None,
                        "away_avg_margin": float(m[~is_home].mean()) if (~is_home).any() else None}
    f.data["season_to_date"] = splits
    if len(margins) == 2 and min(len(margins["home"]), len(margins["away"])) >= 3:
        t = stats.ttest_ind(margins["home"], margins["away"], equal_var=False)
        f.data["margin_difference_test"] = {"t": float(t.statistic), "p_value": float(t.pvalue),
                                            "interpretation": "difference in season-to-date margins is "
                                            + ("statistically significant (p<0.05)" if t.pvalue < 0.05 else "not statistically significant")}
    # key statistical advantages: per-feature contribution in points from the validated ridge margin model
    adv = []
    m = ctx.bundle.models.get("margin", {}).get("ridge_regression")
    if m is not None:
        pipe = m.m
        imp, sc, ridge = pipe.steps[0][1], pipe.steps[1][1], pipe.steps[2][1]
        z = sc.transform(imp.transform(ctx.row[m.feats].astype(float)))[0]
        contrib = ridge.coef_ * z
        for feat, cval in sorted(zip(m.feats, contrib[: len(m.feats)]), key=lambda x: -abs(x[1]))[:6]:
            adv.append({"feature": feat, "contribution_pts": float(cval),
                        "favors": g["home_team_id"] if cval > 0 else g["away_team_id"], "value": r.get(feat)})
    f.data["key_advantages"] = adv
    f.summary = "; ".join(f"{a['feature']} favors {a['favors']} ({a['contribution_pts']:+.1f} pts)" for a in adv[:3])
    return f


# ---------------------------------------------------------------------------
# Agent 3 — Injury & news intelligence
# ---------------------------------------------------------------------------
def injury_news_agent(ctx: ForecastContext) -> Finding:
    f = Finding("injury_news")
    g = ctx.game
    if ctx.sport == "NFL":
        week = int(g["week"])
        inj = _q("select team_id, player_name, position, report_status, practice_status, injury, source, "
                 "source_updated_at, retrieved_at from injuries where league_id='NFL' and season=%(s)s and week=%(w)s "
                 "and team_id in (%(h)s, %(a)s)", {"s": int(g["season"]), "w": week, "h": g["home_team_id"], "a": g["away_team_id"]})
        report_published = not inj.empty
        any_week = _q("select count(*) as n from injuries where league_id='NFL' and season=%(s)s and week=%(w)s",
                      {"s": int(g["season"]), "w": week})
        report_published = int(any_week.n.iloc[0]) > 0
        f.data["report_week"] = week
        f.data["official_report_published"] = report_published
        if report_published:
            listed = inj[inj.report_status.notna()]
            f.data["listed"] = json.loads(listed.drop(columns=["retrieved_at"]).to_json(orient="records", date_format="iso"))
            f.data["counts"] = listed.groupby(["team_id", "report_status"]).size().unstack(fill_value=0).to_dict("index")
            ts = pd.to_datetime(inj.source_updated_at, utc=True).max()
            f.data["report_last_modified"] = None if pd.isna(ts) else ts.isoformat()
            f.data["report_age_hours"] = _hours_since(ts) if not pd.isna(ts) else _hours_since(inj.retrieved_at.max())
            f.sources.append({"source": "nflverse (official NFL injury report)", "confirmed": True,
                              "source_updated_at": f.data.get("report_last_modified")})
        else:
            hours_to_start = (pd.Timestamp(g["start_time_utc"]) - pd.Timestamp.now(tz="UTC")).total_seconds() / 3600 \
                if g.get("start_time_utc") is not None else None
            sev = "critical" if hours_to_start is not None and hours_to_start < 48 else "warning"
            f.flag("injury_report_missing", sev, f"official week {week} injury report not yet available")
        # QB status vs projected starter
        for side in ("home", "away"):
            qb = g.get("extra", {}).get(f"{side}_qb_name")
            f.data[f"{side}_projected_qb"] = qb
            if report_published and qb:
                st = inj[(inj.team_id == g[f"{side}_team_id"]) & (inj.player_name == qb)]
                s_ = st.report_status.dropna().iloc[0] if len(st.report_status.dropna()) else None
                f.data[f"{side}_qb_report_status"] = s_
                if s_ in ("Out", "Doubtful"):
                    f.flag("projected_qb_listed_out", "critical",
                           f"projected starter {qb} is listed {s_}: lineup contradiction, starter unknown")
                elif s_ == "Questionable":
                    f.flag("projected_qb_questionable", "warning", f"projected starter {qb} is Questionable")
    else:
        f.data["official_report_published"] = False
        f.flag("injury_feed_not_configured", "critical", "NBA live injury/lineup feed requires SportsDataIO credentials")
    from ..providers import PROVIDERS

    sd = PROVIDERS["sportsdataio"]
    if sd.configured(ctx.sport):
        try:
            news = sd.nfl_news() if ctx.sport == "NFL" else sd.nba_news()
            teams = {g["home_team_id"].split("-", 1)[1], g["away_team_id"].split("-", 1)[1]}
            items = [n for n in news if n.get("Team") in teams][:10]
            f.data["news"] = [{"title": n.get("Title"), "source": n.get("Source"), "updated": n.get("Updated"),
                               "url": n.get("Url"), "classification": "reported (not an official confirmation)"} for n in items]
        except Exception as e:
            f.flag("news_fetch_failed", "warning", f"news feed error: {e}")
    else:
        f.data["news"] = []
        f.data["news_status"] = "news feed not configured (SportsDataIO key required)"
    f.summary = ("official injury report found" if f.data.get("official_report_published") else "no official report")
    return f


# ---------------------------------------------------------------------------
# Agent 4 — Matchup analysis
# ---------------------------------------------------------------------------
def matchup_agent(ctx: ForecastContext) -> Finding:
    f = Finding("matchup")
    r = ctx.row.iloc[0]
    g = ctx.game
    if ctx.sport == "NFL":
        pairs = {"home_offense_vs_away_defense_epa": (r.get("home_ewm_off_epa_play"), r.get("away_ewm_def_epa_play")),
                 "away_offense_vs_home_defense_epa": (r.get("away_ewm_off_epa_play"), r.get("home_ewm_def_epa_play")),
                 "home_pass_protection_vs_away_rush": (r.get("home_ewm_off_sack_rate"), r.get("away_ewm_def_sack_rate")),
                 "away_pass_protection_vs_home_rush": (r.get("away_ewm_off_sack_rate"), r.get("home_ewm_def_sack_rate"))}
    else:
        pairs = {"home_offense_vs_away_defense_rtg": (r.get("home_ewm_ortg"), r.get("away_ewm_drtg")),
                 "away_offense_vs_home_defense_rtg": (r.get("away_ewm_ortg"), r.get("home_ewm_drtg")),
                 "pace": (r.get("home_ewm_pace"), r.get("away_ewm_pace"))}
    f.data["unit_matchups"] = {k: {"a": v[0], "b": v[1]} for k, v in pairs.items()}
    f.data["situational"] = {k: r.get(k) for k in ("home_rest_days", "away_rest_days", "rest_diff", "home_travel_km",
                                                    "away_travel_km", "tz_diff_h", "neutral", "playoff", "div_game",
                                                    "altitude_m", "dome", "grass", "home_b2b", "away_b2b") if k in r}
    h2h = _q("select game_date, home_team_id, away_team_id, home_score, away_score from games where status='final' "
             "and game_date < %(d)s and ((home_team_id=%(h)s and away_team_id=%(a)s) or (home_team_id=%(a)s and away_team_id=%(h)s)) "
             "order by game_date desc limit 10", {"d": pd.Timestamp(g["game_date"]).date(), "h": g["home_team_id"], "a": g["away_team_id"]})
    f.data["head_to_head_last10"] = json.loads(h2h.to_json(orient="records", date_format="iso"))
    f.data["head_to_head_note"] = ("Head-to-head samples are small and span roster changes; they are shown for context "
                                   "and are not a model input.")
    f.summary = f"{len(h2h)} prior meetings shown; situational factors enter only through validated model features"
    return f


# ---------------------------------------------------------------------------
# Agent 5 — Machine learning
# ---------------------------------------------------------------------------
def ml_agent(ctx: ForecastContext) -> Finding:
    f = Finding("machine_learning")
    b = ctx.bundle
    row = ctx.row
    champs = {t: v.model_type for t, v in ctx.versions.items()}
    probs = {k: float(v[0]) for k, v in b.calibrated_probs(row).items()}
    margins = {k: float(v[0]) for k, v in b.reg_candidates("margin", row).items()}
    totals = {k: float(v[0]) for k, v in b.reg_candidates("total", row).items()}
    bad = [k for k, v in {**probs, **margins, **totals}.items() if not np.isfinite(v)]
    if bad:
        f.flag("non_finite_model_output", "critical", f"models returned non-finite values: {bad}")
    for k, v in probs.items():
        if not 0 <= v <= 1:
            f.flag("probability_out_of_range", "critical", f"{k} produced {v}")
    ch = champs.get("home_win")
    if ch not in probs:
        f.flag("champion_missing", "critical", f"champion {ch} not available in bundle")
    p_ch = probs.get(ch)
    non_baseline = [v for k, v in probs.items() if k not in ("home_rate_baseline",)]
    f.data = {"champions": champs, "p_home_win": p_ch, "prob_by_model": probs, "margin_by_model": margins,
              "total_by_model": totals, "champion_margin": margins.get(_score_margin(champs)), "score_margin_model": _score_margin(champs),
              "champion_total": totals.get(champs.get("total")),
              "agreement": {"prob_sd": float(np.std(non_baseline)), "prob_range": [float(min(non_baseline)), float(max(non_baseline))],
                            "n_models": len(non_baseline),
                            "independence_note": "All models use the same underlying data; agreement is not independent evidence."},
              "calibration_method": b.calibrators[ch].method if ch in b.calibrators else None}
    if ctx.challenger is not None:
        try:
            cp = ctx.challenger.calibrated_probs(row)
            f.data["shadow_challenger"] = {k: float(v[0]) for k, v in cp.items()}
        except Exception as e:  # challenger failures never block the champion
            f.flag("challenger_failed", "info", str(e))
    f.summary = f"champion {ch}: P(home)={p_ch:.3f}" if p_ch is not None else "champion unavailable"
    return f


# ---------------------------------------------------------------------------
# Agent 6 — Simulation
# ---------------------------------------------------------------------------
def simulation_agent(ctx: ForecastContext, scenarios: list | None = None) -> Finding:
    from ..config import get_settings
    from ..simulation import SimInputs, run_monte_carlo_simulation

    f = Finding("simulation")
    ml = ctx.findings["machine_learning"].data
    b = ctx.bundle
    mname, tname = _score_margin(ctx.versions), ctx.versions["total"].model_type
    rm = np.asarray(b.resid.get(mname, {}).get("margin", []), float)
    rt = np.asarray(b.resid.get(tname, {}).get("total", []), float)
    n = min(len(rm), len(rt))
    if n < 50:
        f.flag("insufficient_residuals", "critical", "not enough held-out residuals to simulate")
        return f
    s = get_settings()
    tie_p = ctx.outputs.get("tie_after_regulation_prob", 0.0) if ctx.game.get("season_type") == "REG" else 0.0
    inp = SimInputs(ctx.sport, ml["champion_margin"], ml["champion_total"], rm[:n], rt[:n], tie_p,
                    ml.get("p_home_win"), scenarios)
    res = run_monte_carlo_simulation(inp, s.monte_carlo_min_sims, s.monte_carlo_max_sims, s.monte_carlo_target_se,
                                     seed=abs(hash(ctx.game["id"])) % (2 ** 31))
    f.data = res
    f.summary = f"{res['n_simulations']} simulations; P(home)={res['p_home_win']:.3f} ± {res['mc_standard_error']['p_home_win']:.4f}"
    return f


# ---------------------------------------------------------------------------
# Agent 7 — Historical market research (benchmarks only)
# ---------------------------------------------------------------------------
def market_research_agent(ctx: ForecastContext) -> Finding:
    f = Finding("historical_market_research")
    bm = (ctx.report or {}).get("market_benchmark")
    f.data = {"historical_benchmark": bm,
              "policy": "Market data is used only for retrospective research and calibration benchmarks. "
                        "No current lines are shown and no wagering functionality exists."}
    f.summary = ("model vs archived closing market: log loss "
                 f"{bm['model_log_loss']:.4f} vs {bm['market_log_loss']:.4f} over {bm['n']} games") if bm else "no benchmark available"
    return f


# ---------------------------------------------------------------------------
# Agent 8 — Risk & uncertainty
# ---------------------------------------------------------------------------
def risk_agent(ctx: ForecastContext) -> Finding:
    f = Finding("risk_uncertainty")
    r = ctx.row.iloc[0]
    feats = sorted(set(sum((ctx.meta["feature_sets"][t] for t in ("home_win", "margin", "total")), [])))
    missing = [c for c in feats if pd.isna(r.get(c))]
    completeness = 1 - len(missing) / max(len(feats), 1)
    f.data["missing_features"] = missing
    f.data["completeness"] = completeness
    if completeness < 0.85:
        f.flag("low_completeness", "critical", f"{len(missing)} of {len(feats)} model inputs missing")
    elif missing:
        f.flag("some_inputs_missing", "warning", f"missing: {', '.join(missing[:8])}")
    ml = ctx.findings["machine_learning"].data
    sd = ml["agreement"]["prob_sd"]
    f.data["model_prob_sd"] = sd
    if sd > 0.08:
        f.flag("model_disagreement", "warning", f"model probabilities disagree (sd={sd:.3f})")
    p = ml.get("p_home_win") or 0.5
    if max(p, 1 - p) > 0.90:
        f.flag("extreme_probability", "warning", "probability above 90% — check for overconfidence")
    mg = r.get("min_games_played")
    f.data["min_games_played_this_season"] = mg
    if mg is not None and mg < 2:
        f.flag("small_sample", "warning", "fewer than 2 games played this season by one team; ratings rely on prior seasons")
    if ctx.sport == "NFL" and r.get("weather_missing") == 1:
        f.flag("weather_missing", "warning", "outdoor game without a weather forecast; total projection omits weather")
    lineup = ctx.outputs.get("lineup_certainty")
    f.data["lineup_certainty"] = lineup
    f.data["sensitivity_max_shift"] = ctx.outputs.get("sensitivity_max_shift")
    f.summary = f"completeness {completeness:.0%}, model sd {sd:.3f}"
    return f


# ---------------------------------------------------------------------------
# Agent 9 — Independent verification (must pass before publication)
# ---------------------------------------------------------------------------
def verification_agent(ctx: ForecastContext) -> Finding:
    from ..config import get_settings

    f = Finding("independent_verification")
    g = ctx.game
    checks = {}
    # 1-2 event identity, date/time, participants
    db = _q("select id, home_team_id, away_team_id, game_date, start_time_utc, status from games where id=%(id)s", {"id": g["id"]})
    checks["event_identified"] = len(db) == 1
    if len(db) == 1:
        checks["teams_match_schedule"] = db.home_team_id.iloc[0] == g["home_team_id"] and db.away_team_id.iloc[0] == g["away_team_id"]
        checks["date_matches_schedule"] = str(pd.Timestamp(db.game_date.iloc[0]).date()) == str(pd.Timestamp(g["game_date"]).date())
        checks["not_started"] = db.status.iloc[0] == "scheduled"
    checks["kickoff_time_known"] = g.get("start_time_utc") is not None
    if checks.get("kickoff_time_known"):
        checks["event_in_future"] = pd.Timestamp(g["start_time_utc"]) > pd.Timestamp(ctx.now)
    # 3 stats current: features built from all completed games before the event
    dc = ctx.findings["data_collection"]
    checks["latest_stats_present"] = not any(fl["code"] == "latest_game_stats_missing" for fl in dc.flags)
    # 4 cross-source
    xs = ctx.outputs.get("cross_source")
    checks["cross_source_verified"] = xs
    if xs is None:
        f.flag("single_source", "critical" if get_settings().require_cross_source else "warning",
               "schedule/teams verified against a single provider (secondary provider not configured)")
    elif xs is False:
        f.flag("cross_source_conflict", "critical", "secondary provider disagrees with primary on event details")
    # 5 injuries / lineups
    inj = ctx.findings["injury_news"]
    checks["injury_report_valid"] = inj.data.get("official_report_published", False)
    # 6 duplicates / contradictions
    dup = _q("select count(*) as n from games where home_team_id=%(h)s and away_team_id=%(a)s and game_date=%(d)s",
             {"h": g["home_team_id"], "a": g["away_team_id"], "d": pd.Timestamp(g["game_date"]).date()})
    checks["no_duplicate_event"] = int(dup.n.iloc[0]) == 1
    # 7 calculations executed
    ml = ctx.findings["machine_learning"]
    sim = ctx.findings.get("simulation")
    checks["models_executed"] = ml.status != "fail"
    checks["simulation_executed"] = sim is not None and sim.status != "fail" and sim.data.get("n_simulations", 0) >= get_settings().monte_carlo_min_sims
    # 8 provenance recorded
    checks["sources_timestamped"] = bool(dc.data.get("freshness_hours"))
    # 9 leakage: no outcome information about this game or later games was available to the features
    later = ctx.X_all[(ctx.X_all.game_date >= pd.Timestamp(g["game_date"])) & ctx.X_all.home_score.notna()
                      & (ctx.X_all.id == g["id"])]
    checks["no_future_information"] = later.empty and ctx.row["home_score"].isna().all()
    # challenge overconfidence: champion vs simulation vs simplest rating model
    p = ml.data.get("p_home_win")
    if p is not None and sim is not None and sim.data:
        diff = abs(p - sim.data["p_home_win"])
        checks["model_simulation_consistent"] = diff < 0.12
        if diff >= 0.12:
            f.flag("model_simulation_gap", "warning", f"classifier and simulation differ by {diff:.2f}")
    elo = ml.data["prob_by_model"].get("elo")
    if p is not None and elo is not None and abs(p - elo) > 0.20:
        f.flag("far_from_rating_baseline", "warning", f"champion differs from Elo baseline by {abs(p-elo):.2f}")
    # critical failures
    for k in ("event_identified", "teams_match_schedule", "date_matches_schedule", "not_started", "event_in_future",
              "no_duplicate_event", "models_executed", "simulation_executed", "no_future_information", "kickoff_time_known"):
        if checks.get(k) is False:
            f.flag(f"check_failed:{k}", "critical", f"verification check failed: {k}")
    for name, fd in ctx.findings.items():
        for fl in fd.flags:
            if fl["severity"] == "critical" and name != "independent_verification":
                f.flag(f"upstream:{name}:{fl['code']}", "critical", fl["message"])
    f.data["checks"] = checks
    f.summary = "PASSED" if f.status != "fail" else "FAILED — INSUFFICIENT VERIFIED DATA"
    return f


# ---------------------------------------------------------------------------
# Agent 10 — Performance optimisation (post-event; see pipeline.evaluate_model_performance)
# ---------------------------------------------------------------------------
def performance_optimization_agent(perf: dict, backtest_report: dict | None, champion_vs_challenger: dict | None) -> Finding:
    f = Finding("performance_optimization")
    f.data = {"live": perf, "challenger_comparison": champion_vs_challenger}
    proposals = []
    if backtest_report and perf.get("n", 0) >= 50:
        exp = backtest_report["champions"]["home_win"]["holdout_mean_loss"].get(
            backtest_report["champions"]["home_win"]["champion"])
        if exp and perf.get("log_loss") and perf["log_loss"] > exp + 0.03:
            proposals.append({"type": "investigate_drift",
                              "reason": f"live log loss {perf['log_loss']:.4f} exceeds backtest holdout {exp:.4f} by >0.03"})
    if perf.get("ece") is not None and perf.get("n", 0) >= 100 and perf["ece"] > 0.06:
        proposals.append({"type": "recalibrate", "reason": f"live ECE {perf['ece']:.3f} > 0.06 on {perf['n']} games"})
    if champion_vs_challenger and champion_vs_challenger.get("promote"):
        proposals.append({"type": "promote_challenger", "reason": champion_vs_challenger["reason"]})
    if perf.get("n", 0) < 50:
        proposals.append({"type": "wait", "reason": f"only {perf.get('n', 0)} evaluated live games — too few to justify changes"})
    f.data["proposals"] = proposals
    f.summary = f"{len(proposals)} proposals"
    return f
