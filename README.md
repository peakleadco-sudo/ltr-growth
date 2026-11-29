# Sports Intelligence: quantitative sports research platform

A research platform for **sports analytics, probability forecasting and virtual simulation**. It collects and verifies sports data, builds point-in-time features, trains and walk-forward-backtests several statistical and machine-learning models per sport, calibrates their probabilities, runs Monte Carlo simulations, passes every forecast through an independent verification step, and stores every published prediction permanently, so performance can be measured honestly.

> **No wagering.** The platform never places, recommends or tracks bets. Historical market data is used only as a research benchmark. Probabilities are estimates, never guarantees.

**Current status:** see [`docs/CHECKLIST.md`](docs/CHECKLIST.md). In short: **NFL is fully operational** (live forecasts on real current-season data). **NBA models are validated on 2010–2024 history**, but NBA live forecasting needs a paid SportsDataIO key. Other sports are not built yet and are clearly marked inactive.

## Architecture

```
                         ┌──────────────────────── n8n (or built-in scheduler) ──────────────┐
                         │ morning · hourly · T-3h/T-1h/T-15m · post-event · weekly · monthly │
                         └───────────────┬───────────────────────────────────────────────────┘
                                         │ X-API-Key
 Providers                               ▼
 nflverse (NFL) ─┐            ┌──────────────────────────────┐        ┌──────────────────────┐
 NBA.com exports ┤  resilient │  Python engine (FastAPI)     │  SQL   │ Supabase / Postgres   │
 SportsDataIO   ─┤──HTTP──────│  ingest → validate → features│◀──────▶│ 21 tables, RLS,       │
 API-Sports     ─┤  retries,  │  → models → calibration →    │        │ append-only predictions│
 The Odds API   ─┤  cache,    │  10 agents → decision engine │        └──────────────────────┘
 Open-Meteo     ─┤  api_logs  │  → Monte Carlo → verification│  Redis (cache, job locks)
 Anthropic (opt)─┘            └──────────────┬───────────────┘
                                             │ server-to-server, X-API-Key
                              ┌──────────────▼───────────────┐
                              │ Next.js 16 dashboard (login) │  ← browser never sees keys
                              └──────────────────────────────┘
```

| Folder | Contents |
|---|---|
| `engine/sportsintel/` | Python engine: `providers/` (API integrations), `ingest/`, `validation.py`, `features/` (NFL, NBA), `models/` (model zoo, ensembles), `backtest.py`, `calibration.py`, `simulation.py`, `agents/` (10 agents), `pipeline.py` (decision engine + all named backend functions), `api/` (FastAPI), `jobs.py` (automation), `cli.py` |
| `engine/tests/` | Unit, infrastructure, PostgreSQL-integrity and full-data integration tests |
| `supabase/migrations/` | Generated SQL schema (tables, indexes, append-only triggers, RLS) |
| `src/` | Dashboard: Daily Overview, Matchup Analyzer, Player Analytics, Prediction History, Performance, Simulation Center, Models, Integrations |
| `automation/n8n/` | Importable n8n workflows (scheduled jobs + failure alerts) |
| `docs/` | Setup, deployment, operations, methodology, checklist |

## Getting started

**Free route ($0):** Supabase + GitHub Actions + a Lovable dashboard → follow [`docs/FREE_SETUP.md`](docs/FREE_SETUP.md), then paste [`docs/LOVABLE_PROMPT.md`](docs/LOVABLE_PROMPT.md) into Lovable.

**Self-hosted route** (your own server, includes the built-in Next.js dashboard):

1. **Accounts and keys:** [`docs/SETUP_API_KEYS.md`](docs/SETUP_API_KEYS.md). Only Supabase is required. Everything else is optional and shows "not configured" until added.
2. **Deploy:** [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). One server with `docker compose up -d`, or managed services.
3. **Run it day to day:** [`docs/OPERATIONS.md`](docs/OPERATIONS.md).
4. **How the numbers are produced:** [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md), including the actual backtest results.

### Local development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r engine/requirements.lock.txt && pip install -e "engine[dev]"
cp engine/.env.example engine/.env          # set DATABASE_URL (local Postgres or Supabase) and ENGINE_API_KEY
cd engine && sportsintel init-db && sportsintel ingest nfl && sportsintel backtest NFL && sportsintel deploy NFL
sportsintel serve                           # API on :8000  (docs at http://localhost:8000/docs)

cd .. && npm ci && cp .env.web.example .env.local   # fill in the same ENGINE_API_KEY + password + secret
npm run dev                                 # dashboard on :3000
```

Tests: `cd engine && pytest` (fast unit and infrastructure tests). `SI_TEST_MODE=integration pytest` runs the full-data tests (look-ahead checks, cross-source box-score checks, live provider connection) against the populated database.
