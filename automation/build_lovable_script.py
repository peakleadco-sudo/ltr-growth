"""Build docs/LOVABLE_SCRIPT.md from the tested source files (keeps the pasted code in sync).

    python automation/build_lovable_script.py
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
init_sql = (ROOT / "supabase/migrations/20261129000000_init.sql").read_text().strip()
access_sql = (ROOT / "supabase/migrations/20261129120000_dashboard_access.sql").read_text().strip()
fn = (ROOT / "supabase/functions/engine-dispatch/index.ts").read_text().strip()
prompt_doc = (ROOT / "docs/LOVABLE_PROMPT.md").read_text()
dash = prompt_doc.split("=====", 2)[1].strip()
dash = dash.replace(
    "4. Every page requires login. Use Supabase Auth with email + password. Build a login page only (no sign-up page; accounts are created by the owner). Redirect signed-out users to /login. Add a logout button.",
    "4. Every page requires login. Use Supabase Auth with email + password. Build a /login page with a small \"Create account\" link (/signup) — the owner uses it once, then disables sign-ups in Supabase. Redirect signed-out users to /login. Add a logout button.",
)

FENCE = "````"

doc = f"""# The Lovable script: copy, paste, done

Follow from top to bottom. There are **3 pastes into Lovable** (green boxes) and **4 short steps outside Lovable**: Supabase sign-up, then three on GitHub. GitHub is where the Python statistics engine runs for free; Lovable can't run it, but it's already in your repository. Total: about 30 minutes, plus a 3-hour automatic first run.

Each paste is one message. Wait for Lovable to finish (and approve anything it asks) before sending the next.

---

## Step 1: Create your free Supabase database (outside Lovable, 3 min)

1. Go to **https://supabase.com** → **Start your project** → sign up.
2. **New project** → name `sports-intelligence` → choose a **database password with only letters and numbers** (write it down) → **Create new project**. Wait about 2 minutes.

## Step 2: Connect it to Lovable (1 min)

1. Go to **https://lovable.dev** → sign up → **create a new project** (type anything, e.g. "Sports Intelligence dashboard").
2. In the project: **Integrations (or the Supabase button) → Connect Supabase** → pick **`sports-intelligence`**.
   Choose your **own** Supabase project, not "Lovable Cloud": the engine needs your database's connection string.

---

## 📋 PASTE 1 of 3: database (tables, security rules)

Copy everything inside the box (start at "Run the following SQL").

{FENCE}text
Run the following SQL on my connected Supabase project EXACTLY as written, as one migration, in this order (part A then part B). Do not modify, shorten, split into different tables or "improve" it, and do not create any other tables. It creates the schema used by an external Python engine. When finished, just confirm it ran successfully.

-- ===================== PART A: schema =====================
{init_sql}

-- ===================== PART B: dashboard access =====================
{access_sql}
{FENCE}

✅ Approve the migration when Lovable asks.
*If Lovable says the message is too long or the SQL fails:* open Supabase → **SQL Editor** → **New query**, paste Part A, click **Run**, then do the same with Part B. That does exactly the same thing.

---

## Step 3: GitHub, part 1 (outside Lovable, 5 min)

1. **Get your database address.** Supabase → your project → **Connect** (top) → **Session pooler** → copy the URI. Change the start from `postgresql://` to **`postgresql+psycopg://`** and replace `[YOUR-PASSWORD]` with your password. Example:
   `postgresql+psycopg://postgres.abcd1234:MyPassw0rd@aws-0-us-east-1.pooler.supabase.com:5432/postgres`
2. **Put the engine code on your main branch.** Open **github.com/peakleadco-sudo/ltr-growth** → click **Compare & pull request** on the yellow banner for `claude/gifted-rubin-7dzgn1` (or **Pull requests → New → compare: claude/gifted-rubin-7dzgn1**) → **Create pull request** → **Merge pull request** → **Confirm merge**.
3. **Add the secret.** In the repository: **Settings → Secrets and variables → Actions → New repository secret** → Name **`DATABASE_URL`** → Value: the address from 1 → **Add secret**.
   *Optional (free, recommended):* sign up at https://dashboard.api-football.com/register, copy the key, and add secret **`APISPORTS_API_KEY`**.
4. **Create a token for the dashboard buttons.** GitHub → your profile picture → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**. Name `engine-dispatch`, expiration 1 year, **Only select repositories → ltr-growth**, **Repository permissions → Actions → Read and write** → **Generate token** → **copy it** (you need it in Paste 2).

---

## 📋 PASTE 2 of 3: the button bridge (Edge Function)

{FENCE}text
Create a Supabase Edge Function named exactly "engine-dispatch" with EXACTLY the code below (do not modify it, keep JWT verification ON), deploy it, and then ask me to add these three secrets for it:
- GH_DISPATCH_TOKEN  (my GitHub fine-grained token)
- GH_REPO            (value: peakleadco-sudo/ltr-growth)
- GH_REF             (value: main)
Do not create any database tables or other functions.

{fn}
{FENCE}

✅ When Lovable asks for the secrets, paste the token from Step 3.4, then `peakleadco-sudo/ltr-growth`, then `main`.
*If Lovable can't create functions:* Supabase → **Edge Functions → Deploy a new function → Via Editor** → name `engine-dispatch` → paste only the code (from `import` to the end) → **Deploy**. Then add the three secrets under **Edge Functions → Secrets**.

---

## Step 4: GitHub, part 2: start the engine (2 clicks, then about 3 hours of waiting)

Repository → **Actions** tab (click **"I understand my workflows, enable them"** if shown) → **"Engine - first-time setup (bootstrap)"** → **Run workflow** → leave the defaults → **Run workflow**.
This downloads all the history, validates it, runs the backtests, trains the models and makes the first forecasts. You can do Paste 3 while it runs. A green ✓ means it's done; if it's red, open it to read the error (usually a typo in `DATABASE_URL`).

After that, **"Engine - scheduled research jobs"** runs by itself: every morning, around game times, after games, weekly and monthly.

---

## 📋 PASTE 3 of 3: the dashboard

{FENCE}text
{dash}
{FENCE}

If Lovable stops part-way (free plans have daily message limits), send later:
> Continue building the remaining pages exactly as specified in my earlier dashboard prompt. Do not change the database or the engine-dispatch function.

---

## Step 5: Finish (2 min)

1. Open the Lovable preview → **Create account** with your email and a password → log in. (If it asks you to confirm your email, click the link in the email.)
2. Lock it down: Supabase → **Authentication → Sign In / Providers** → turn **off** "Allow new users to sign up". Now only you can log in.
3. Check: the **Integrations** page shows `nflverse` and `nba_public` as operational. After the bootstrap run finishes, the **Daily Overview** shows forecasts and **Performance** shows the backtest results.
4. Lovable → **Publish** to get your free web address.

## What costs nothing and what doesn't

- Supabase Free, GitHub Actions (2,000 min/month on private repositories, unlimited if public), Lovable Free, nflverse, Open-Meteo and API-Sports' free tier are all **$0**.
- Not included without paying: live NBA forecasts, NFL news and depth charts (SportsDataIO), and the NBA market benchmark. Those pages show "not configured".
"""

out = ROOT / "docs/LOVABLE_SCRIPT.md"
out.write_text(doc)
print(f"wrote {out} ({len(doc):,} characters)")
