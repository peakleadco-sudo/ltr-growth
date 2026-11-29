"""Research-confidence score (0-100): quality of the *evidence*, not a win probability.

Each component is a measured quantity mapped to [0, 1]; the score is their
mean x 100. Components that cannot be measured are reported as null and
excluded. If fewer than 5 components are measurable, the score is withheld
and a qualitative label is returned instead.
"""

from __future__ import annotations

import numpy as np

LABELS = [(90, "Very high research confidence"), (80, "High research confidence"),
          (70, "Moderate research confidence"), (60, "Limited research confidence"),
          (0, "Insufficient research confidence")]


def label(score: float | None) -> str:
    if score is None:
        return "Not quantifiable (see qualitative notes)"
    for lo, name in LABELS:
        if score >= lo:
            return name
    return LABELS[-1][1]


def _clip(x):
    return float(np.clip(x, 0.0, 1.0))


def compute(components_raw: dict) -> dict:
    """components_raw keys (all optional):
    completeness (fraction 0-1), freshness_hours (dict input->age), freshness_limits (dict),
    backtest_skill (Brier skill vs climatology), holdout_ece, min_games (int), games_for_full (int),
    lineup_certainty (0-1), model_prob_sd, sensitivity_max_shift, mc_se, cross_source (bool|None)
    """
    c = components_raw
    comp: dict[str, float | None] = {}
    comp["data_completeness"] = _clip(c["completeness"]) if c.get("completeness") is not None else None
    if c.get("freshness_hours"):
        lim = c.get("freshness_limits", {})
        vals = [_clip(1 - max(0.0, age - lim.get(k, 24)) / max(lim.get(k, 24), 1)) if age is not None else 0.0
                for k, age in c["freshness_hours"].items()]
        comp["data_freshness"] = float(np.mean(vals))
    else:
        comp["data_freshness"] = None
    # a Brier skill of 0.20 vs climatology is treated as excellent for game outcomes
    comp["historical_performance"] = _clip(c["backtest_skill"] / 0.20) if c.get("backtest_skill") is not None else None
    comp["calibration"] = _clip(1 - c["holdout_ece"] / 0.08) if c.get("holdout_ece") is not None else None
    if c.get("min_games") is not None:
        comp["sample_size"] = _clip(c["min_games"] / c.get("games_for_full", 8))
    else:
        comp["sample_size"] = None
    comp["lineup_certainty"] = _clip(c["lineup_certainty"]) if c.get("lineup_certainty") is not None else None
    comp["model_agreement"] = _clip(1 - c["model_prob_sd"] / 0.10) if c.get("model_prob_sd") is not None else None
    comp["assumption_sensitivity"] = _clip(1 - c["sensitivity_max_shift"] / 0.15) if c.get("sensitivity_max_shift") is not None else None
    comp["statistical_uncertainty"] = _clip(1 - c["mc_se"] / 0.01) if c.get("mc_se") is not None else None
    if c.get("cross_source") is not None:
        comp["cross_source_verification"] = 1.0 if c["cross_source"] else 0.5
    measured = [v for v in comp.values() if v is not None]
    score = round(100 * float(np.mean(measured)), 1) if len(measured) >= 5 else None
    return {"score": score, "label": label(score), "components": comp, "n_components": len(measured),
            "note": "Describes evidence quality; it is not the probability that the forecast is correct."}
