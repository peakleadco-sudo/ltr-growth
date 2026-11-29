# Operating and maintaining the platform

## Daily life (automatic)

Once n8n (or `sportsintel scheduler`) is running, nothing needs to be done by hand. All times are UTC:

| When | Job | What happens |
|---|---|---|
| 11:07 daily | `morning` | Refresh schedules, results, team & player stats, injuries, weather; validate data; forecast every game in the next 7 days |
| :23 every hour | `hourly_news` | Refresh official injury reports and lineup information |
| every 15 min | `stage_check` | Games entering the **3 h**, **1 h** and **15 min** windows are re-validated (injuries refreshed first) and re-forecast. Every version is stored |
| 03:41, 05:41, 07:41, 09:41 | `post_event` | Collect official final scores and score every stored prediction |
| Tue 13:17 | `weekly_report` | Live accuracy, calibration, by-confidence analysis, optimisation proposals |
| 2nd of month 14:11 | `monthly_retrain_check` | Train a *challenger* on the newest data; it runs in shadow mode. It is promoted only after ≥100 unseen games **and** a statistically significant improvement (p < 0.05) |
| every 6 h | `test_integrations` | Re-test each data provider; failures trigger an email (n8n) |

Each run is listed on **Integrations → Automation** with status and error text.

## Reading a forecast

- **Projected winner / probabilities**: the *calibrated* champion model. "70%" means that, historically, about 70% of games given this number were won.
- **Research confidence (0–100)**: describes the **quality of the evidence** (data completeness, freshness, sample size, lineup certainty, model agreement, calibration history, sensitivity). It is *not* the chance of being right. Withheld if fewer than 5 components can be measured.
- **INSUFFICIENT VERIFIED DATA**: the verification agent found a critical problem (event already started, injury report missing within 48 h of kickoff, projected QB listed Out, models failed, …). No forecast is published. The reasons are listed.
- **Live vs Backtest**: *Live* forecasts were stored before the event and can never be edited or deleted. *Backtest* rows are retrospective, point-in-time predictions used for validation. The two are always kept and reported separately.

## Common tasks

| Task | How |
|---|---|
| Forecast one game now | Dashboard → game row → **Run forecast**, or `sportsintel forecast NFL-2026_13_KC_LV` |
| Refresh data now | Integrations → **Refresh NFL data** |
| Check providers | Integrations → **Test all connections** |
| See why a forecast was withheld | Open the game → reasons are listed; expand *Underlying data & methodology* for each agent's findings |
| Roll back a model | Models → **Activate** next to an earlier version (the current champion is retired, never deleted) |
| Retrain after a season ends | `sportsintel backtest NFL` → `sportsintel research NFL` → `sportsintel deploy NFL` |
| Run tests | `cd engine && pytest` (unit) and `SI_TEST_MODE=integration pytest` (on the real database) |

## Activating NBA live forecasts

The NBA models are trained and backtested on 2010-11 → 2023-24 data (public NBA.com exports). Live NBA forecasting needs current data and is **not operational** until:
1. A paid SportsDataIO NBA key is configured (`SPORTSDATAIO_NBA_API_KEY`, `SPORTSDATAIO_TRIAL=false`).
2. Seasons 2024-25 and 2025-26 (and the current season to date) are loaded, so the ratings are current. Loop `ingest_sportsdataio_nba_day()` over each date (see `engine/sportsintel/pipeline.py`). Player box scores for availability features need the matching `PlayerGameStatsByDate` endpoint (adapter method already present). Verify with `sportsintel validate NBA`.
3. `sportsintel backtest NBA` → `sportsintel deploy NBA`, then add `NBA` to the sports loop in `jobs.start_scheduler` / duplicate the n8n nodes with `sport=NBA`.

Until then, the verification agent returns INSUFFICIENT VERIFIED DATA for NBA events. That's deliberate.

## Expanding to other sports

The specification lists WNBA, MLB, NHL, NCAA, UFC/MMA, soccer and tennis. They are deliberately **inactive**: each needs (1) a verified data integration, (2) its own feature pipeline (sport-specific metrics such as xG, FIP or surface Elo), (3) a passing walk-forward backtest. To add one, copy `features/nfl.py` as a template, add a `PROTOCOL` entry in `research.py`, ingest data, and run `backtest`. The activation rule (champion must beat the baseline on held-out seasons) is applied automatically.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Dashboard says "Engine unreachable" | Engine container stopped: `docker compose ps`, `docker compose logs engine` |
| Provider "failing" | Key expired, plan limit reached, or the service is down. The error text is on the Integrations page. Stale data is **never** silently used; forecasts are withheld instead |
| All forecasts withheld with "injury report missing" | The official report for that week isn't published yet (NFL: Wednesday–Friday). Normal early in the week |
| "No deployed champion models" | Run `sportsintel deploy NFL` |
| Database full (Supabase Free) | Upgrade, or re-ingest NBA with fewer box-score seasons (`ingest nba 2016`) |
| Slow simulations | Lower `MONTE_CARLO_MAX_SIMS` (default 200,000; minimum 10,000 is always run) |

## Maintenance calendar

- **Weekly:** read the weekly report (Performance page). Look at live calibration and whether live log loss is in line with the backtest.
- **Monthly:** the retraining check runs automatically. Review its proposal before acting on anything it suggests.
- **Each off-season:** run the full backtest → research → deploy cycle, so the protocol includes the season just finished.
- **Dependencies:** `engine/requirements.lock.txt` pins exact Python versions. Upgrade deliberately, then run all tests and the backtest before redeploying.
