"""backtest_model(): leakage-safe walk-forward validation.

Protocol for test season S (identical to the deployment protocol):
  train       seasons [first_train, S-2]
  validation  first half of S-1  (hyper-parameters, ensemble weights, residual sd)
  calibration second half of S-1 (Platt / isotonic choice and fit)
  test        season S           (never seen by any fitting step)
Features are point-in-time (see features/common.py); models are fitted only
on rows whose outcomes precede the split boundary.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .calibration import Calibrator, calibrate_probabilities
from .config import get_settings
from .db.repo import upsert
from .db.schema import BacktestingResult
from .db.session import session_scope
from .evaluation import paired_test, per_game_log_loss, prob_metrics, reg_metrics, reliability
from .models import ensemble
from .models.zoo import Model, build, candidates

log = logging.getLogger(__name__)
TARGETS = ("home_win", "margin", "total")


def split(X: pd.DataFrame, sport: str, S: int, first_train: int) -> dict[str, pd.DataFrame]:
    usable = X[~X["_excluded"].astype(bool)]
    train = usable[(usable.season >= first_train) & (usable.season <= S - 2) & usable.home_score.notna()]
    prev = usable[(usable.season == S - 1) & usable.home_score.notna()]
    if sport == "NFL":
        is_val = (prev.season_type == "REG") & (prev.week <= 9)
    else:
        cut = prev.game_date.sort_values().iloc[len(prev) // 2] if len(prev) else None
        is_val = prev.game_date < cut if cut is not None else prev.game_date.notna()
    test = usable[(usable.season == S)]
    return {"train": train, "val": prev[is_val], "cal": prev[~is_val], "test": test}


@dataclass
class FoldBundle:
    """Everything fitted for one (sport, S): reused for deployment when S is the live season."""

    sport: str
    season: int
    feature_sets: dict
    models: dict[str, dict[str, Model]] = field(default_factory=dict)  # target -> name -> model
    weights: dict[str, dict[str, float]] = field(default_factory=dict)
    calibrators: dict[str, Calibrator] = field(default_factory=dict)  # prob candidate -> calibrator
    calib_report: dict[str, dict] = field(default_factory=dict)
    resid: dict = field(default_factory=dict)  # residual pairs for simulation
    trained_on: dict = field(default_factory=dict)

    # --- prediction helpers ------------------------------------------------
    def prob_candidates(self, df: pd.DataFrame) -> dict[str, np.ndarray]:
        out = {n: m.predict(df) for n, m in self.models["home_win"].items()}
        for n, m in self.models.get("margin", {}).items():
            if n != "mean_baseline":
                out[f"margin:{n}"] = m.predict_prob(df)
        if "ensemble" in self.weights.get("home_win", {}) or self.weights.get("home_win"):
            out["ensemble"] = ensemble.combine(out, self.weights["home_win"])
        return out

    def reg_candidates(self, target: str, df: pd.DataFrame) -> dict[str, np.ndarray]:
        out = {n: m.predict(df) for n, m in self.models[target].items()}
        if self.weights.get(target):
            out["ensemble"] = ensemble.combine(out, self.weights[target])
        return out

    def calibrated_probs(self, df: pd.DataFrame) -> dict[str, np.ndarray]:
        raw = self.prob_candidates(df)
        return {n: self.calibrators[n].transform(p) if n in self.calibrators else p for n, p in raw.items()}


def fit_fold(X: pd.DataFrame, meta: dict, S: int, first_train: int, n_trials: int, seed: int = 0,
             only: dict[str, list[str]] | None = None) -> tuple[FoldBundle, dict]:
    sport = meta["sport"]
    sp = split(X, sport, S, first_train)
    fb = FoldBundle(sport, S, meta["feature_sets"],
                    trained_on={k: int(len(v)) for k, v in sp.items()} | {"train_seasons": [first_train, S - 2]})
    for target in TARGETS:
        fb.models[target] = {}
        feats = meta["feature_sets"][target]
        for cls in candidates(target):
            if only and target in only and cls.name not in only[target]:
                continue
            t0 = time.time()
            m = build(cls, target, feats, seed=seed, n_trials=n_trials)
            m.fit(sp["train"], sp["val"])
            fb.models[target][m.name] = m
            log.info("[%s S=%s] %s/%s fitted in %.1fs", sport, S, target, m.name, time.time() - t0)
    # ensembles: weights learned on validation predictions
    yv = sp["val"]["home_win"].values
    fb.weights["home_win"] = ensemble.fit_weights(
        {k: v for k, v in fb.prob_candidates(sp["val"]).items() if k != "ensemble"}, yv, "prob")
    for target in ("margin", "total"):
        vp = {k: v for k, v in fb.reg_candidates(target, sp["val"]).items() if k != "ensemble"}
        fb.weights[target] = ensemble.fit_weights(vp, sp["val"][target].values, "reg")
    # calibration on the held-out calibration split
    yc = sp["cal"]["home_win"].values
    for name, p in fb.prob_candidates(sp["cal"]).items():
        cal, rep = calibrate_probabilities(p, yc, seed=seed)
        fb.calibrators[name], fb.calib_report[name] = cal, rep
    # residual pairs (margin, total) from calibration split for Monte Carlo
    vm = fb.reg_candidates("margin", sp["cal"])
    vt = fb.reg_candidates("total", sp["cal"])
    fb.resid = {name: {"margin": (sp["cal"]["margin"].values - vm[name]).tolist()} for name in vm}
    for name in vt:
        fb.resid.setdefault(name, {})["total"] = (sp["cal"]["total"].values - vt[name]).tolist()
    return fb, sp


def evaluate_fold(fb: FoldBundle, test: pd.DataFrame) -> tuple[list[dict], pd.DataFrame]:
    done = test[test.home_score.notna()]
    rows, per_game = [], []
    if done.empty:
        return rows, pd.DataFrame()
    y = done["home_win"].values
    probs_raw = fb.prob_candidates(done)
    for name, p in probs_raw.items():
        pc = fb.calibrators[name].transform(p)
        met = prob_metrics(pc, y) | {"uncalibrated": prob_metrics(p, y)}
        rows.append({"target": "home_win", "model_type": name, "metrics": met, "calibration": reliability(pc, y)
                     | {"method": fb.calibrators[name].method}})
        per_game.append(pd.DataFrame({"game_id": done["id"].values, "target": "home_win", "model": name,
                                      "pred": pc, "actual": y, "loss": per_game_log_loss(pc, y)}))
    for target in ("margin", "total"):
        yt = done[target].values
        for name, p in fb.reg_candidates(target, done).items():
            rows.append({"target": target, "model_type": name, "metrics": reg_metrics(p, yt), "calibration": None})
            per_game.append(pd.DataFrame({"game_id": done["id"].values, "target": target, "model": name,
                                          "pred": p, "actual": yt, "loss": (p - yt) ** 2}))
    return rows, pd.concat(per_game, ignore_index=True)


def backtest_model(X: pd.DataFrame, meta: dict, test_seasons: list[int], first_train: int, n_trials: int = 15,
                   seed: int = 0, persist: bool = True, out_dir: str | None = None) -> dict:
    run_id = str(uuid.uuid4())
    sport = meta["sport"]
    all_rows, all_games = [], []
    for S in test_seasons:
        t0 = time.time()
        fb, sp = fit_fold(X, meta, S, first_train, n_trials, seed)
        rows, pg = evaluate_fold(fb, sp["test"])
        for r in rows:
            r.update(run_id=run_id, sport_id=sport, test_season=S, n_games=r["metrics"]["n"],
                     config={"protocol": "walk_forward", "train": [first_train, S - 2], "val_cal_season": S - 1,
                             "n_trials": n_trials, "weights": fb.weights, "split_sizes": fb.trained_on,
                             "calibration_choice": {k: v["chosen"] for k, v in fb.calib_report.items()}})
        if not pg.empty:
            pg["season"] = S
            all_games.append(pg)
        all_rows.extend(rows)
        log.info("[%s] backtest season %s done in %.0fs (%d test games)", sport, S, time.time() - t0, len(sp["test"]))
    games = pd.concat(all_games, ignore_index=True) if all_games else pd.DataFrame()
    out_dir = Path(out_dir or Path(get_settings().artifact_dir).parent / "backtests")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{sport}_{run_id}.parquet"
    if not games.empty:
        games.to_parquet(path)
    if persist:
        with session_scope() as s:
            upsert(s, BacktestingResult, [{k: r[k] for k in ("run_id", "sport_id", "target", "model_type", "test_season",
                                                             "n_games", "metrics", "calibration", "config")}
                                          for r in all_rows], ["id"])
    return {"run_id": run_id, "sport": sport, "rows": all_rows, "per_game_path": str(path), "per_game": games}


def select_champions(per_game: pd.DataFrame, holdout_seasons: int = 2, alpha: float = 0.05) -> dict:
    """Champion per target: start from the simplest model; a more complex model
    replaces it only if (1) it has lower loss on the selection seasons, (2) the
    improvement is statistically significant (one-sided paired test, p < alpha),
    and (3) it is not worse on the final `holdout_seasons` (holdout veto)."""
    from .models.zoo import candidates as cand

    complexity = {}
    for t in TARGETS:
        for c in cand(t):
            complexity[c.name] = c.complexity
    seasons = sorted(per_game.season.unique())
    sel_seasons, hold_seasons = seasons[:-holdout_seasons], seasons[-holdout_seasons:]
    out = {}
    for target in TARGETS:
        d = per_game[per_game.target == target]
        if target == "home_win":
            d = d[d.actual != 0.5]
        sel = d[d.season.isin(sel_seasons)]
        piv = sel.pivot_table(index="game_id", columns="model", values="loss")
        piv = piv.dropna()
        cx = lambda n: 5 if n == "ensemble" else complexity.get(n.split(":")[-1], 3) + (0.5 if ":" in n else 0)  # noqa: E731
        order = sorted(piv.columns, key=lambda n: (cx(n), piv[n].mean()))
        hold = d[d.season.isin(hold_seasons)].pivot_table(index="game_id", columns="model", values="loss").dropna()
        champ = order[0]
        trail = []
        for cand_name in order[1:]:
            if piv[cand_name].mean() >= piv[champ].mean():
                continue
            t = paired_test(piv[champ].values, piv[cand_name].values)
            # the holdout seasons can veto a promotion: the challenger must not be worse there
            hold_ok = hold.empty or cand_name not in hold or hold[cand_name].mean() <= hold[champ].mean()
            trail.append({"challenger": cand_name, "vs": champ, **t, "holdout_not_worse": bool(hold_ok)})
            if t["p_value"] < alpha and hold_ok:
                champ = cand_name
        means = sel.groupby("model")["loss"].mean().sort_values()
        out[target] = {
            "champion": champ, "selection_seasons": [int(x) for x in sel_seasons],
            "holdout_seasons": [int(x) for x in hold_seasons],
            "selection_mean_loss": {k: float(v) for k, v in means.items()},
            "holdout_mean_loss": {k: float(v) for k, v in hold.mean().sort_values().items()} if not hold.empty else {},
            "test_trail": trail,
            "loss": "log_loss" if target == "home_win" else "squared_error",
        }
    return out


def summarize(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame([{"target": r["target"], "model": r["model_type"], "season": r["test_season"], **{
        k: v for k, v in r["metrics"].items() if not isinstance(v, dict)}} for r in rows])
    return df


__all__ = ["backtest_model", "select_champions", "fit_fold", "split", "FoldBundle", "summarize", "json", "dt"]
