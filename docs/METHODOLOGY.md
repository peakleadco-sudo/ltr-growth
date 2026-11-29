# Methodology

This document explains how every number on the dashboard is produced. Everything described here is implemented in `engine/sportsintel/` and covered by tests.

## 1. Data

| Source | Sport | Content | Status |
|---|---|---|---|
| nflverse (open data, GitHub) | NFL | Schedules and results 1999→present, kickoff weather, roof/surface, rest days, starting QBs, archived closing lines; weekly team & player statistics including EPA and CPOE (1999→); **official NFL injury reports** (2009→) | Operational, refreshed automatically |
| NBA.com stats exports (public GitHub mirror) | NBA | Team game totals and player box scores (including DNP records), 2010-11 → 2023-24, regular season and playoffs | Operational (historical only) |
| SportsDataIO | NBA, NFL | Current-season games, box scores, injuries, starting lineups, depth charts, news | Implemented; needs a paid key |
| API-Sports | NBA, NFL | Fixtures/scores for independent cross-verification | Implemented; needs a key |
| The Odds API | NBA, NFL | Historical market snapshots (research benchmark only) | Implemented; needs a paid key |
| Open-Meteo | NFL | Kickoff-hour forecasts for outdoor stadiums | Implemented; no key needed |

**Identifiers.** Teams use canonical IDs (`NFL-KC`, `NBA-BOS`). Relocated franchises map to one ID (OAK→LV, SD→LAC, STL→LA, NJN→BKN, NOH→NOP). Every provider ID is mapped through `entity_xref`. Each record stores its `source`, the provider's own timestamp (`source_updated_at`) and our retrieval time (`retrieved_at`) separately.

**Validation (`validate_data`).** Duplicate events, self-matchups, a team booked twice on one date, scores outside plausible ranges, NBA ties, "final" games dated in the future, missing scores, and team box-score points that disagree with the game score. For the NBA, **sum of player points = team points** is cross-checked on all 35,656 team-games: 0 mismatches. Games failing a critical check are excluded from training and evaluation, never "repaired".

**No silent staleness.** HTTP calls retry with exponential backoff and honour `Retry-After`. If a provider still fails, the error is recorded and raised. Cached data is used only when a caller explicitly allows it, and is then flagged `stale`. Every call is logged in `api_logs`, with credentials masked.

## 2. Point-in-time features

For a game *G*, every feature is computed **only from games completed before G**:
- **Ratings:** Elo (margin-of-victory multiplier, between-season regression) and a **Kalman-filter state-space** strength model in points, which also learns home advantage. Pre-game values are recorded *before* each update.
- **Rolling statistics:** exponentially weighted means (shifted by one game) plus season-to-date means **shrunk toward the prior estimate** with weight k/(n+k). Small samples move little, and one unusual game doesn't swing the estimate. The league-average fallback uses only earlier dates.
- **Opponent adjustment / strength of schedule:** margin plus the opponent's pre-game strength; EWMA of opponents faced.
- **Schedule:** rest days, back-to-backs, games in the last 4/7 days, travel distance from the previous venue, time-zone shift relative to the home time zone, altitude.
- **NFL specifics:** offensive/defensive EPA per play, yards per play, turnovers/takeaways, sack rates (pass protection/rush), explosive-play rate, CPOE, QB change and QB experience; **play-by-play** success rate, early-down EPA, red-zone touchdown rate, pressure rate (where QB hits were charted) and pass rate over expected; a **quarterback rating** for the listed starter (decayed, play-weighted QB EPA per play from his earlier games only, shrunk toward the point-in-time level of quarterbacks in their first three starts, so a backup starting lowers the rating automatically); official injury-report counts (Out/Doubtful overall, QB, offensive line), roof, surface, kickoff wind and temperature.
- **NBA specifics:** possessions, pace, offensive/defensive/net rating, the four factors (eFG%, TOV%, ORB%, FTr) for and against, 3-point rate, TS%. **Player availability:** the share of the team's recent rotation minutes and production (game score) that did not play. Inactive lists are public before tip-off, so live use requires confirmed lineups from SportsDataIO.
- **Rule and environment changes:** a limited-attendance flag (2020 NFL, 2020-21 NBA) and the NBA 2020 bubble games marked neutral.

Unknown inputs stay **missing**, never zero. An unpublished injury report or a missing outdoor weather forecast is NaN and is flagged by the risk agent.

**Leakage tests.** `tests/test_integration.py` changes the result of one real 2020 NFL game, rebuilds all features, and asserts that every feature of that game and all earlier games is identical, while later games change. Unit tests verify the same for Elo, Kalman and rolling statistics.

## 3. Models (separate per sport and per target)

| Target | Candidates |
|---|---|
| Home win probability | home-rate baseline, Elo, L2 logistic regression, random forest, XGBoost, LightGBM, CatBoost, **plus** probabilities implied by every margin model, plus a validation-weighted ensemble |
| Margin (home − away) | mean baseline, Kalman state-space, ridge, random forest, XGBoost, LightGBM, CatBoost, **Bayesian hierarchical model (PyMC)**: team-specific home advantage partially pooled, shrinkage prior on coefficients, Student-t errors, ADVI |
| Total points | mean baseline, ridge, **Poisson / negative-binomial GLM** (statsmodels; switches to NB when over-dispersed), random forest, XGBoost, LightGBM, CatBoost, ensemble |

Hyper-parameters are tuned with **Optuna** (TPE) on the validation split only. Ensemble weights are non-negative and sum to one, and are **learned** by minimising validation log loss or MSE. An ensemble is just another candidate and must earn its place.

## 4. Walk-forward backtesting

For each test season *S*:
```
train        seasons first_train … S-2
validation   first half of S-1   → hyper-parameters, ensemble weights, residual scale
calibration  second half of S-1  → choice and fit of none / Platt / isotonic
test         season S            → never touched by any fitting step
```
The **deployed** models use exactly this protocol with S = the live season. What was backtested is what runs. NFL is tested on 2012 → 2026 (the current season's completed games); NBA on 2013-14 → 2023-24.

**Champion selection (complexity-ordered significance test).** Models are ordered from simplest to most complex. A more complex model replaces the current champion only if its mean per-game loss is lower on the *selection seasons* **and** a one-sided paired t-test on the per-game loss differences gives p < 0.05. The last two seasons are a **holdout** that confirms the choice. A sport is *activated* only if the champion beats the home-rate baseline on both.

## 5. Calibration

On the calibration split, the engine compares *none*, *Platt scaling* and *isotonic regression* (isotonic only with ≥600 games) by 5-fold cross-validated log loss. It prefers the simpler option unless a more complex one improves log loss by more than 0.001. Reliability diagrams (with 95% intervals per bin), Brier score, log loss and expected calibration error (ECE) are reported for backtests and live forecasts separately.

## 6. Monte Carlo simulation

The simulator draws joint (margin, total) residual pairs from held-out calibration games, with a small kernel jitter, around the champion's expected margin and total. This keeps the real correlation between margin and total and the sport's real shape (for example NFL key numbers) instead of assuming normality. Scores are rounded. Ties go to overtime in proportion to the model's win probability; NFL regular-season games can stay tied at the empirical rate. **Lineup uncertainty** is a mixture: each *Questionable* QB/RB/WR/TE is in or out with the empirically measured probability that a questionable player at that position plays, and the model re-scores every scenario. At least 10,000 simulations always run, increasing until the Monte Carlo standard error of the win probability is ≤ 0.25 percentage points (max 200,000). Simulation precision is reported separately from model accuracy.

## 7. Multi-agent workflow and decision engine

1. **Data collection:** freshness and provenance of every input; flags a failing primary source and missing latest box scores.
2. **Statistical analysis:** pre-game team profiles, season splits, Welch test of margin differences, and the "key advantages": per-feature contributions (in points) from the validated ridge model.
3. **Injury & news:** official report for the game week, projected QB vs report status (contradictions are critical), news feed when configured (always labelled as reports, not confirmations).
4. **Matchup:** unit-vs-unit comparisons, situational factors, head-to-head (context only; not a model input).
5. **Machine learning:** every candidate's calibrated output, plus the champion.
6. **Simulation:** as in §6.
7. **Historical market research:** model vs archived closing market over the backtest (benchmark only).
8. **Risk & uncertainty:** missing inputs, model disagreement, extreme probabilities, small samples, missing weather.
9. **Independent verification:** event identity, date and teams vs schedule, not started, no duplicates, cross-source status, injury report validity, every model and the simulation executed, provenance recorded, **no future information**, champion vs simulation and vs Elo consistency. Any critical failure → **INSUFFICIENT VERIFIED DATA**; nothing is published.
10. **Performance optimisation:** after events, compares live results with backtest expectations, checks calibration drift, evaluates the shadow challenger, and proposes, never applies, changes.

The **decision engine** publishes the calibrated champion probability and the simulated score distribution. Agents add evidence and challenges but do not vote, because they share the same underlying data and their agreement isn't independent confirmation.

## 8. Research confidence (0–100)

The mean of measurable components, each mapped to [0, 1]: data completeness, data freshness vs limits, backtest Brier skill (holdout), holdout calibration error, games played this season, lineup certainty, model agreement, sensitivity to lineup scenarios, Monte Carlo error, and cross-source verification. If fewer than 5 components are measurable, the score is withheld and a qualitative label is shown. Categories: 90+ very high, 80–89 high, 70–79 moderate, 60–69 limited, <60 insufficient. They describe evidence quality, not the chance of being correct.

## 9. Champion / challenger and versioning

Every deployment writes a `joblib` artifact with its SHA-256 (verified on load) and a `model_versions` row per target. Earlier champions are retired, never deleted, and can be re-activated from the Models page. Monthly, a **challenger** is trained on the newest data and runs in **shadow mode**: its probability is stored inside each live prediction. It's promoted only after ≥100 completed games it had not seen, with a significantly lower log loss (paired test, p < 0.05).

## 10. Prediction tracking

Live predictions can be stored only *before* the event starts, and every stage (morning, T-3h, T-1h, T-15m, manual) is kept. Database triggers make the `predictions` and `prediction_results` tables **append-only**: deletes and edits of a stored forecast are rejected. Metrics use one prediction per game (the last one before the start), and are always reported separately for live forecasts and backtests: accuracy, Brier, log loss, ECE, margin and total MAE/RMSE, by sport, by confidence category and over time.

## 11. Results (walk-forward backtests, generated 29 Nov 2026; NFL updated after the QB/play-by-play upgrade)

These are **retrospective backtests**: each season was predicted by models trained only on earlier seasons, using point-in-time features. They are not live results. Live results accumulate on the Performance page from the first stored forecasts (29 Nov 2026) onward.

### Win probability

| | NFL (2012 → 2026, 3,983 games) | NBA (2013-14 → 2023-24, 14,129 games) |
|---|---|---|
| Champion | logistic regression | logistic regression |
| Log loss (lower = better) | **0.623** (Elo 0.631, home-team baseline 0.699) | **0.614** (Elo 0.624, baseline 0.683) |
| Brier score | 0.217 (baseline 0.248) | 0.213 (baseline 0.245) |
| Correct winner | **65.4%** (baseline 55.7%) | **66.0%** (baseline 57.1%) |
| Calibration error (ECE, pooled) | see Performance page | **0.012** |
| Holdout confirmation | 2025–26: **0.616** vs Elo 0.637 | 2022–23: 0.621 vs Elo 0.636 |

**Effect of the NFL upgrade (QB ratings, play-by-play stats, consistent score model)**, compared on the same 3,983 unseen games: win-probability log loss 0.6261 → 0.6234 (paired test p = 0.064, borderline), holdout 0.6253 → 0.6157, **margin RMSE 13.24 → 13.11 (p = 0.001, significant)**, total RMSE 13.53 → 13.48. Gap to the archived market narrowed from 0.0167 to 0.0140.

Several gradient-boosting models and ensembles were trained and tested. None beat the regularised linear models by a statistically significant margin, so by design they are **not** the champions. More complex is not automatically better.

### Scores

| | NFL | NBA |
|---|---|---|
| Margin champion / RMSE | ridge, 13.1 pts (mean baseline 14.3) | ridge, 13.0 pts (baseline 14.2) |
| Total champion / RMSE | ridge, 13.5 pts (baseline 14.1) | ridge, 18.7 pts (baseline 25.1) |

### Historical market benchmark (NFL, research only)

On 3,982 games the archived closing market had log loss **0.610** vs the model's **0.623** (0.626 before the upgrade). The market was the better forecaster, and the gap is statistically significant (p < 0.001). The model's value lies in transparent, calibrated, verified probabilities, not in a demonstrated edge over the market.

### Which factors matter (walk-forward ablation, last 6 seasons)

| Factor group | NFL | NBA |
|---|---|---|
| Injuries / player availability | **significant** (p = 0.025) | **significant** (p < 0.0001) |
| Quarterback rating & changes | borderline (p = 0.052) | n/a |
| Play-by-play efficiency (success rate, red zone, pressure) | not significant alone (p = 0.090); jointly with QB ratings the margin gain is significant | n/a |
| Rest & travel | not significant | **significant** (p = 0.0001) |
| Altitude | n/a | **significant** (p = 0.02) |
| Recent form (last 5/10) | not significant | not significant |
| Weather (totals model) | not significant out-of-sample | indoor: not applicable |

**Weather study (NFL, 3,795 outdoor games):** wind lowers scoring by 0.18 points per km/h (p = 5×10⁻¹¹), and 0.13 points per km/h remain after pre-game expectations. Freezing temperatures are not significant.

### Player projections

Opponent-adjusted, shrunk projections are about as accurate as a season-average baseline (within ±2% MAE for every stat). They are shown as context, with empirical 80% ranges (79–91% coverage), and are not claimed as an edge.

### Consistency of scores and probabilities

Projected scores and simulations always use the margin model behind the published win probability (or the margin champion when the probability comes from a classifier). After the upgrade, the NFL margin champion is ridge regression, which uses injuries and quarterback ratings, so injury and QB scenarios move both the probability and the projected score.
