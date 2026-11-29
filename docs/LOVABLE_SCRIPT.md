# The Lovable script: copy, paste, done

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

````text
Run the following SQL on my connected Supabase project EXACTLY as written, as one migration, in this order (part A then part B). Do not modify, shorten, split into different tables or "improve" it, and do not create any other tables. It creates the schema used by an external Python engine. When finished, just confirm it ran successfully.

-- ===================== PART A: schema =====================
-- Sports Intelligence Engine — initial schema (generated; do not edit by hand).
-- Source of truth: engine/sportsintel/db/schema.py  |  regenerate: python engine/scripts/generate_supabase_sql.py
-- Apply in Supabase: Dashboard -> SQL Editor -> paste & run, or `supabase db push`.


CREATE TABLE IF NOT EXISTS api_logs (
	id SERIAL NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	endpoint VARCHAR(512) NOT NULL, 
	method VARCHAR(8) NOT NULL, 
	status_code INTEGER, 
	ok BOOLEAN NOT NULL, 
	latency_ms FLOAT, 
	attempt INTEGER NOT NULL, 
	from_cache BOOLEAN NOT NULL, 
	rate_limit_remaining INTEGER, 
	error TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_api_logs_created_at ON api_logs (created_at);

CREATE INDEX IF NOT EXISTS ix_api_logs_source ON api_logs (source);

CREATE TABLE IF NOT EXISTS backtesting_results (
	id SERIAL NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	target VARCHAR(32) NOT NULL, 
	model_type VARCHAR(64) NOT NULL, 
	test_season INTEGER NOT NULL, 
	n_games INTEGER NOT NULL, 
	metrics JSONB NOT NULL, 
	calibration JSONB, 
	config JSONB, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_backtesting_results_sport_id ON backtesting_results (sport_id);

CREATE INDEX IF NOT EXISTS ix_backtesting_results_run_id ON backtesting_results (run_id);

CREATE TABLE IF NOT EXISTS data_sources (
	id VARCHAR(32) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	purpose TEXT NOT NULL, 
	base_url VARCHAR(256) NOT NULL, 
	requires_key BOOLEAN NOT NULL, 
	configured BOOLEAN NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	last_test_at TIMESTAMP WITH TIME ZONE, 
	last_success_at TIMESTAMP WITH TIME ZONE, 
	last_error_at TIMESTAMP WITH TIME ZONE, 
	last_error TEXT, 
	rate_limit_remaining INTEGER, 
	coverage JSONB, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS engine_requests (
	id VARCHAR(36) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	params JSONB NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	result JSONB, 
	error TEXT, 
	requested_by VARCHAR(64), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_engine_requests_status ON engine_requests (status);

CREATE TABLE IF NOT EXISTS entity_xref (
	id SERIAL NOT NULL, 
	entity_type VARCHAR(16) NOT NULL, 
	provider VARCHAR(32) NOT NULL, 
	provider_id VARCHAR(64) NOT NULL, 
	canonical_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (entity_type, provider, provider_id)
);

CREATE INDEX IF NOT EXISTS ix_entity_xref_canonical_id ON entity_xref (canonical_id);

CREATE TABLE IF NOT EXISTS injuries (
	id SERIAL NOT NULL, 
	league_id VARCHAR(16) NOT NULL, 
	player_id VARCHAR(64) NOT NULL, 
	player_name VARCHAR(128) NOT NULL, 
	position VARCHAR(16), 
	team_id VARCHAR(32) NOT NULL, 
	season INTEGER NOT NULL, 
	week INTEGER, 
	report_status VARCHAR(32), 
	practice_status TEXT, 
	injury TEXT, 
	is_confirmed BOOLEAN NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (league_id, season, week, player_id, source)
);

CREATE INDEX IF NOT EXISTS ix_injuries_league_id ON injuries (league_id);

CREATE INDEX IF NOT EXISTS ix_injuries_player_id ON injuries (player_id);

CREATE INDEX IF NOT EXISTS ix_injuries_team_id ON injuries (team_id);

CREATE TABLE IF NOT EXISTS job_runs (
	id VARCHAR(36) NOT NULL, 
	job VARCHAR(64) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	detail JSONB, 
	error TEXT, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_job_runs_job ON job_runs (job);

CREATE TABLE IF NOT EXISTS model_artifacts (
	artifact_path VARCHAR(512) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	content BYTEA NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (artifact_path)
);

CREATE TABLE IF NOT EXISTS model_performance (
	id SERIAL NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	model_version_id VARCHAR(64), 
	"window" VARCHAR(32) NOT NULL, 
	n INTEGER NOT NULL, 
	metrics JSONB NOT NULL, 
	computed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_model_performance_sport_id ON model_performance (sport_id);

CREATE TABLE IF NOT EXISTS model_versions (
	id VARCHAR(64) NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	target VARCHAR(32) NOT NULL, 
	model_type VARCHAR(64) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	feature_set JSONB, 
	params JSONB, 
	train_seasons JSONB, 
	validation_metrics JSONB, 
	artifact_path VARCHAR(512), 
	artifact_sha256 VARCHAR(64), 
	parent_version_id VARCHAR(64), 
	promotion_evidence JSONB, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	promoted_at TIMESTAMP WITH TIME ZONE, 
	retired_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_model_versions_sport_id ON model_versions (sport_id);

CREATE TABLE IF NOT EXISTS player_statistics (
	id SERIAL NOT NULL, 
	game_id VARCHAR(64), 
	player_id VARCHAR(64) NOT NULL, 
	team_id VARCHAR(32), 
	season INTEGER NOT NULL, 
	week INTEGER, 
	game_date DATE, 
	minutes FLOAT, 
	stats JSONB NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (game_id, player_id, source)
);

CREATE INDEX IF NOT EXISTS ix_player_statistics_game_id ON player_statistics (game_id);

CREATE INDEX IF NOT EXISTS ix_player_statistics_player_id ON player_statistics (player_id);

CREATE INDEX IF NOT EXISTS ix_player_statistics_team_id ON player_statistics (team_id);

CREATE TABLE IF NOT EXISTS research_reports (
	id SERIAL NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	payload JSONB NOT NULL, 
	generated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (sport_id, kind)
);

CREATE TABLE IF NOT EXISTS simulation_results (
	id VARCHAR(36) NOT NULL, 
	prediction_id VARCHAR(36), 
	game_id VARCHAR(64), 
	sport_id VARCHAR(16) NOT NULL, 
	is_hypothetical BOOLEAN NOT NULL, 
	n_simulations INTEGER NOT NULL, 
	seed INTEGER NOT NULL, 
	inputs JSONB NOT NULL, 
	summary JSONB NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_simulation_results_game_id ON simulation_results (game_id);

CREATE INDEX IF NOT EXISTS ix_simulation_results_prediction_id ON simulation_results (prediction_id);

CREATE TABLE IF NOT EXISTS sports (
	id VARCHAR(16) NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	active BOOLEAN NOT NULL, 
	activation_reason TEXT, 
	activated_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS leagues (
	id VARCHAR(16) NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	level VARCHAR(32) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sport_id) REFERENCES sports (id)
);

CREATE TABLE IF NOT EXISTS players (
	id VARCHAR(64) NOT NULL, 
	league_id VARCHAR(16) NOT NULL, 
	full_name VARCHAR(128) NOT NULL, 
	position VARCHAR(16), 
	team_id VARCHAR(32), 
	source VARCHAR(32) NOT NULL, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(league_id) REFERENCES leagues (id)
);

CREATE INDEX IF NOT EXISTS ix_players_league_id ON players (league_id);

CREATE INDEX IF NOT EXISTS ix_players_team_id ON players (team_id);

CREATE TABLE IF NOT EXISTS teams (
	id VARCHAR(32) NOT NULL, 
	league_id VARCHAR(16) NOT NULL, 
	abbreviation VARCHAR(8) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	venue_name VARCHAR(128), 
	latitude FLOAT, 
	longitude FLOAT, 
	timezone VARCHAR(64), 
	altitude_m FLOAT, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(league_id) REFERENCES leagues (id)
);

CREATE INDEX IF NOT EXISTS ix_teams_league_id ON teams (league_id);

CREATE TABLE IF NOT EXISTS games (
	id VARCHAR(64) NOT NULL, 
	league_id VARCHAR(16) NOT NULL, 
	season INTEGER NOT NULL, 
	season_type VARCHAR(8) NOT NULL, 
	week INTEGER, 
	start_time_utc TIMESTAMP WITH TIME ZONE, 
	game_date DATE, 
	home_team_id VARCHAR(32) NOT NULL, 
	away_team_id VARCHAR(32) NOT NULL, 
	neutral_site BOOLEAN NOT NULL, 
	venue_name VARCHAR(128), 
	venue_latitude FLOAT, 
	venue_longitude FLOAT, 
	roof VARCHAR(16), 
	surface VARCHAR(32), 
	status VARCHAR(16) NOT NULL, 
	home_score INTEGER, 
	away_score INTEGER, 
	overtime BOOLEAN, 
	extra JSONB, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(league_id) REFERENCES leagues (id), 
	FOREIGN KEY(home_team_id) REFERENCES teams (id), 
	FOREIGN KEY(away_team_id) REFERENCES teams (id)
);

CREATE INDEX IF NOT EXISTS ix_games_league_season ON games (league_id, season);

CREATE INDEX IF NOT EXISTS ix_games_away_team_id ON games (away_team_id);

CREATE INDEX IF NOT EXISTS ix_games_start_time_utc ON games (start_time_utc);

CREATE INDEX IF NOT EXISTS ix_games_game_date ON games (game_date);

CREATE INDEX IF NOT EXISTS ix_games_season ON games (season);

CREATE INDEX IF NOT EXISTS ix_games_home_team_id ON games (home_team_id);

CREATE INDEX IF NOT EXISTS ix_games_league_id ON games (league_id);

CREATE TABLE IF NOT EXISTS historical_market_data (
	id SERIAL NOT NULL, 
	game_id VARCHAR(64) NOT NULL, 
	snapshot VARCHAR(16) NOT NULL, 
	bookmaker VARCHAR(64) NOT NULL, 
	home_spread FLOAT, 
	total FLOAT, 
	home_moneyline FLOAT, 
	away_moneyline FLOAT, 
	home_implied_prob_novig FLOAT, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (game_id, snapshot, bookmaker, source), 
	FOREIGN KEY(game_id) REFERENCES games (id)
);

CREATE INDEX IF NOT EXISTS ix_historical_market_data_game_id ON historical_market_data (game_id);

CREATE TABLE IF NOT EXISTS lineups (
	id SERIAL NOT NULL, 
	game_id VARCHAR(64) NOT NULL, 
	team_id VARCHAR(32) NOT NULL, 
	player_id VARCHAR(64) NOT NULL, 
	player_name VARCHAR(128), 
	position VARCHAR(16), 
	is_starter BOOLEAN NOT NULL, 
	is_confirmed BOOLEAN NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (game_id, team_id, player_id, source), 
	FOREIGN KEY(game_id) REFERENCES games (id)
);

CREATE INDEX IF NOT EXISTS ix_lineups_game_id ON lineups (game_id);

CREATE TABLE IF NOT EXISTS predictions (
	id VARCHAR(36) NOT NULL, 
	game_id VARCHAR(64) NOT NULL, 
	sport_id VARCHAR(16) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	stage VARCHAR(16) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	model_version_id VARCHAR(64), 
	input_data_version VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	event_start_utc TIMESTAMP WITH TIME ZONE, 
	projected_winner_team_id VARCHAR(32), 
	prob_home_win FLOAT, 
	prob_away_win FLOAT, 
	prob_tie FLOAT, 
	proj_home_score FLOAT, 
	proj_away_score FLOAT, 
	proj_margin FLOAT, 
	proj_total FLOAT, 
	research_confidence FLOAT, 
	confidence_label VARCHAR(48), 
	payload JSONB NOT NULL, 
	verification JSONB, 
	PRIMARY KEY (id), 
	FOREIGN KEY(game_id) REFERENCES games (id)
);

CREATE INDEX IF NOT EXISTS ix_predictions_created_at ON predictions (created_at);

CREATE INDEX IF NOT EXISTS ix_predictions_sport_id ON predictions (sport_id);

CREATE INDEX IF NOT EXISTS ix_predictions_game_id ON predictions (game_id);

CREATE INDEX IF NOT EXISTS ix_predictions_kind_sport ON predictions (kind, sport_id);

CREATE TABLE IF NOT EXISTS team_statistics (
	id SERIAL NOT NULL, 
	game_id VARCHAR(64) NOT NULL, 
	team_id VARCHAR(32) NOT NULL, 
	stats JSONB NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (game_id, team_id, source), 
	FOREIGN KEY(game_id) REFERENCES games (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id)
);

CREATE INDEX IF NOT EXISTS ix_team_statistics_team_id ON team_statistics (team_id);

CREATE INDEX IF NOT EXISTS ix_team_statistics_game_id ON team_statistics (game_id);

CREATE TABLE IF NOT EXISTS weather_data (
	id SERIAL NOT NULL, 
	game_id VARCHAR(64) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	valid_time_utc TIMESTAMP WITH TIME ZONE, 
	temperature_c FLOAT, 
	wind_speed_kph FLOAT, 
	wind_direction_deg FLOAT, 
	precipitation_mm FLOAT, 
	humidity_pct FLOAT, 
	source VARCHAR(32) NOT NULL, 
	source_updated_at TIMESTAMP WITH TIME ZONE, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (game_id, kind, source, valid_time_utc), 
	FOREIGN KEY(game_id) REFERENCES games (id)
);

CREATE INDEX IF NOT EXISTS ix_weather_data_game_id ON weather_data (game_id);

CREATE TABLE IF NOT EXISTS prediction_results (
	id SERIAL NOT NULL, 
	prediction_id VARCHAR(36) NOT NULL, 
	home_score INTEGER NOT NULL, 
	away_score INTEGER NOT NULL, 
	home_won FLOAT NOT NULL, 
	correct_winner BOOLEAN, 
	brier FLOAT, 
	log_loss FLOAT, 
	margin_error FLOAT, 
	total_error FLOAT, 
	evaluated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	result_source VARCHAR(32) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (prediction_id), 
	FOREIGN KEY(prediction_id) REFERENCES predictions (id)
);


-- ---------------------------------------------------------------------------
-- Integrity: published predictions are permanent. They cannot be deleted, and
-- the forecast itself cannot be altered after it is stored.
-- ---------------------------------------------------------------------------
create or replace function forbid_prediction_delete() returns trigger language plpgsql as $$
begin
  raise exception 'predictions are append-only: deleting % is not allowed', old.id;
end $$;

create or replace function forbid_prediction_edit() returns trigger language plpgsql as $$
begin
  if (new.prob_home_win is distinct from old.prob_home_win or new.payload is distinct from old.payload
      or new.created_at is distinct from old.created_at or new.game_id is distinct from old.game_id
      or new.kind is distinct from old.kind or new.status is distinct from old.status
      or new.proj_margin is distinct from old.proj_margin or new.proj_total is distinct from old.proj_total
      or new.model_version_id is distinct from old.model_version_id) then
    raise exception 'predictions are immutable: % cannot be modified', old.id;
  end if;
  return new;
end $$;

drop trigger if exists predictions_no_delete on predictions;
create trigger predictions_no_delete before delete on predictions for each row execute function forbid_prediction_delete();
drop trigger if exists predictions_no_edit on predictions;
create trigger predictions_no_edit before update on predictions for each row execute function forbid_prediction_edit();

create or replace function forbid_result_delete() returns trigger language plpgsql as $$
begin
  raise exception 'prediction results are permanent';
end $$;
drop trigger if exists prediction_results_no_delete on prediction_results;
create trigger prediction_results_no_delete before delete on prediction_results for each row execute function forbid_result_delete();

-- ---------------------------------------------------------------------------
-- Security: Row Level Security on every table with no anon/authenticated
-- policies. Only the engine (service role / direct Postgres connection) can
-- read or write. The browser never talks to the database directly.
-- ---------------------------------------------------------------------------

alter table api_logs enable row level security;

alter table backtesting_results enable row level security;

alter table data_sources enable row level security;

alter table engine_requests enable row level security;

alter table entity_xref enable row level security;

alter table injuries enable row level security;

alter table job_runs enable row level security;

alter table model_artifacts enable row level security;

alter table model_performance enable row level security;

alter table model_versions enable row level security;

alter table player_statistics enable row level security;

alter table research_reports enable row level security;

alter table simulation_results enable row level security;

alter table sports enable row level security;

alter table leagues enable row level security;

alter table players enable row level security;

alter table teams enable row level security;

alter table games enable row level security;

alter table historical_market_data enable row level security;

alter table lineups enable row level security;

alter table predictions enable row level security;

alter table team_statistics enable row level security;

alter table weather_data enable row level security;

alter table prediction_results enable row level security;

-- ===================== PART B: dashboard access =====================
-- Dashboard access for a Supabase-native frontend (e.g. built with Lovable).
-- Run AFTER 20261129000000_init.sql.
--
-- Model:  signed-in users (Supabase Auth) may READ research data. Nobody can write
-- research data from the browser: only the engine (direct Postgres connection used
-- by GitHub Actions) writes. Users may only queue requests for themselves.
-- Tip: after creating your own login, disable new sign-ups in
-- Authentication -> Sign In / Providers -> "Allow new users to sign up".

-- ---------------------------------------------------------------- read access
do $$
declare t text;
begin
  foreach t in array array[
    'sports','leagues','teams','games','team_statistics','player_statistics','injuries','lineups',
    'weather_data','historical_market_data','data_sources','model_versions','predictions',
    'prediction_results','simulation_results','model_performance','backtesting_results',
    'api_logs','job_runs','research_reports'
  ] loop
    execute format('drop policy if exists "signed-in users can read" on %I', t);
    execute format('create policy "signed-in users can read" on %I for select to authenticated using (true)', t);
    execute format('grant select on %I to authenticated', t);
  end loop;
end $$;

-- model_artifacts and entity_xref stay private (no policy = no access).

-- ---------------------------------------------------------------- request queue
alter table engine_requests drop constraint if exists engine_requests_kind_chk;
alter table engine_requests
  add constraint engine_requests_kind_chk check (kind in ('simulate','forecast','job'));

drop policy if exists "users queue own requests" on engine_requests;
create policy "users queue own requests" on engine_requests
  for insert to authenticated
  with check (requested_by = auth.uid()::text and status = 'queued' and result is null);

drop policy if exists "users read own requests" on engine_requests;
create policy "users read own requests" on engine_requests
  for select to authenticated using (requested_by = auth.uid()::text);

grant select, insert on engine_requests to authenticated;

-- ---------------------------------------------------------------- convenience views
-- security_invoker: the views apply the caller's RLS permissions.
create or replace view v_upcoming_forecasts with (security_invoker = true) as
select g.id as game_id, g.league_id as sport, g.season, g.week, g.start_time_utc, g.venue_name,
       g.home_team_id, g.away_team_id, ht.name as home_team, at.name as away_team,
       p.id as prediction_id, p.status as prediction_status, p.stage, p.created_at as predicted_at,
       p.prob_home_win, p.prob_away_win, p.prob_tie, p.projected_winner_team_id,
       p.proj_home_score, p.proj_away_score, p.proj_margin, p.proj_total,
       p.research_confidence, p.confidence_label
from games g
join teams ht on ht.id = g.home_team_id
join teams at on at.id = g.away_team_id
left join lateral (
  select * from predictions pr where pr.game_id = g.id and pr.kind = 'live'
  order by pr.created_at desc limit 1
) p on true
where g.status = 'scheduled' and g.start_time_utc > now() and g.start_time_utc < now() + interval '8 days';

create or replace view v_prediction_history with (security_invoker = true) as
select p.id as prediction_id, p.kind, p.stage, p.status, p.sport_id as sport, p.created_at, p.event_start_utc,
       g.game_date, g.season, g.home_team_id, g.away_team_id, p.projected_winner_team_id, p.prob_home_win,
       p.proj_home_score, p.proj_away_score, p.research_confidence, p.confidence_label, p.model_version_id,
       r.home_score, r.away_score, r.correct_winner, r.brier, r.log_loss, r.margin_error, r.total_error
from predictions p
join games g on g.id = p.game_id
left join prediction_results r on r.prediction_id = p.id;

create or replace view v_player_directory with (security_invoker = true) as
select ps.player_id, g.league_id as sport, max(ps.stats->>'name') as name, max(ps.team_id) as team_id,
       count(*) as games, max(ps.season) as last_season
from player_statistics ps join games g on g.id = ps.game_id
group by ps.player_id, g.league_id;

grant select on v_upcoming_forecasts, v_prediction_history, v_player_directory to authenticated;
````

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

````text
Create a Supabase Edge Function named exactly "engine-dispatch" with EXACTLY the code below (do not modify it, keep JWT verification ON), deploy it, and then ask me to add these three secrets for it:
- GH_DISPATCH_TOKEN  (my GitHub fine-grained token)
- GH_REPO            (value: peakleadco-sudo/ltr-growth)
- GH_REF             (value: main)
Do not create any database tables or other functions.

// Supabase Edge Function: engine-dispatch
//
// Called by the dashboard after it inserts a row into `engine_requests`.
// 1. Verifies the caller is a signed-in user (their JWT).
// 2. Confirms the request exists, is queued, and belongs to that user (RLS does this).
// 3. Starts the GitHub Actions workflow "engine-on-demand.yml", which processes the queue.
//
// Secrets (Supabase -> Edge Functions -> Secrets):
//   GH_DISPATCH_TOKEN  fine-grained GitHub token, this repository only, permission "Actions: Read and write"
//   GH_REPO            e.g. "your-name/ltr-growth"
//   GH_REF             branch with the workflows, e.g. "main"
// SUPABASE_URL and SUPABASE_ANON_KEY are provided automatically.

import { createClient } from "npm:@supabase/supabase-js@2.45.4";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "POST only" }, 405);

  const auth = req.headers.get("Authorization") ?? "";
  if (!auth.startsWith("Bearer ")) return json({ error: "not signed in" }, 401);

  const supabase = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
    global: { headers: { Authorization: auth } },
  });
  const { data: userData, error: userErr } = await supabase.auth.getUser();
  if (userErr || !userData?.user) return json({ error: "not signed in" }, 401);

  let requestId = "";
  try {
    const body = await req.json();
    requestId = String(body?.request_id ?? "");
  } catch {
    return json({ error: "invalid JSON body" }, 400);
  }
  if (!/^[0-9a-f-]{36}$/i.test(requestId)) return json({ error: "request_id must be a UUID" }, 400);

  // RLS guarantees users can only see their own requests.
  const { data: row, error: rowErr } = await supabase
    .from("engine_requests").select("id,status").eq("id", requestId).maybeSingle();
  if (rowErr) return json({ error: rowErr.message }, 500);
  if (!row) return json({ error: "request not found" }, 404);
  if (row.status !== "queued") return json({ ok: true, note: `request already ${row.status}` });

  const repo = Deno.env.get("GH_REPO");
  const token = Deno.env.get("GH_DISPATCH_TOKEN");
  const ref = Deno.env.get("GH_REF") ?? "main";
  if (!repo || !token) return json({ error: "GH_REPO / GH_DISPATCH_TOKEN secrets are not set" }, 500);

  const gh = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/engine-on-demand.yml/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref, inputs: { request_id: requestId } }),
  });
  if (gh.status !== 204) {
    return json({ error: `GitHub dispatch failed (${gh.status}): ${(await gh.text()).slice(0, 300)}` }, 502);
  }
  return json({ ok: true, request_id: requestId, note: "queued; results usually appear in 2-4 minutes" });
});
````

✅ When Lovable asks for the secrets, paste the token from Step 3.4, then `peakleadco-sudo/ltr-growth`, then `main`.
*If Lovable can't create functions:* Supabase → **Edge Functions → Deploy a new function → Via Editor** → name `engine-dispatch` → paste only the code (from `import` to the end) → **Deploy**. Then add the three secrets under **Edge Functions → Secrets**.

---

## Step 4: GitHub, part 2: start the engine (2 clicks, then about 3 hours of waiting)

Repository → **Actions** tab (click **"I understand my workflows, enable them"** if shown) → **"Engine - first-time setup (bootstrap)"** → **Run workflow** → leave the defaults → **Run workflow**.
This downloads all the history, validates it, runs the backtests, trains the models and makes the first forecasts. You can do Paste 3 while it runs. A green ✓ means it's done; if it's red, open it to read the error (usually a typo in `DATABASE_URL`).

After that, **"Engine - scheduled research jobs"** runs by itself: every morning, around game times, after games, weekly and monthly.

---

## 📋 PASTE 3 of 3: the dashboard

````text
` lines as the first message.

If Lovable runs out of daily messages part-way, continue later with:
*"Continue building the remaining pages exactly as specified in my original prompt. Do not change the database."*
````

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
