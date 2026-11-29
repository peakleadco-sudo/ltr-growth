# Lovable prompt

Do Steps 1–4 of `docs/FREE_SETUP.md` first, so the database, data and Edge Function exist. Then, in Lovable, connect your **existing** Supabase project and paste everything between the two `=====` lines as the first message.

If Lovable runs out of daily messages part-way, continue later with:
*"Continue building the remaining pages exactly as specified in my original prompt. Do not change the database."*

=====

Build a private, read-only research dashboard called **"Sports Intelligence"** for a quantitative sports-forecasting engine. The Supabase project I connected ALREADY contains all tables, views, security policies and data. A separate Python engine (running on GitHub Actions) writes all data.

## Absolute rules
1. **Do NOT create, alter or drop any database tables, views, policies, functions or migrations.** Only read with the Supabase JS client. The single write allowed is inserting into `engine_requests` (described below).
2. **Never compute, estimate or invent statistics or probabilities in the frontend.** Display the stored numbers exactly (formatting and rounding only). If data is missing, show "—" or an empty state. Never show placeholder or sample data.
3. No betting features: no odds entry, no stake inputs, no "best bets", no sportsbook links. Show this footer on every page: *"Research & simulation only. Probabilities are estimates, never guarantees. No wagering."*
4. Every page requires login. Use Supabase Auth with email + password. Build a login page only (no sign-up page; accounts are created by the owner). Redirect signed-out users to /login. Add a logout button.
5. Team IDs look like `NFL-KC` or `NBA-BOS`. Display the part after the dash (e.g. `KC`), or the team `name` from `teams`.
6. All times are stored in UTC. Show them in the viewer's local time with the timezone abbreviation.

## Design
Professional dark analytics theme (deep navy background, slate cards, one blue accent), responsive (works on phones), left sidebar navigation (collapses to a top menu on mobile). Use Recharts for charts. Two-series charts use blue `#338ced` and orange `#e76624`. Every chart has hover tooltips and a legend when it shows more than one series. Use tabular numbers.

Sidebar: Daily Overview · Matchup Analyzer · Player Analytics · Prediction History · Performance · Simulation Center · Models · Integrations. Pages with sport data have an **NFL / NBA** toggle.

## Data available (read-only)

**Views (prefer these):**
- `v_upcoming_forecasts`: scheduled games in the next 8 days, each with its latest live prediction: `game_id, sport, season, week, start_time_utc, venue_name, home_team_id, away_team_id, home_team, away_team, prediction_id, prediction_status ('published' | 'insufficient_data' | null), stage, predicted_at, prob_home_win, prob_away_win, prob_tie, projected_winner_team_id, proj_home_score, proj_away_score, proj_margin, proj_total, research_confidence, confidence_label`.
- `v_prediction_history`: every prediction with its result: `prediction_id, kind ('live' | 'backtest'), stage, status, sport, created_at, event_start_utc, game_date, season, home_team_id, away_team_id, projected_winner_team_id, prob_home_win, proj_home_score, proj_away_score, research_confidence, confidence_label, model_version_id, home_score, away_score, correct_winner (bool|null), brier, log_loss, margin_error, total_error`.
- `v_player_directory`: `player_id, sport, name, team_id, games, last_season`.

**Tables:**
- `teams(id, league_id, abbreviation, name)`; `sports(id, name, active, activation_reason)`
- `games(id, league_id, season, week, start_time_utc, game_date, home_team_id, away_team_id, venue_name, status, home_score, away_score)`
- `predictions(id, game_id, sport_id, kind, stage, status, created_at, prob_home_win, research_confidence, confidence_label, payload jsonb)`. `payload` is the full forecast document (structure below).
- `injuries(team_id, player_name, position, report_status, injury, season, week, league_id, source_updated_at)`
- `player_statistics(player_id, team_id, game_id, season, week, game_date, minutes, stats jsonb)`. NFL `stats` keys include `name, position, opponent, passing_yards, passing_tds, rushing_yards, receiving_yards, receptions, targets, fantasy_points_ppr`; NBA keys include `name, pts, reb, ast, stl, blk, tov, fg3m, fgm, fga`.
- `research_reports(sport_id, kind, payload jsonb, generated_at)`, where `kind` is one of `backtest | factors | weather | players | performance`
- `model_versions(id, sport_id, target, model_type, status ('champion'|'challenger'|'retired'), created_at, train_seasons, artifact_sha256)`
- `data_sources(id, name, purpose, status, configured, last_success_at, last_test_at, last_error, rate_limit_remaining, coverage)`
- `api_logs(source, ok, status_code, latency_ms, created_at)`; `job_runs(job, status, started_at, finished_at, error)`
- `engine_requests(id, kind, params, status, result jsonb, error, requested_by, created_at, finished_at)`, readable only for your own rows

**`predictions.payload` when `status = 'published'`:**
`matchup, event_time_utc, venue, stage, prediction_timestamp, projected_winner {team_id, probability}, probabilities {home_win, away_win, tie, simulation_home_win, source}, projected_score {mean{home,away}, median{home,away}, home_interval_80[2], away_interval_80[2], margin, total, margin_interval_80[2], margin_interval_95[2], total_interval_80[2], total_interval_95[2]}, research_confidence {score (0-100 or null), label, components {name: 0..1 or null}, note}, key_statistical_advantages [{feature, favors, contribution_pts, value}], model_agreement {prob_sd, prob_range[2], n_models, by_model {model: prob}, independence_note}, injuries {official_report_published, report_week, report_last_modified, home_projected_qb, away_projected_qb, listed [{team_id, player_name, position, report_status, injury}], news_status}, projected_player_performance [{name, team_id, stat, projection, interval_80[2], games_used}], risks [{severity, message}], data_freshness {input: hours}, weather (object or null), sources [{source, role}], model_versions {target: id}, simulation {n_simulations, mc_standard_error {p_home_win}, margin_distribution [{margin, p}], total_histogram [{low, high, p}], notes}, agents {name: {agent, status, summary, flags, data}}, explanation (text), explanation_llm (optional text), disclaimer`.
When `status = 'insufficient_data'`: `payload.status = "INSUFFICIENT VERIFIED DATA"` and `payload.reasons` (array of strings).

**`research_reports.payload` by kind:**
- `backtest`: `protocol {test_seasons[], description}`, `champions {home_win|margin|total: {champion, selection_mean_loss {model: loss}, holdout_mean_loss {model: loss}, holdout_seasons[], test_trail [{challenger, vs, mean_diff, p_value}]}}`, `pooled {home_win: {model: {n, log_loss, brier, accuracy}}, margin: {model: {n, rmse, mae}}, total: {...}}`, `by_season [{target, model, season, n, log_loss, brier, accuracy, ece, rmse, mae}]`, `market_benchmark {n, model_log_loss, market_log_loss, correlation, note} | null`, `activation {active, reason}`, `champion_pooled {home_win: {model, reliability {ece, bins [{mean_pred, observed, n, observed_ci95[2]}]}}}`.
- `factors`: `seasons[], method, results {key: {target, group, rmse_with, rmse_without, p_value, verdict}}`.
- `weather`: `applicable, conclusion, n_outdoor_games, seasons[2], total_points {coef_per_kph_wind, p_wind, coef_freezing, p_freezing}, total_minus_pregame_expectation {...}, note` (or `applicable: false, reason`).
- `players`: `stats {stat: {n, mae_model, mae_naive_season_avg, improvement_pct, interval80_coverage}}`.
- `performance`: `live {overall {n, accuracy, brier, log_loss, ece, mae_margin, rmse_margin, reliability {bins[]}}, by_confidence {label: {...}}, rolling [{period, n, accuracy, brier}]}, backtest {...same...}, challenger {reason, n} | null, optimization {data {proposals [{type, reason}]}}`.

## Pages

**1. Daily Overview** (`/`): NFL/NBA toggle. Table from `v_upcoming_forecasts` filtered by sport, ordered by `start_time_utc`: kickoff, matchup (`away @ home`, link to game page), forecast (projected winner code + its probability = max(prob_home_win, 1−prob_home_win), with stage and "x min ago"), projected score `away–home`, confidence `score · label`. If `prediction_status = 'insufficient_data'`, show a red "Insufficient verified data" badge. If null, show "not yet run". Each row has a **Run forecast** button (see "Running the engine"). Right column: data freshness from `data_sources` (status badge + last_success_at as "x h ago"), and the latest official injury report (`injuries` for the sport, max season, max week of that season, report_status in Out/Doubtful/Questionable) with colored status badges. If `sports.active` is false for the sport, show an amber banner with `activation_reason`.

**2. Game detail** (`/games/:id`): header with matchup, local kickoff time, venue, status/final score. Load the latest `predictions` row for the game (kind 'live'). If insufficient: big red "INSUFFICIENT VERIFIED DATA" card listing `payload.reasons`. If published, show:
- Projected winner and probability. A horizontal split bar (away orange / tie grey / home blue) with percentages. The `probabilities.source` text and the simulation cross-check.
- The explanation text (prefer `explanation_llm` when present).
- Research confidence card: big score, label, a table of components as percentages ("n/a" for null). Subtitle: "Evidence quality, not win chance".
- Projected score table (mean, median, 80% interval for each team) plus margin and total with their 80%/95% intervals. A bar chart of `simulation.margin_distribution` (x = margin, bars blue for > 0, orange for < 0). Note: "N simulations · MC s.e. X (precision of the simulation, not model accuracy)".
- Key statistical advantages table (feature, favors, ±pts).
- Model agreement (SD, range, the independence note) and an expandable table of `by_model`.
- Injuries & availability (`injuries.listed` with badges, report week, projected QBs).
- Risks list, data freshness table, model versions, weather if present.
- Projected player performance table, with the note: "Validated: about as accurate as season averages; shown as context."
- Collapsible "Underlying data & methodology": each agent from `payload.agents` as a collapsible item (status badge, summary, pretty-printed JSON), plus sources and the disclaimer.
- Below: a history table of all live predictions for this game (created, stage, status, P(home)), labelled "All stored, never edited".

**3. Matchup Analyzer** (`/matchup`): sport toggle, away team select, home team select (from `teams` for that league), simulations number input (1,000–200,000, default 20,000), neutral-site checkbox, **Compare teams** button. Submits an engine request of kind `simulate` (see "Running the engine"). While waiting, show a progress state "Running on the engine (usually 2–4 minutes)…" and poll. Render the result:
- `result.as_of` note and `result.note`.
- Split probability bar using `result.p_home_win`; stats: champion P(home), simulated P(home) (`result.simulation.p_home_win`), median score (`result.simulation.median_score`), margin 80% interval (`result.simulation.margin.interval_80`).
- Margin distribution chart from `result.simulation.margin_distribution`.
- "Statistical comparison" table from `result.team_profiles` (metric, away, home), plus Elo/state-space ratings from `result.ratings`.
- Key advantages (`result.key_advantages`) and all-model probabilities (`result.prob_by_model`, mark `result.champions.home_win` as champion).
- `result.assumptions` (if any) in small text.

**4. Simulation Center** (`/simulate`): same as Matchup Analyzer plus optional scenario inputs, sent as `params.overrides` (only include filled fields). Allowed keys and ranges:
- NFL: `home_rest_days`, `away_rest_days` (3–21); `home_inj_out`, `away_inj_out` (0–25); `home_inj_qb_out`, `away_inj_qb_out` (0–1); `home_inj_ol_out`, `away_inj_ol_out` (0–5); `home_qb_changed`, `away_qb_changed` (0–1); `wind_kph_outdoor` (0–80); `cold_outdoor` (0–1); `home_travel_km`, `away_travel_km` (0–12000); `neutral` (0–1).
- NBA: `home_rest_days`, `away_rest_days` (1–10); `home_b2b`, `away_b2b` (0–1); `home_miss_min_share`, `away_miss_min_share`, `home_miss_prod_share`, `away_miss_prod_share` (0–0.9); `home_star_out`, `away_star_out` (0–1); `home_games_last_7d`, `away_games_last_7d` (0–5); `home_travel_km`, `away_travel_km` (0–6000); `neutral` (0–1).

Use friendly labels (e.g. "Home QB out (0/1)"). When overrides are used, ALSO submit a second request without overrides and show "Scenario effect: P(home) X → Y (±Z pts); margin A → B". Show `result.overrides_applied` and `result.assumptions`.

**5. Player Analytics** (`/players`): sport toggle; search box querying `v_player_directory` (name ilike %q%, order by last_season desc, games desc, limit 20). On selecting a player, query that player's `player_statistics` rows (order by game_date). Show:
- Season averages table (group rows by season in the frontend: averages of the stat keys only).
- Last-25-games table with opponent (`stats.opponent` for NFL).
- A distribution summary over the last 40 games (mean, 10th / 50th / 90th percentile; simple descriptive statistics of stored values are allowed).
- The projection-accuracy table from `research_reports` (kind 'players').

**6. Prediction History** (`/history`): toggles for sport and **Live (pre-event)** vs **Backtest**. Paginated table (100 per page, newest first) from `v_prediction_history`: event date, matchup (link), status badge, forecast (winner + probability), projected score, result (score + ✓/✗ badge; "pending" if no result; "tie" if correct_winner is null), Brier, margin error, confidence label, model version. Subtitle for Live: "Stored before the event; never edited or deleted." For Backtest: "Retrospective walk-forward predictions, not pre-event forecasts."

**7. Performance** (`/performance`): sport toggle. Two clearly separated sections:
- **Live forecasts:** from `research_reports` kind 'performance' → `live`. Stat tiles (evaluated games, winner accuracy, Brier, log loss, ECE, margin MAE/RMSE), a reliability diagram (scatter of `bins` mean_pred vs observed with 95% interval error bars and a dashed diagonal; dot size ∝ n), accuracy by confidence category, champion-vs-challenger text, optimization proposals. If `n` is 0, show "No evaluated live forecasts yet".
- **Walk-forward backtest:** from kind 'backtest'. Tiles (win-probability champion, holdout log loss vs home-rate baseline, margin champion with RMSE, sport status from `activation`), a line chart of log loss by test season for the champion vs `elo` (from `by_season` where target = 'home_win'), a reliability diagram from `champion_pooled.home_win.reliability.bins` (title includes ECE), a model comparison table from `pooled.home_win` sorted by log loss (champion badge), a collapsible significance trail, score projection errors (margin/total champion RMSE/MAE), and the market benchmark card (games, model log loss, market log loss, correlation, note: "A lower market log loss means the archived market was the better forecaster. Used for historical research only.").
- **Which factors matter:** table from kind 'factors' (target, group, RMSE with/without, p-value, verdict badge).
- **Weather impact study:** from kind 'weather' (conclusion text plus a coefficient table, or the not-applicable reason).
- **Player projection validation:** table from kind 'players'.

**8. Models** (`/models`): `sports` table (name, validated = active, reason). `model_versions` table (id, sport, target, model_type, status badge, train_seasons, created_at, first 12 characters of artifact_sha256). Read-only.

**9. Integrations** (`/integrations`): `data_sources` table: name, purpose, status badge (operational = green, failing = red, not_configured = amber), key configured, last success ("x h ago"), last test, rate limit remaining, last_error (red, truncated) when failing. Below: calls and errors in the last 24 h per source from `api_logs`, and the 30 most recent `job_runs` (job, status, started, finished, error). Buttons **Refresh NFL data** and **Collect results** submit engine requests of kind `job` with `params = {"name": "refresh_data", "sport": "NFL"}` or `{"name": "post_event", "sport": "NFL"}`.

## Running the engine (the only write)
To run a forecast, simulation or job:
1. Insert into `engine_requests`: `{ id: crypto.randomUUID(), kind, params, status: 'queued', requested_by: (await supabase.auth.getUser()).data.user.id }`. Kinds and params:
   - `forecast`: `{ game_id }`
   - `simulate`: `{ sport, home, away, neutral, n_sims, overrides? }`
   - `job`: `{ name, sport }`
2. Call the existing Edge Function: `supabase.functions.invoke('engine-dispatch', { body: { request_id: id } })`. **Do not create or modify this function.**
3. Poll `engine_requests` by id every 5 seconds (stop after 15 minutes) until `status` is `done` (render `result`) or `failed` (show `error`). For `simulate`, if `result.status` is not `"ok"`, show `result.reason`. For `forecast`, refresh the game page when done; the new prediction appears there. Show a friendly toast while queued/running.

## Empty and error states
If a query returns no rows, show a helpful empty state ("No forecasts yet. The engine runs every morning at 11:07 UTC."). Show Supabase errors in a red card. Never fall back to fake data.

=====
