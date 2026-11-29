# Deployment guide

The platform has four parts:

| Part | Technology | Where it runs |
|---|---|---|
| Database | PostgreSQL | **Supabase** (managed) |
| Engine (data, models, API) | Python 3.13 + FastAPI | Any Docker host (VPS, Render, Railway, Fly.io) |
| Dashboard | Next.js 16 | Same Docker host, or Vercel |
| Automation | n8n (or the built-in scheduler) | Same Docker host, or n8n Cloud |
| Cache / job locks | Redis | Same Docker host (optional; falls back to disk/in-process) |

The engine needs about **4 GB RAM and 2+ CPU cores**. Training the models takes 5–40 minutes per sport. Serving forecasts is light.

---

## Option A (simplest): one small server with Docker Compose

Works on any Ubuntu VPS (Hetzner, DigitalOcean, Linode, AWS Lightsail…) with at least 4 GB RAM.

1. **Create the server** and log in with SSH (the provider's web console also works).
2. **Install Docker:** `curl -fsSL https://get.docker.com | sh`
3. **Get the code:** `git clone <your repository URL> sports && cd sports`
4. **Create the secrets files.** Follow `docs/SETUP_API_KEYS.md`:
   - `cp engine/.env.example engine/.env` and fill it in (Supabase `DATABASE_URL`, `ENGINE_API_KEY`, any provider keys).
   - `cp .env.web.example .env.web` and fill it in (same `ENGINE_API_KEY`, `DASHBOARD_PASSWORD`, `SESSION_SECRET`).
5. **Create the database tables** (once). Run the Supabase SQL migration as described in SETUP_API_KEYS §1.
6. **Start everything:** `docker compose up -d --build`
7. **Load the history and train the models** (one time, about 1–2 hours in total):
   ```
   docker compose exec engine sportsintel init-db
   docker compose exec engine sportsintel ingest nfl
   docker compose exec engine sportsintel ingest nba          # or: ingest nba 2016 on Supabase Free
   docker compose exec engine sportsintel validate NFL
   docker compose exec engine sportsintel validate NBA
   docker compose exec engine sportsintel backtest NFL        # walk-forward validation + champion selection
   docker compose exec engine sportsintel backtest NBA
   docker compose exec engine sportsintel research NFL        # factor/weather/player validation studies
   docker compose exec engine sportsintel research NBA
   docker compose exec engine sportsintel deploy NFL          # trains & registers the champion bundle
   docker compose exec engine sportsintel publish-backtests NFL
   docker compose exec engine sportsintel publish-backtests NBA
   docker compose exec engine sportsintel test-integrations
   ```
   NBA live models are deployed later (`deploy NBA`), once SportsDataIO current-season data has been loaded. See OPERATIONS.md.
8. **Set up automation:** follow SETUP_API_KEYS §8 (n8n at `http://<server>:5678`).
9. **Put HTTPS in front.** Point a domain at the server and use Caddy:
   ```
   sudo apt install -y caddy
   echo 'yourdomain.com { reverse_proxy localhost:3000 }' | sudo tee /etc/caddy/Caddyfile
   sudo systemctl reload caddy
   ```
   Keep ports 8000 (engine) and 5678 (n8n) closed to the internet. In the server firewall, allow only 22, 80 and 443. If you must reach n8n remotely, add `n8n.yourdomain.com { reverse_proxy localhost:5678 }` and set `N8N_SECURE_COOKIE: "true"`.
10. Open `https://yourdomain.com`, log in with `DASHBOARD_PASSWORD`, then go to **Integrations → Test all connections**.

**Backups:** Supabase backs up the database daily (Pro plan: point-in-time recovery). Model artifacts live in the `engine-data` Docker volume. They can always be rebuilt with `sportsintel deploy`, but to keep exact versions for rollback, back up the volume:
`docker run --rm -v sports_engine-data:/d -v $PWD:/b alpine tar czf /b/engine-data.tgz /d`

**Updates:** `git pull && docker compose up -d --build`

---

## Option B: managed services

1. **Database:** Supabase (as above).
2. **Engine on Render:** New → Web Service → connect the repository, Root Directory `engine`, Runtime **Docker**. Instance type with ≥4 GB RAM. Add every variable from `engine/.env` under **Environment**. Add a **Persistent Disk** mounted at `/app/data` (model artifacts). After the first deploy, open the **Shell** tab and run the one-time commands from step 7 (without `docker compose exec engine`).
3. **Dashboard on Vercel:** Import the repository (root directory = repository root). Add the environment variables `ENGINE_URL` (your Render URL), `ENGINE_API_KEY`, `DASHBOARD_PASSWORD` and `SESSION_SECRET`. Deploy.
4. **Automation on n8n Cloud:** import the workflows and replace `http://engine:8000` with your Render URL in each HTTP node.
5. Set `ALLOWED_ORIGINS` on the engine to your Vercel URL. This isn't strictly needed, because the dashboard calls the engine server-to-server, but it's a sensible restriction.

---

## Security checklist

- [x] API keys only in `engine/.env` / host environment variables. Never in frontend code (there are no `NEXT_PUBLIC_` variables).
- [x] Every engine endpoint except `/health` requires `X-API-Key` (constant-time comparison).
- [x] Dashboard protected by password login. The session is an HMAC-signed, `httpOnly`, `SameSite=Strict` cookie. Every Server Function re-checks the session.
- [x] Database: Row Level Security on every table with no public policies; only the engine's direct connection can read or write.
- [x] Predictions and results are append-only (database triggers block deletes and edits).
- [x] API keys are masked in stored API logs.
- [ ] You: use HTTPS (Caddy/Vercel), keep ports 8000/5678 private, and use strong unique secrets.
