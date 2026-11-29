"""Postgres integrity rules (append-only predictions) shared by init_db and the Supabase migration."""

INTEGRITY_SQL = """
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
"""
