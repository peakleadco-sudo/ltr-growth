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
