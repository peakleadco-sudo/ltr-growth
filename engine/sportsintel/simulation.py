"""run_monte_carlo_simulation(): game-outcome simulation.

Scores are generated from the model's expected margin and total plus
*empirical* residual pairs (margin residual, total residual) measured on
held-out calibration games. Sampling residual pairs jointly preserves the
observed correlation between margin and total and the sport's real shape
(e.g. NFL key numbers), rather than assuming normality. Lineup uncertainty
is handled as a mixture over availability scenarios, each re-scored by the
model.

Simulation precision (Monte Carlo standard error) is reported separately
from model accuracy: more draws shrink the former, never the latter.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class SimInputs:
    sport: str
    mu_margin: float
    mu_total: float
    resid_margin: np.ndarray
    resid_total: np.ndarray
    tie_after_regulation_prob: float = 0.0  # NFL regular season only
    win_prob_model: float | None = None  # used to break ties in proportion to model belief
    scenarios: list[tuple[float, float, float]] | None = None  # (probability, mu_margin, mu_total)


def _draw(rng, inp: SimInputs, n: int, mu_m: float, mu_t: float):
    k = len(inp.resid_margin)
    idx = rng.integers(0, k, n)
    # small Gaussian kernel so the distribution is not limited to the observed residual set
    bw_m = 1.06 * np.std(inp.resid_margin) * k ** (-1 / 5) * 0.5
    bw_t = 1.06 * np.std(inp.resid_total) * k ** (-1 / 5) * 0.5
    m = mu_m + inp.resid_margin[idx] + rng.normal(0, bw_m, n)
    t = mu_t + inp.resid_total[idx] + rng.normal(0, bw_t, n)
    t = np.maximum(t, np.abs(m))  # both scores non-negative
    home = np.round((t + m) / 2)
    away = np.round((t - m) / 2)
    return home.clip(min=0), away.clip(min=0)


def _resolve_ties(rng, inp: SimInputs, home, away):
    tie = home == away
    if not tie.any():
        return home, away, np.zeros_like(home, dtype=bool)
    n = int(tie.sum())
    p_home = inp.win_prob_model if inp.win_prob_model is not None else 0.5
    stays_tied = rng.random(n) < inp.tie_after_regulation_prob
    home_wins_ot = rng.random(n) < p_home
    inc = 3 if inp.sport == "NFL" else int(rng.integers(1, 8))
    h, a = home.copy(), away.copy()
    ti = np.where(tie)[0]
    win = ti[~stays_tied & home_wins_ot]
    lose = ti[~stays_tied & ~home_wins_ot]
    h[win] += inc
    a[lose] += inc
    final_tie = np.zeros_like(home, dtype=bool)
    final_tie[ti[stays_tied]] = True
    return h, a, final_tie


def run_monte_carlo_simulation(inp: SimInputs, min_sims: int = 10_000, max_sims: int = 200_000,
                               target_se: float = 0.0025, seed: int = 12345, batch: int = 10_000) -> dict:
    rng = np.random.default_rng(seed)
    homes, aways, ties = [], [], []
    n = 0
    scen = inp.scenarios or [(1.0, inp.mu_margin, inp.mu_total)]
    probs = np.array([s[0] for s in scen], float)
    probs = probs / probs.sum()
    while True:
        counts = rng.multinomial(batch, probs)
        for (p, mm, mt), c in zip(scen, counts):
            if c == 0:
                continue
            h, a = _draw(rng, inp, int(c), mm, mt)
            h, a, t = _resolve_ties(rng, inp, h, a)
            homes.append(h)
            aways.append(a)
            ties.append(t)
        n += batch
        H = np.concatenate(homes)
        p_home = float(np.mean(H > np.concatenate(aways)))
        se = float(np.sqrt(max(p_home * (1 - p_home), 1e-9) / n))
        if n >= min_sims and (se <= target_se or n >= max_sims):
            break
    H, A, T = np.concatenate(homes), np.concatenate(aways), np.concatenate(ties)
    M, TOT = H - A, H + A

    def pct(x, q):
        return [float(v) for v in np.percentile(x, q)]

    hist_m, edges_m = np.histogram(M, bins=np.arange(np.floor(M.min()) - 0.5, np.ceil(M.max()) + 1.5, 1))
    top = np.argsort(-hist_m)[:60]
    margin_dist = sorted([{"margin": float(edges_m[i] + 0.5), "p": float(hist_m[i] / n)} for i in top], key=lambda x: x["margin"])
    tot_hist, tot_edges = np.histogram(TOT, bins=40)
    return {
        "n_simulations": int(n), "seed": seed,
        "p_home_win": float(np.mean(H > A)), "p_away_win": float(np.mean(A > H)), "p_tie": float(np.mean(T)),
        "mc_standard_error": {"p_home_win": se},
        "expected_score": {"home": float(H.mean()), "away": float(A.mean())},
        "median_score": {"home": float(np.median(H)), "away": float(np.median(A))},
        "margin": {"mean": float(M.mean()), "median": float(np.median(M)), "sd": float(M.std()),
                   "interval_80": pct(M, [10, 90]), "interval_95": pct(M, [2.5, 97.5])},
        "total": {"mean": float(TOT.mean()), "median": float(np.median(TOT)), "sd": float(TOT.std()),
                  "interval_80": pct(TOT, [10, 90]), "interval_95": pct(TOT, [2.5, 97.5])},
        "home_score_interval_80": pct(H, [10, 90]), "away_score_interval_80": pct(A, [10, 90]),
        "margin_distribution": margin_dist,
        "total_histogram": [{"low": float(tot_edges[i]), "high": float(tot_edges[i + 1]), "p": float(c / n)}
                            for i, c in enumerate(tot_hist)],
        "scenarios": [{"p": float(p), "mu_margin": float(mm), "mu_total": float(mt)} for p, mm, mt in scen],
        "notes": "Monte Carlo SE measures simulation precision only, not model accuracy.",
    }
