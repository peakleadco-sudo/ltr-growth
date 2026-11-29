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
