"""Unit tests: metrics, calibration, ensembles, simulation, confidence, ratings, LLM guard."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from sportsintel import confidence, evaluation
from sportsintel.calibration import calibrate_probabilities
from sportsintel.features.common import elo_ratings, kalman_ratings
from sportsintel.models import ensemble
from sportsintel.providers.llm import numbers_grounded
from sportsintel.simulation import SimInputs, run_monte_carlo_simulation


def test_brier_logloss_known_values():
    assert evaluation.brier([0.5, 0.5], [1, 0]) == pytest.approx(0.25)
    assert evaluation.log_loss([0.5], [1]) == pytest.approx(np.log(2))
    assert evaluation.accuracy([0.7, 0.2, 0.6], [1, 0, 0]) == pytest.approx(2 / 3)


def test_reliability_perfectly_calibrated_has_low_ece():
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 50_000)
    y = (rng.uniform(size=p.size) < p).astype(float)
    rel = evaluation.reliability(p, y)
    assert rel["ece"] < 0.01
    assert sum(b["n"] for b in rel["bins"]) == p.size


def test_paired_test_detects_better_model():
    rng = np.random.default_rng(1)
    a = rng.normal(1.0, 0.2, 2000)
    b = a - 0.05 + rng.normal(0, 0.05, 2000)
    t = evaluation.paired_test(a, b)
    assert t["mean_diff"] > 0 and t["p_value"] < 0.001
    t2 = evaluation.paired_test(a, a + rng.normal(0, 0.05, 2000))
    assert t2["p_value"] > 0.01


def test_calibration_fixes_overconfidence_and_leaves_good_probs():
    rng = np.random.default_rng(2)
    true = rng.uniform(0.2, 0.8, 4000)
    y = (rng.uniform(size=true.size) < true).astype(float)
    logit = np.log(true / (1 - true))
    overconf = 1 / (1 + np.exp(-2.5 * logit))
    cal, rep = calibrate_probabilities(overconf, y)
    assert rep["chosen"] in ("platt", "isotonic")
    assert evaluation.log_loss(cal.transform(overconf), y) < evaluation.log_loss(overconf, y) - 0.01
    cal2, rep2 = calibrate_probabilities(true, y)
    assert evaluation.log_loss(cal2.transform(true), y) <= evaluation.log_loss(true, y) + 0.002


def test_ensemble_weights_simplex_and_prefer_better_model():
    rng = np.random.default_rng(3)
    p = rng.uniform(0.1, 0.9, 3000)
    y = (rng.uniform(size=p.size) < p).astype(float)
    noisy = np.clip(p + rng.normal(0, 0.25, p.size), 0.01, 0.99)
    w = ensemble.fit_weights({"good": p, "noisy": noisy}, y, "prob")
    assert sum(w.values()) == pytest.approx(1.0, abs=1e-6)
    assert all(v >= 0 for v in w.values())
    assert w.get("good", 0) > w.get("noisy", 0)


def test_monte_carlo_matches_analytic_and_reports_precision():
    rng = np.random.default_rng(4)
    rm, rt = rng.normal(0, 12, 2000), rng.normal(0, 10, 2000)
    inp = SimInputs("NBA", 3.0, 220.0, rm, rt)
    r = run_monte_carlo_simulation(inp, min_sims=20_000, max_sims=100_000, target_se=0.003, seed=7)
    expected = stats.norm.cdf(3.0 / np.std(rm))
    assert abs(r["p_home_win"] - expected) < 0.02
    assert r["n_simulations"] >= 20_000
    assert r["mc_standard_error"]["p_home_win"] <= 0.0035
    assert r["p_home_win"] + r["p_away_win"] + r["p_tie"] == pytest.approx(1.0)  # NBA: no ties
    assert r["p_tie"] == 0.0
    r2 = run_monte_carlo_simulation(inp, min_sims=20_000, max_sims=100_000, target_se=0.003, seed=7)
    assert r2["p_home_win"] == r["p_home_win"]  # reproducible with seed


def test_monte_carlo_scenario_mixture():
    rng = np.random.default_rng(5)
    rm, rt = rng.normal(0, 10, 1000), rng.normal(0, 10, 1000)
    inp = SimInputs("NFL", 0.0, 44.0, rm, rt, 0.05, 0.5, scenarios=[(0.5, 7.0, 44.0), (0.5, -7.0, 44.0)])
    r = run_monte_carlo_simulation(inp, min_sims=20_000, max_sims=20_000, seed=1)
    assert abs(r["margin"]["mean"]) < 0.5
    assert r["margin"]["sd"] > 10.5  # mixture widens the distribution


def test_confidence_labels_and_withholding():
    assert confidence.label(95) == "Very high research confidence"
    assert confidence.label(59.9) == "Insufficient research confidence"
    few = confidence.compute({"completeness": 1.0, "holdout_ece": 0.02})
    assert few["score"] is None and "Not quantifiable" in few["label"]
    full = confidence.compute({"completeness": 1.0, "freshness_hours": {"a": 1}, "backtest_skill": 0.2, "holdout_ece": 0.0,
                               "min_games": 10, "lineup_certainty": 1.0, "model_prob_sd": 0.0, "mc_se": 0.0})
    assert full["score"] == 100.0


def _schedule(n_games=40, seed=0):
    rng = np.random.default_rng(seed)
    teams = ["A", "B", "C", "D"]
    rows = []
    d0 = pd.Timestamp("2020-01-01")
    for i in range(n_games):
        h, a = rng.choice(teams, 2, replace=False)
        rows.append({"id": f"g{i}", "season": 2020 + i // 20, "game_date": d0 + pd.Timedelta(days=7 * i),
                     "home_team_id": h, "away_team_id": a, "home_score": int(rng.integers(10, 40)),
                     "away_score": int(rng.integers(10, 40)), "neutral_site": False})
    return pd.DataFrame(rows)


@pytest.mark.parametrize("fn,kw", [(elo_ratings, dict(k=20, hfa=50)),
                                   (kalman_ratings, dict(obs_var=169, drift_var_per_day=0.02, hfa_init=2.5))])
def test_ratings_are_pre_game(fn, kw):
    g = _schedule()
    base = fn(g, **kw)
    g2 = g.copy()
    g2.loc[25, "home_score"] += 30  # change one outcome
    pert = fn(g2, **kw)
    pd.testing.assert_frame_equal(base.iloc[:26], pert.iloc[:26])  # that game and earlier are unchanged
    assert not base.iloc[26:].equals(pert.iloc[26:])


def test_llm_numeric_grounding_guard():
    src = '{"p": 0.612, "score": "24-20"}'
    assert numbers_grounded("Home wins with 0.612 probability, 24-20.", src)
    assert not numbers_grounded("Home wins 31-10.", src)


def test_champion_selection_requires_significance_and_holdout():
    from sportsintel.backtest import select_champions

    rng = np.random.default_rng(9)
    rows = []
    for season in range(2010, 2020):
        for g in range(300):
            gid = f"{season}-{g}"
            base = rng.uniform(0.5, 0.8)
            # xgboost clearly better than ridge on selection seasons, but much worse on the 2 holdout seasons
            xgb = base - 0.05 if season < 2018 else base + 0.10
            for target in ("home_win", "margin", "total"):
                for model, loss in (("mean_baseline" if target != "home_win" else "home_rate_baseline", base + 0.2),
                                    ("ridge_regression", base), ("xgboost", xgb)):
                    rows.append({"game_id": gid, "season": season, "target": target, "model": model,
                                 "pred": 0.5, "actual": 1.0, "loss": loss})
    ch = select_champions(pd.DataFrame(rows))
    assert ch["margin"]["champion"] == "ridge_regression"  # vetoed by holdout
    assert any(t["challenger"] == "xgboost" and not t["holdout_not_worse"] for t in ch["margin"]["test_trail"])


def test_qb_rating_uses_only_earlier_games():
    from sportsintel.features.nfl import qb_ratings

    dates = pd.date_range("2020-09-01", periods=6, freq="7D")
    long = pd.DataFrame({"game_id": [f"g{i}" for i in range(6)], "team_id": "T", "game_date": dates, "qb": "QB1"})
    pbp = pd.DataFrame({"game_id": long.game_id, "team_id": "T", "qb_id": "QB1", "qb_plays": 40.0,
                        "qb_epa_total": [4.0, 4.0, 4.0, 4.0, -40.0, 4.0]})
    base = qb_ratings(long, pbp)
    pbp2 = pbp.copy()
    pbp2.loc[4, "qb_epa_total"] = 40.0  # change game 4's own performance
    pert = qb_ratings(long, pbp2)
    pd.testing.assert_series_equal(base.iloc[:5], pert.iloc[:5])  # game 4 and earlier unaffected
    assert pert.iloc[5] > base.iloc[5]
    assert np.isnan(base.iloc[0]) or base.iloc[0] == base.iloc[0]
