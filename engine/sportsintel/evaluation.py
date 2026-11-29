"""Forecast scoring, calibration diagnostics and significance tests."""

from __future__ import annotations

import numpy as np
from scipy import stats

EPS = 1e-6


def brier(p, y) -> float:
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def log_loss(p, y) -> float:
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def per_game_log_loss(p, y) -> np.ndarray:
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    y = np.asarray(y, float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def accuracy(p, y) -> float:
    p, y = np.asarray(p, float), np.asarray(y, float)
    m = y != 0.5
    return float(np.mean((p[m] > 0.5) == (y[m] == 1))) if m.any() else float("nan")


def reliability(p, y, n_bins: int = 10) -> dict:
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, n_bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, n_bins - 1)
    bins = []
    ece = 0.0
    for b in range(n_bins):
        m = idx == b
        n = int(m.sum())
        if n == 0:
            continue
        mp, my = float(p[m].mean()), float(y[m].mean())
        se = float(np.sqrt(max(my * (1 - my), 1e-9) / n))
        bins.append({"bin_low": float(edges[b]), "bin_high": float(edges[b + 1]), "n": n, "mean_pred": mp,
                     "observed": my, "observed_ci95": [max(0.0, my - 1.96 * se), min(1.0, my + 1.96 * se)]})
        ece += n / len(p) * abs(mp - my)
    return {"bins": bins, "ece": float(ece), "n": int(len(p))}


def prob_metrics(p, y) -> dict:
    rel = reliability(p, y)
    base = np.full(len(y), np.mean(y)) if len(y) else np.array([])
    return {"n": int(len(y)), "brier": brier(p, y), "log_loss": log_loss(p, y), "accuracy": accuracy(p, y),
            "ece": rel["ece"], "brier_skill_vs_climatology": 1 - brier(p, y) / max(brier(base, y), EPS) if len(y) else None}


def reg_metrics(pred, y) -> dict:
    pred, y = np.asarray(pred, float), np.asarray(y, float)
    e = pred - y
    return {"n": int(len(y)), "mae": float(np.mean(np.abs(e))), "rmse": float(np.sqrt(np.mean(e ** 2))),
            "bias": float(np.mean(e)), "r2": float(1 - np.sum(e ** 2) / max(np.sum((y - y.mean()) ** 2), EPS))}


def paired_test(loss_a, loss_b, n_boot: int = 2000, seed: int = 7) -> dict:
    """Is model B better than A?  Positive mean_diff = B has lower loss.

    Returns a one-sided p-value from a Diebold-Mariano style t-test on per-game
    loss differences and a bootstrap 95% CI for the mean difference.
    """
    d = np.asarray(loss_a, float) - np.asarray(loss_b, float)
    n = len(d)
    if n < 30:
        return {"n": n, "mean_diff": float(d.mean()) if n else 0.0, "p_value": 1.0, "ci95": [0.0, 0.0]}
    se = d.std(ddof=1) / np.sqrt(n)
    t = d.mean() / se if se > 0 else 0.0
    p = float(1 - stats.t.cdf(t, n - 1))
    rng = np.random.default_rng(seed)
    boots = np.array([d[rng.integers(0, n, n)].mean() for _ in range(n_boot)])
    return {"n": n, "mean_diff": float(d.mean()), "t_stat": float(t), "p_value": p,
            "ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]}
