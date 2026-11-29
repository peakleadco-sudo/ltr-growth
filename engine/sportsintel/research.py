"""Backtest orchestration, champion selection, sport activation and research reports."""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import backtest_model, select_champions, summarize
from .config import get_settings
from .db.schema import Sport
from .db.session import session_scope

log = logging.getLogger(__name__)

PROTOCOL = {
    "NFL": {"first_train": 2002, "first_test": 2012},
    "NBA": {"first_train": 2011, "first_test": 2013},
}


def reports_dir() -> Path:
    p = Path(get_settings().artifact_dir).parent / "reports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_report(sport: str, kind: str, payload: dict) -> None:
    """Write a research report to disk and to the `research_reports` table."""
    from .agents.core import _jsonable
    from .db.repo import upsert
    from .db.schema import ResearchReport

    clean = _jsonable(json.loads(json.dumps(payload, default=str)))
    name = f"{sport}_backtest.json" if kind == "backtest" else f"{sport}_{kind}.json"
    (reports_dir() / name).write_text(json.dumps(clean, indent=2))
    with session_scope() as s:
        upsert(s, ResearchReport, [{"sport_id": sport, "kind": kind, "payload": clean,
                                    "generated_at": dt.datetime.now(dt.timezone.utc)}], ["sport_id", "kind"])


def load_any_report(sport: str, kind: str) -> dict | None:
    name = f"{sport}_backtest.json" if kind == "backtest" else f"{sport}_{kind}.json"
    p = reports_dir() / name
    if p.exists():
        return json.loads(p.read_text())
    from sqlalchemy import select

    from .db.schema import ResearchReport

    with session_scope() as s:
        row = s.execute(select(ResearchReport).where(ResearchReport.sport_id == sport, ResearchReport.kind == kind)).scalar_one_or_none()
        return row.payload if row else None


def champion_pooled(report: dict, pg: pd.DataFrame) -> dict:
    from .evaluation import reliability

    out = {}
    for t in ("home_win", "margin", "total"):
        champ = report["champions"][t]["champion"]
        d = pg[(pg.target == t) & (pg.model == champ)]
        if t == "home_win":
            d = d[d.actual != 0.5]
            out[t] = {"model": champ, "reliability": reliability(d.pred.values, d.actual.values)}
        else:
            e = d.pred - d.actual
            out[t] = {"model": champ, "abs_error_quantiles": {str(q): float(e.abs().quantile(q)) for q in (0.5, 0.8, 0.95)},
                      "bias": float(e.mean())}
    return out


def build_features(sport: str):
    if sport == "NFL":
        from .features.nfl import build_features as b
    elif sport == "NBA":
        from .features.nba import build_features as b
    else:
        raise ValueError(f"{sport} has no validated feature pipeline yet")
    return b()


def _aggregate(per_game: pd.DataFrame) -> dict:
    out = {}
    for (target, model), d in per_game.groupby(["target", "model"]):
        if target == "home_win":
            dd = d[d.actual != 0.5]
            out.setdefault(target, {})[model] = {
                "n": int(len(dd)), "log_loss": float(dd.loss.mean()),
                "brier": float(((dd.pred - dd.actual) ** 2).mean()),
                "accuracy": float(((dd.pred > 0.5) == (dd.actual == 1)).mean())}
        else:
            e = d.pred - d.actual
            out.setdefault(target, {})[model] = {"n": int(len(d)), "rmse": float(np.sqrt((e ** 2).mean())),
                                                 "mae": float(e.abs().mean())}
    return out


def market_benchmark(sport: str, per_game: pd.DataFrame, champion: str) -> dict | None:
    """Historical research only: compare champion's calibrated probability with archived
    closing-market no-vig probabilities on the same games."""
    from .db.repo import read_df

    mk = read_df("select game_id, home_implied_prob_novig, home_spread, total from historical_market_data "
                 "where snapshot='closing'")
    if mk.empty:
        return None
    d = per_game[(per_game.target == "home_win") & (per_game.model == champion) & (per_game.actual != 0.5)]
    m = d.merge(mk, on="game_id").dropna(subset=["home_implied_prob_novig"])
    if len(m) < 100:
        return None
    from .evaluation import brier, log_loss, paired_test, per_game_log_loss

    lm = per_game_log_loss(m.home_implied_prob_novig, m.actual)
    return {"n": int(len(m)), "model_log_loss": log_loss(m.pred, m.actual),
            "market_log_loss": log_loss(m.home_implied_prob_novig, m.actual),
            "model_brier": brier(m.pred, m.actual), "market_brier": brier(m.home_implied_prob_novig, m.actual),
            "model_vs_market_test": paired_test(m.loss.values, lm),
            "correlation": float(np.corrcoef(m.pred, m.home_implied_prob_novig)[0, 1]),
            "note": "Archived closing lines are used strictly as a historical efficiency benchmark."}


def activation_decision(champions: dict, agg: dict) -> tuple[bool, str]:
    hw = champions["home_win"]
    champ = hw["champion"]
    base = hw["selection_mean_loss"].get("home_rate_baseline")
    cl = hw["selection_mean_loss"].get(champ)
    beats = base is not None and cl is not None and cl < base - 0.01
    hold = hw.get("holdout_mean_loss", {})
    hold_ok = not hold or (champ in hold and hold.get("home_rate_baseline", 1) > hold[champ])
    if beats and hold_ok:
        return True, (f"champion {champ} log loss {cl:.4f} vs baseline {base:.4f} on selection seasons; "
                      f"confirmed on holdout seasons {hw['holdout_seasons']}")
    return False, "champion did not beat the home-rate baseline out of sample"


def run_full_backtest(sport: str, n_trials: int = 15, last_test: int | None = None) -> dict:
    X, meta = build_features(sport)
    proto = PROTOCOL[sport]
    last = last_test or int(X.loc[X.home_score.notna(), "season"].max())
    seasons = list(range(proto["first_test"], last + 1))
    res = backtest_model(X, meta, seasons, proto["first_train"], n_trials=n_trials)
    pg = res["per_game"]
    champions = select_champions(pg)
    agg = _aggregate(pg)
    by_season = summarize(res["rows"])
    active, reason = activation_decision(champions, agg)
    report = {
        "sport": sport, "run_id": res["run_id"], "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "kind": "backtest", "protocol": proto | {"test_seasons": seasons, "n_trials": n_trials,
                                                  "description": "train<=S-2, validate first half S-1, calibrate second half S-1, test S"},
        "champions": champions, "pooled": agg,
        "by_season": json.loads(by_season.to_json(orient="records")),
        "market_benchmark": market_benchmark(sport, pg, champions["home_win"]["champion"]),
        "activation": {"active": active, "reason": reason},
        "per_game_path": res["per_game_path"],
        "feature_notes": meta.get("notes", []),
    }
    report["champion_pooled"] = champion_pooled(report, pg)
    save_report(sport, "backtest", report)
    with session_scope() as s:
        sp = s.get(Sport, sport)
        if sp:
            sp.active = active
            sp.activation_reason = reason
            sp.activated_at = dt.datetime.now(dt.timezone.utc) if active else None
    return report


def load_report(sport: str) -> dict | None:
    return load_any_report(sport, "backtest")


def reselect(sport: str) -> dict:
    """Re-run champion selection on the stored out-of-sample predictions (no retraining)."""
    rep = load_report(sport)
    pg = pd.read_parquet(rep["per_game_path"])
    rep["champions"] = select_champions(pg)
    rep["activation"] = dict(zip(("active", "reason"), activation_decision(rep["champions"], rep["pooled"])))
    rep["market_benchmark"] = market_benchmark(sport, pg, rep["champions"]["home_win"]["champion"])
    rep["reselected_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    rep["champion_pooled"] = champion_pooled(rep, pg)
    save_report(sport, "backtest", rep)
    return {t: v["champion"] for t, v in rep["champions"].items()}
