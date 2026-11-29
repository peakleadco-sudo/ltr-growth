"""Validation-weighted ensembles (weights learned, never fixed by hand)."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from ..evaluation import log_loss


def fit_weights(preds: dict[str, np.ndarray], y: np.ndarray, kind: str) -> dict[str, float]:
    """Non-negative weights summing to 1 minimising validation log loss (prob) or MSE (reg)."""
    names = list(preds)
    P = np.column_stack([preds[n] for n in names])
    mask = np.isfinite(P).all(axis=1) & np.isfinite(y)
    if kind == "prob":
        mask &= (y == 0) | (y == 1)
    P, yy = P[mask], y[mask]
    k = P.shape[1]

    def obj(w):
        p = P @ w
        return log_loss(p, yy) if kind == "prob" else float(np.mean((p - yy) ** 2))

    w0 = np.full(k, 1 / k)
    res = minimize(obj, w0, method="SLSQP", bounds=[(0, 1)] * k,
                   constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}], options={"maxiter": 500})
    w = np.clip(res.x if res.success else w0, 0, 1)
    w = w / w.sum()
    return {n: float(round(x, 6)) for n, x in zip(names, w) if x > 1e-4}


def combine(preds: dict[str, np.ndarray], weights: dict[str, float]) -> np.ndarray:
    tot = sum(weights.values())
    return sum(preds[n] * w for n, w in weights.items()) / tot
