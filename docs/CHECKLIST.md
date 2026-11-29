# Build checklist: completed vs. not yet operational

Legend: ✅ built **and** tested here · 🟡 built and unit-tested, but needs your credentials to run live · ⛔ not built (deliberately inactive)

## Phase 1: Database
- ✅ 21-table relational schema (all 18 required tables + `entity_xref`, `job_runs`, `leagues`); standardized cross-provider IDs; separate source vs. retrieval timestamps
- ✅ Supabase SQL migration generated from the same schema; applied and tested on PostgreSQL 16
- ✅ Append-only predictions/results (database triggers): tested, deletes and edits are rejected
- ✅ Row Level Security enabled on every table: tested
- 🟡 Your Supabase project: run the migration and set `DATABASE_URL` (SETUP_API_KEYS §1)

## Phase 2: API integrations
- ✅ Resilient HTTP layer: retries, exponential backoff, Retry-After, rate limiting, Redis/disk cache, explicit stale-data flag, `api_logs` with masked keys (tested)
- ✅ nflverse (NFL): live connection tested, operational
- ✅ NBA.com historical exports: live connection tested, operational
- 🟡 SportsDataIO (NBA/NFL current data, injuries, lineups, depth charts, news): adapter built, needs a paid key; trial keys are refused (scrambled data)
- 🟡 API-Sports (cross-verification): adapter built, needs a key
- 🟡 The Odds API (historical market benchmark): adapter built, needs a paid historical plan
- 🟡 Open-Meteo (weather): adapter built; blocked by this build sandbox's network, so it will be verified on your server (no key needed)
- 🟡 Anthropic (plain-language narrative, numeric-grounding guard): built, optional key
- ⛔ Official league websites are not scraped (terms of use). Official NFL injury reports arrive via nflverse.

## Phase 3–5: Import, normalize, validate
- ✅ NFL 1999 → 2026 schedules/results (7,548 games), weekly team stats (EPA), 2018+ player stats, 2015+ official injury reports, archived closing lines, kickoff weather, starting QBs
- ✅ NBA 2010-11 → 2023-24: 17,828 games, 455k player box-score rows, starters
- ✅ Validation: duplicates, impossible scores, double bookings, future "finals"; NBA player-points vs team-points cross-check on 35,656 team-games (0 mismatches)

## Phase 6–9: Models, backtests, calibration
- ✅ Point-in-time features (leakage tests on real data pass)
- ✅ Baselines, Elo, Kalman state-space, logistic, ridge, Poisson/NB GLM, random forest, XGBoost, LightGBM, CatBoost, PyMC Bayesian hierarchical, validation-weighted ensembles; Optuna tuning
- ✅ Walk-forward backtests, NFL 2012–2026 and NBA 2013–2023; complexity-ordered significance-based champion selection; holdout confirmation
- ✅ Calibration: none/Platt/isotonic chosen by CV; reliability diagrams, Brier, log loss, ECE
- ✅ Factor validation (ablation), weather significance study, player-projection validation
- ✅ Champion rule: simplest model unless a more complex one is significantly better **and** not worse on the holdout seasons (regression-tested)
- ✅ Results: NFL 65.7% / log loss 0.626 / ECE 0.021; NBA 66.0% / 0.614 / 0.012 (see METHODOLOGY §11). The archived NFL closing market was more accurate (0.610).

## Phase 10: Simulation
- ✅ Monte Carlo with empirical joint residuals, adaptive count (≥10,000; standard-error target), lineup-uncertainty mixtures, tie/OT handling (tested)

## Phase 11: Dashboard
- ✅ Login-protected Next.js dashboard: Daily Overview, Matchup Analyzer, Player Analytics, Prediction History, Performance, Simulation Center, Models, Integrations. Server-side engine access only.

## Phase 12: Automation
- ✅ Jobs: morning, hourly, T-3h/T-1h/T-15m, post-event, weekly, monthly retrain check, integration checks (run end-to-end here)
- 🟡 n8n workflows (importable JSON) and failure alerts: need your n8n instance and SMTP details
- ✅ Built-in scheduler alternative (`sportsintel scheduler`)

## Phase 13: Prediction tracking
- ✅ Live predictions stored only before the event; every stage kept; results collection and scoring; live vs. backtest always separated
- ✅ First real pre-event NFL forecasts stored 29 Nov 2026 (week 12 + KC @ LA). NE @ LAC was correctly **withheld**: projected QB listed Out on the official report
- ✅ Shadow challenger trained (monthly job) and recorded inside every new forecast; promotion needs ≥100 unseen games and p < 0.05
- ✅ Backtest histories published as `kind=backtest` rows (NFL 3,997, NBA 14,129)

## Phase 14: System validation
- ✅ Unit, infrastructure, PostgreSQL and full-data integration test suites
- ✅ Dashboard production build; browser walk-through (login, every page, simulation scenario)
- ✅ Both Docker images built and smoke-tested (tests inside the engine image; auth redirect on the web image)

## Phase 15: Expansion
- ⛔ NBA **live** forecasting: models validated, but current-season data needs SportsDataIO (see OPERATIONS)
- ⛔ WNBA, MLB, NHL, NCAA Football, NCAA Basketball, UFC/MMA, Premier League, Champions League, MLS, international soccer, ATP, WTA: inactive until a verified data source and a passing backtest exist (per spec: "only activate sports with sufficient verified historical data")
- ✅ NFL play-by-play stats (success rate, early-down EPA, red zone, pressure, PROE) and point-in-time quarterback ratings; margin RMSE improved significantly (p = 0.001)
- ✅ Free deployment path: Supabase + GitHub Actions + Lovable (`docs/FREE_SETUP.md`, `docs/LOVABLE_PROMPT.md`); models and reports stored in the database; on-demand request queue; dashboard access rules tested
- ⛔ Not yet built: NBA on/off and lineup-combination analytics (need play-by-play/lineup feeds); a news/NLP feed beyond SportsDataIO news
