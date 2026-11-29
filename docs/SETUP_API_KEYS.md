# Accounts, API keys and permissions: step by step

You don't need any coding for this. Each section says **what the service is for**, **what it costs**, **how to get the key**, and **where to paste it**. Prices and plan names change. Check each provider's pricing page before you subscribe.

Two files hold all secrets. Neither is ever committed to Git:

| File | Used by | Template |
|---|---|---|
| `engine/.env` | Python engine (data, models, API) | `engine/.env.example` |
| `.env.local` (development) or `.env.web` (Docker) | Web dashboard | `.env.web.example` |

To create one, copy the template, rename it, open it in any text editor, and fill in the values after `=`. Don't add spaces or quotes.

After adding or changing a key, restart the engine. Then open the dashboard **Integrations** page and click **Test all connections**. A provider shows as *operational* only after a real call to it succeeds.

---

## 1. Supabase (the database): required for production

**What for:** permanent storage of games, statistics, injuries, predictions, results, model versions and logs.
**Cost:** the free tier allows a 500 MB database. Full history (all NBA box scores since 2010) needs about 570 MB, so either:
- use the **Pro** plan (8 GB), or
- stay on Free and load NBA box scores from 2016 onward only: `sportsintel ingest nba 2016` (about 330 MB).

Steps:
1. Go to https://supabase.com, click **Start your project**, and sign up (GitHub or email).
2. Click **New project**. Pick an organization, name it `sports-intelligence`, choose a strong **database password** (save it in a password manager), and pick the region closest to where the engine will run. Click **Create new project** and wait about 2 minutes.
3. Create the tables. In the left sidebar open **SQL Editor** → **New query**. Open the file `supabase/migrations/20261129000000_init.sql` from this project, copy all of it, paste it in, and click **Run**. It should say *Success*. This also installs the rules that make stored predictions permanent and turns on Row Level Security, so nobody can read the tables through the public API.
4. Get the connection string. Click **Connect** (top of the project page) → **Session pooler** → copy the URI. It looks like:
   `postgresql://postgres.abcd1234:[YOUR-PASSWORD]@aws-0-us-east-1.pooler.supabase.com:5432/postgres`
5. In `engine/.env`, set:
   `DATABASE_URL=postgresql+psycopg://postgres.abcd1234:YOUR-PASSWORD@aws-0-us-east-1.pooler.supabase.com:5432/postgres`
   (Change the beginning to `postgresql+psycopg://` and put your real password in place of `[YOUR-PASSWORD]`. If the password contains `@`, `:` or `/`, replace those characters with `%40`, `%3A`, `%2F`.)
6. You don't need the Supabase "anon" or "service_role" keys. The dashboard never talks to the database directly, by design.

---

## 2. Engine ↔ dashboard secrets: required

Generate three random secrets. On any computer with Python, run:
```
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Run it three times and use the outputs as follows:
- `ENGINE_API_KEY`: put the **same** value in `engine/.env` and in `.env.local`/`.env.web`.
- `SESSION_SECRET`: only in `.env.local`/`.env.web`.
- `DASHBOARD_PASSWORD`: a password of your choice (12+ characters), only in `.env.local`/`.env.web`. You'll type it to log in.

---

## 3. SportsDataIO: required for NBA live forecasts, recommended for NFL

**What for:** current-season schedules, scores, team and player box scores, injuries, starting lineups, depth charts and news. **Without it, NBA live forecasting is not operational.** The NBA models are validated on 2010–2024 history, but there's no free source of current NBA data.
**Important:** SportsDataIO **free-trial keys return deliberately scrambled numbers**. While you're on a trial, set `SPORTSDATAIO_TRIAL=true`. The engine then refuses to use that data for forecasts.
**Cost:** paid per sport and per use. Request a quote or choose a plan on their site. Personal/non-commercial plans are cheaper than commercial ones.

Steps:
1. Go to https://sportsdata.io and click **Free Trial / Sign Up**. Create an account.
2. In the **Developer Portal** (https://sportsdata.io/developers), open **My Subscriptions** or **API Keys**. Each sport (NFL, NBA) has its **own key**.
3. Subscribe to the paid **NBA** product (and optionally **NFL**). Make sure the subscription includes *Scores*, *Stats*, *Projections (starting lineups, injuries)* and *News*.
4. In `engine/.env`:
   ```
   SPORTSDATAIO_NBA_API_KEY=your-nba-key
   SPORTSDATAIO_NFL_API_KEY=your-nfl-key
   SPORTSDATAIO_TRIAL=false
   ```
5. Restart the engine → Integrations → Test all connections. It should show *operational* with the team counts.
6. NBA has a data gap: our public history ends with the 2023-24 season. Ratings need the 2024-25 and 2025-26 seasons before current NBA forecasts are trustworthy. SportsDataIO's historical endpoints (included in paid plans) fill this gap. The importer for that is `ingest_sportsdataio_nba_day` in `engine/sportsintel/pipeline.py`. See `docs/OPERATIONS.md → Activating NBA live forecasts`.

---

## 4. API-Sports: recommended (independent cross-verification)

**What for:** a second, independent source for fixtures and scores. The verification agent uses it to confirm each event, so the confidence score's *cross-source* component rises from 0.5 to 1.0. Turning on `REQUIRE_CROSS_SOURCE=true` then makes cross-checking mandatory.
**Cost:** a free plan with roughly 100 requests per day per sport API (enough for daily checks). Paid plans raise the limits.

Steps:
1. Go to https://dashboard.api-football.com/register (the same account works for all API-Sports APIs: basketball/NBA, American football, and so on).
2. Confirm your email and log in. Your key is on the dashboard home page (**Account → My Access**).
3. In the dashboard, make sure the **NBA** and **American Football** APIs are enabled for your account.
4. In `engine/.env`: `APISPORTS_API_KEY=your-key`
5. Optional, after it shows operational: `REQUIRE_CROSS_SOURCE=true`.

---

## 5. The Odds API: optional (historical market research only)

**What for:** archived market snapshots, used **only** as a historical benchmark ("was the model more or less accurate than the archived market?") and for calibration research. Nothing here places, recommends or tracks wagers. NFL already has archived closing lines for free through nflverse. The Odds API adds NBA history and timestamped snapshots.
**Cost:** the free plan (500 credits/month) covers only current odds. **Historical odds require a paid plan.** Each historical call costs credits per market and region.

Steps:
1. Go to https://the-odds-api.com, choose a plan that includes **historical odds**, and subscribe. The key is emailed to you and shown in your account.
2. In `engine/.env`: `ODDS_API_KEY=your-key`
3. Test all connections. The *Rate limit left* column shows your remaining credits.

---

## 6. Open-Meteo: no key needed for non-commercial use

**What for:** kickoff-hour weather forecasts for outdoor NFL stadiums. Our research found wind has a statistically significant effect on NFL scoring.
- **Non-commercial use:** free, no signup, nothing to configure.
- **Commercial use:** buy an API subscription at https://open-meteo.com/en/pricing and put the key in `OPENMETEO_API_KEY=`. The engine then uses the commercial `customer-api` host automatically.

---

## 7. Anthropic Claude: optional (plain-language explanations)

**What for:** rewording each computed forecast into a short readable paragraph. The language model never produces numbers. A built-in check rejects any explanation that contains a number not present in the computed results, and falls back to the built-in template text.
**Cost:** pay per use. Expect a fraction of a cent per forecast.

Steps:
1. Go to https://console.anthropic.com, sign up, and add billing under **Plans & Billing**.
2. Open **API Keys** → **Create Key** and copy it.
3. In `engine/.env`: `ANTHROPIC_API_KEY=your-key` (the model defaults to `claude-opus-5-5`).

---

## 8. n8n (automation): recommended

**What for:** runs the research schedule (morning collection, hourly injury refresh, T-3h/T-1h/T-15m revalidation, post-event results, weekly report, monthly retraining check) and emails you when a job or data provider fails.
**Options:** self-host with the included `docker-compose.yml` (free), or n8n Cloud (paid, https://n8n.io). If you'd rather not use n8n, run the built-in scheduler instead: `sportsintel scheduler`. Use one or the other, not both.

Steps (self-hosted):
1. `docker compose up -d n8n`, then open http://localhost:5678 and create the owner account.
2. **Credentials → Add credential → Header Auth**. Name it `Sports Engine API Key`, Header Name `X-API-Key`, Value = your `ENGINE_API_KEY`. Save.
3. **Credentials → Add credential → SMTP** (your email provider's SMTP settings) for alerts.
4. **Workflows → Import from file** → `automation/n8n/failure_alerts.json`. Open the two email nodes, set the From/To addresses, select your SMTP credential, save, and note the workflow ID from the URL.
5. Import `automation/n8n/scheduled_jobs.json`. Open each HTTP node and select the `Sports Engine API Key` credential. In **Workflow settings → Error workflow**, choose *Sports Intelligence — failure alerts*. If the engine isn't at `http://engine:8000`, edit the URLs.
6. Toggle both workflows **Active**.

---

## Summary: what works with which keys

| Configuration | What is operational |
|---|---|
| Supabase only (no other keys) | NFL: data, validated models, live forecasts, simulation, history, performance. NBA: historical backtests, matchup and simulation on 2010–2024 data. |
| + Open-Meteo (no key) | NFL outdoor weather inputs for live forecasts |
| + API-Sports | Independent cross-verification of every event |
| + SportsDataIO (paid NBA) | NBA live forecasts (after back-filling 2024-25/2025-26), NBA injuries/lineups, news feed |
| + The Odds API (paid) | NBA historical market benchmark, timestamped market snapshots |
| + Anthropic | Plain-language narrative on each forecast |
