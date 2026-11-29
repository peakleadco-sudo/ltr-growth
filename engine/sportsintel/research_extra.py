"""Validation studies that decide how much narrative factors matter.

* factor_validation: walk-forward ablation — does each factor group (rest/travel,
  injuries, weather, QB, recent form, availability, altitude) reduce out-of-sample
  error with statistical significance?  Importance is *measured*, never assigned.
* weather_significance: does weather have a statistically significant effect on
  NFL scoring (vs. pre-game expectations)? Indoor sports are marked not applicable.
* player projection validation (see players.validate_projections).
"""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from .evaluation import paired_test
from .research import PROTOCOL, build_features, reports_dir


def _ridge_fit_predict(train, val, test, feats, target):
    from .models.zoo import RidgeReg

    m = RidgeReg(target, feats).fit(train, val)
    return m.predict(test)


def factor_validation(sport: str, n_seasons: int = 6, X=None, meta=None) -> dict:
    from .backtest import split

    if X is None:
        X, meta = build_features(sport)
    last = int(X.loc[X.home_score.notna(), "season"].max())
    seasons = list(range(last - n_seasons + 1, last + 1))
    out = {}
    for target in ("margin", "total"):
        feats = meta["feature_sets"][target]
        for gname, gcols in meta["groups"].items():
            cols = [c for c in gcols if c in feats]
            if not cols:
                continue
            reduced = [c for c in feats if c not in cols]
            e_full, e_red = [], []
            for S in seasons:
                sp = split(X, sport, S, PROTOCOL[sport]["first_train"])
                te = sp["test"][sp["test"][target].notna()]
                if te.empty:
                    continue
                y = te[target].values
                e_full.append((_ridge_fit_predict(sp["train"], sp["val"], te, feats, target) - y) ** 2)
                e_red.append((_ridge_fit_predict(sp["train"], sp["val"], te, reduced, target) - y) ** 2)
            ef, er = np.concatenate(e_full), np.concatenate(e_red)
            t = paired_test(er, ef)  # positive mean_diff => including the group lowers error
            out[f"{target}:{gname}"] = {
                "target": target, "group": gname, "features": cols, "n_games": int(len(ef)),
                "rmse_with": float(np.sqrt(ef.mean())), "rmse_without": float(np.sqrt(er.mean())),
                "mse_reduction": t["mean_diff"], "p_value": t["p_value"], "ci95": t["ci95"],
                "verdict": "significant improvement" if t["p_value"] < 0.05 and t["mean_diff"] > 0 else
                           "no significant out-of-sample effect"}
    res = {"sport": sport, "seasons": seasons, "method": "walk-forward ridge ablation, one-sided paired test",
           "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "results": out}
    (reports_dir() / f"{sport}_factors.json").write_text(json.dumps(res, indent=2, default=str))
    return res


def weather_significance(sport: str) -> dict:
    if sport != "NFL":
        res = {"sport": sport, "applicable": False, "reason": "indoor sport — weather is not a modelled factor"}
        (reports_dir() / f"{sport}_weather.json").write_text(json.dumps(res, indent=2))
        return res
    import statsmodels.api as sm

    from .db.repo import read_df

    d = read_df("select g.id, g.season, g.roof, g.home_score + g.away_score as total, w.temperature_c, w.wind_speed_kph, "
                "m.total as market_total from games g join weather_data w on w.game_id = g.id and w.kind='observed' "
                "left join historical_market_data m on m.game_id = g.id and m.snapshot='closing' "
                "where g.league_id='NFL' and g.status='final' and g.season >= 2006")
    d = d[~d.roof.isin(["dome", "closed"])].dropna(subset=["wind_speed_kph", "temperature_c", "market_total"])
    d["cold"] = (d.temperature_c < 0).astype(float)
    d["resid_vs_expectation"] = d.total - d.market_total
    out = {"sport": sport, "applicable": True, "n_outdoor_games": int(len(d)), "seasons": [int(d.season.min()), int(d.season.max())]}
    for name, y in (("total_points", d.total), ("total_minus_pregame_expectation", d.resid_vs_expectation)):
        Z = sm.add_constant(d[["wind_speed_kph", "cold"]])
        r = sm.OLS(y, Z).fit(cov_type="HC3")
        out[name] = {"coef_per_kph_wind": float(r.params["wind_speed_kph"]), "p_wind": float(r.pvalues["wind_speed_kph"]),
                     "coef_freezing": float(r.params["cold"]), "p_freezing": float(r.pvalues["cold"]),
                     "r2": float(r.rsquared)}
    w = out["total_points"]
    out["conclusion"] = (f"Wind has a {'statistically significant' if w['p_wind'] < 0.05 else 'non-significant'} effect on "
                         f"NFL total points ({w['coef_per_kph_wind']:+.3f} pts per km/h, p={w['p_wind']:.2g}). "
                         "The second regression tests whether that effect remains after pre-game expectations "
                         "(archived closing totals), i.e. whether it is already reflected before kickoff.")
    out["note"] = "Uses recorded kickoff conditions; archived market totals are used only as a historical research baseline."
    (reports_dir() / f"{sport}_weather.json").write_text(json.dumps(out, indent=2, default=str))
    return out


def player_validation(sport: str) -> dict:
    from .players import validate_projections

    res = validate_projections(sport, 2019 if sport == "NFL" else 2016)
    res["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    (reports_dir() / f"{sport}_players.json").write_text(json.dumps(res, indent=2, default=str))
    return res


def run_all(sport: str) -> dict:
    X, meta = build_features(sport)
    f = factor_validation(sport, X=X, meta=meta)
    w = weather_significance(sport)
    p = player_validation(sport)
    return {"factors": {k: v["verdict"] for k, v in f["results"].items()},
            "weather": w.get("conclusion", w.get("reason")),
            "players": {k: {"mae_model": v["mae_model"], "mae_naive": v["mae_naive_season_avg"]}
                        for k, v in p.get("stats", {}).items()}}


__all__ = ["factor_validation", "weather_significance", "player_validation", "run_all", "pd"]
