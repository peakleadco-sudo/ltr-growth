# Free setup: Supabase + GitHub Actions + Lovable ($0)

This runs the whole platform without paying for anything or renting a server:

| Piece | Free service | What it does |
|---|---|---|
| Database + login | **Supabase** (Free plan) | Stores everything; handles your dashboard login |
| Engine (data, models, schedule) | **GitHub Actions** (your existing repository) | Runs the Python engine on a schedule and on demand; no server needed |
| Dashboard | **Lovable** (Free plan) | Builds the website; reads results straight from Supabase |
| Data | nflverse, NBA.com exports, Open-Meteo, API-Sports (free key) | No paid data needed for NFL |

**What you give up by staying free:** NBA *live* forecasts and NFL news/depth charts (need paid SportsDataIO), and the NBA market benchmark (needs paid odds). Everything else works.

Total time: about 45 minutes of clicking, plus about 3 hours of waiting while the first-time setup runs by itself.

---

## Step 1: Supabase (database + login) · 10 min

1. Go to **https://supabase.com** → **Start your project** → sign up (free).
2. **New project**: name `sports-intelligence`, set a strong database password (save it), pick the region nearest you → **Create**. Wait about 2 minutes.
3. Left menu **SQL Editor** → **New query**. From this repository, open `supabase/migrations/20261129000000_init.sql` on GitHub, click **Copy raw file**, paste it, and click **Run**. You should see *Success*.
4. **New query** again → paste `supabase/migrations/20261129120000_dashboard_access.sql` → **Run** → *Success*.
5. Click **Connect** (top of the page) → **Session pooler** → copy the URI. It looks like
   `postgresql://postgres.abcd1234:[YOUR-PASSWORD]@aws-0-eu-west-1.pooler.supabase.com:5432/postgres`
   Write down a version where you
   - change the start to `postgresql+psycopg://`, and
   - replace `[YOUR-PASSWORD]` with your password (if the password has `@ : / ?` in it, change it in Project Settings → Database to one without those).
   This is your **DATABASE_URL**.
6. Create your login: **Authentication → Users → Add user → Create new user**. Enter your email and a password, and tick **Auto Confirm User**.
7. Lock the door: **Authentication → Sign In / Providers** → turn **off** "Allow new users to sign up". Only you can log in.

> The free plan pauses a project after about a week of no dashboard use. If that happens, open Supabase and click **Restore** (free). Your data is kept.

## Step 2: GitHub (the engine) · 10 min

1. Open your repository **peakleadco-sudo/ltr-growth** on GitHub.
2. Put the code on your main branch. You'll see a yellow banner, *"claude/gifted-rubin-7dzgn1 had recent pushes"*. Click **Compare & pull request** → **Create pull request** → **Merge pull request** → **Confirm**. (Scheduled workflows only run from the main branch.)
3. **Settings → Secrets and variables → Actions → New repository secret**:
   - Name `DATABASE_URL`, value: the URI from Step 1.5 → **Add secret**.
   - Optional but recommended, for cross-checking every game: get a free key at https://dashboard.api-football.com/register (it's on the dashboard home page), then add the secret `APISPORTS_API_KEY`.
4. **Actions** tab → if asked, click **I understand my workflows, enable them**.

**GitHub minutes:** private repositories get 2,000 free minutes per month. The schedule uses roughly 1,200–1,600 in NFL season and the first-time setup about 250. Check usage under *Settings → Billing → Plans and usage*. To get unlimited free minutes you can make the repository **public**. Your secrets stay private, but the code becomes visible.

## Step 3: First-time setup (runs by itself) · about 3 hours

1. **Actions → "Engine - first-time setup (bootstrap)" → Run workflow**. Leave the options at their defaults (`full_history` must stay **off** on Supabase Free) → **Run workflow**.
2. It downloads all history, validates it, runs the walk-forward backtests and research studies, trains the champion models, stores everything in Supabase, and makes the first forecasts. A green tick means it worked. If it's red, click it, then the failed step, to read the error. The most common cause is a typo in `DATABASE_URL`.
3. From then on, **"Engine - scheduled research jobs"** runs automatically: every morning, every 6 hours for injury reports, every 30 minutes during game windows (3 h / 1 h / 15 min before kickoff), after games for results, weekly for reports, and monthly for the retraining check.

## Step 4: The button bridge (Supabase Edge Function) · 10 min

This lets the dashboard's **Run simulation** / **Run forecast** buttons start the engine.

1. **Create a GitHub token:** GitHub → your picture → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Name: `engine-dispatch`. Expiration: 1 year.
   - **Repository access:** *Only select repositories* → `ltr-growth`.
   - **Permissions → Repository permissions → Actions: Read and write.**
   - **Generate token** → copy it.
2. Supabase → **Edge Functions → Deploy a new function → Via Editor**. Name it **`engine-dispatch`**. Delete the sample code, paste the entire contents of `supabase/functions/engine-dispatch/index.ts` from this repository, and click **Deploy**. Leave "Verify JWT" **on**.
3. Supabase → **Edge Functions → Secrets → Add new secret**, three times:
   - `GH_DISPATCH_TOKEN` = the token from 1.
   - `GH_REPO` = `peakleadco-sudo/ltr-growth`
   - `GH_REF` = `main`

## Step 5: Lovable (the dashboard) · 15 min plus building

1. Go to **https://lovable.dev** → sign up (free).
2. Create a new project. Then open **Integrations → Supabase → Connect** and choose the `sports-intelligence` project you created in Step 1. (Connect the **existing** project. Don't let Lovable create a new one.)
3. Open `docs/LOVABLE_PROMPT.md`, copy everything between the two `=====` lines, paste it as your first message, and send.
4. Lovable builds the pages. On the free plan you get a limited number of messages per day, so if it stops part-way, continue the next day with "continue building the remaining pages from the original prompt".
5. Open the preview, log in with the user from Step 1.6, and check the **Daily Overview**.
6. When happy: **Publish** (free *.lovable.app address).

## Step 6: Check everything works

- **Integrations** page: `nflverse` and `nba_public` show *operational*. `openmeteo` should also be *operational*, since it's reachable from GitHub. `apisports` is *operational* if you added the key. Paid providers show *not configured*.
- **Daily Overview**: upcoming NFL games with forecasts after the next morning run.
- **Simulation Center**: run one. The result should appear in 2–4 minutes; the engine starts fresh on GitHub each time.

## Troubleshooting

| Problem | Fix |
|---|---|
| Bootstrap fails at "Check database connection" | `DATABASE_URL` is wrong: it must start with `postgresql+psycopg://`, use the **Session pooler** host and port **5432**, and contain the real password |
| "Database full" in Supabase | You ran bootstrap with `full_history` on; re-create the project and run it with the default |
| Simulation stuck on "queued" | Check the Edge Function secrets (Step 4.3) and that the token has *Actions: Read and write* on this repository |
| No new forecasts | Actions tab → see whether "Engine - scheduled research jobs" runs are red; the log says why |
| Lovable shows no data | It must be connected to **your** Supabase project, and you must be logged in (data is only visible to signed-in users) |
