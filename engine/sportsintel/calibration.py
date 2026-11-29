"""calibrate_probabilities(): Platt scaling / isotonic regression chosen on held-out data."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold

from .evaluation import log_loss

ISOTONIC_MIN_N = 600


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


@dataclass
class Calibrator:
    method: str = "none"  # none | platt | isotonic
    params: dict = field(default_factory=dict)
    _model: object = None

    def transform(self, p) -> np.ndarray:
        p = np.asarray(p, float)
        if self.method == "platt":
            a, b = self.params["a"], self.params["b"]
            return 1 / (1 + np.exp(-(a * _logit(p) + b)))
        if self.method == "isotonic":
            return np.clip(self._model.predict(p), 1e-4, 1 - 1e-4)
        return p


def _fit(method: str, p, y):
    if method == "platt":
        lr = LogisticRegression(C=1e6, max_iter=1000).fit(_logit(p).reshape(-1, 1), y)
        return Calibrator("platt", {"a": float(lr.coef_[0][0]), "b": float(lr.intercept_[0])})
    if method == "isotonic":
        iso = IsotonicRegression(out_of_bounds="clip", y_min=1e-4, y_max=1 - 1e-4).fit(p, y)
        return Calibrator("isotonic", {"n_knots": int(len(iso.X_thresholds_))}, iso)
    return Calibrator("none")


def calibrate_probabilities(p_cal, y_cal, seed: int = 0) -> tuple[Calibrator, dict]:
    """Choose none / Platt / isotonic by 5-fold cross-validated log loss on the calibration set."""
    p_cal, y_cal = np.asarray(p_cal, float), np.asarray(y_cal, float)
    keep = (y_cal == 0) | (y_cal == 1)
    p_cal, y_cal = p_cal[keep], y_cal[keep]
    methods = ["none", "platt"] + (["isotonic"] if len(p_cal) >= ISOTONIC_MIN_N else [])
    scores = {}
    kf = KFold(5, shuffle=True, random_state=seed)
    for m in methods:
        losses = []
        for tr, te in kf.split(p_cal):
            c = _fit(m, p_cal[tr], y_cal[tr])
            losses.append(log_loss(c.transform(p_cal[te]), y_cal[te]))
        scores[m] = float(np.mean(losses))
    # prefer simpler method unless a more complex one improves CV log loss by > 0.001
    best = "none"
    for m in methods[1:]:
        if scores[m] < scores[best] - 0.001:
            best = m
    cal = _fit(best, p_cal, y_cal)
    return cal, {"chosen": best, "cv_log_loss": scores, "n": int(len(p_cal))}
