"""Relational schema (single source of truth).

`scripts/generate_supabase_sql.py` compiles these tables into the Supabase
migration in `supabase/migrations/`. Tests run the same schema on SQLite and
on a real PostgreSQL server.

Conventions
-----------
* Canonical identifiers: ``<LEAGUE>-<code>`` (e.g. ``NFL-KC``, ``NBA-BOS``),
  games ``<LEAGUE>-<provider game key>``. Provider IDs map through ``entity_xref``.
* Every sourced row stores ``source`` plus two independent timestamps:
  ``source_updated_at`` (when the provider says the fact was true/published)
  and ``retrieved_at`` (when we fetched it).
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    JSON,
    Date,
    LargeBinary,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


TS = DateTime(timezone=True)


class Sport(Base):
    __tablename__ = "sports"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # 'NFL', 'NBA'
    name: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    activation_reason: Mapped[str | None] = mapped_column(Text)
    activated_at: Mapped[dt.datetime | None] = mapped_column(TS)


class League(Base):
    __tablename__ = "leagues"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    sport_id: Mapped[str] = mapped_column(ForeignKey("sports.id"))
    name: Mapped[str] = mapped_column(String(128))
    level: Mapped[str] = mapped_column(String(32), default="pro")


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    league_id: Mapped[str] = mapped_column(ForeignKey("leagues.id"), index=True)
    abbreviation: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(128))
    venue_name: Mapped[str | None] = mapped_column(String(128))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    timezone: Mapped[str | None] = mapped_column(String(64))
    altitude_m: Mapped[float | None] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Player(Base):
    __tablename__ = "players"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    league_id: Mapped[str] = mapped_column(ForeignKey("leagues.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    position: Mapped[str | None] = mapped_column(String(16))
    team_id: Mapped[str | None] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(32))
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class EntityXref(Base):
    """Maps provider-specific identifiers to canonical identifiers."""

    __tablename__ = "entity_xref"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(16))  # team | player | game
    provider: Mapped[str] = mapped_column(String(32))
    provider_id: Mapped[str] = mapped_column(String(64))
    canonical_id: Mapped[str] = mapped_column(String(64), index=True)
    __table_args__ = (UniqueConstraint("entity_type", "provider", "provider_id"),)


class Game(Base):
    __tablename__ = "games"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    league_id: Mapped[str] = mapped_column(ForeignKey("leagues.id"), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    season_type: Mapped[str] = mapped_column(String(8))  # REG | POST
    week: Mapped[int | None] = mapped_column(Integer)
    start_time_utc: Mapped[dt.datetime | None] = mapped_column(TS, index=True)
    game_date: Mapped[dt.date | None] = mapped_column(Date, index=True)
    home_team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), index=True)
    away_team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), index=True)
    neutral_site: Mapped[bool] = mapped_column(Boolean, default=False)
    venue_name: Mapped[str | None] = mapped_column(String(128))
    venue_latitude: Mapped[float | None] = mapped_column(Float)
    venue_longitude: Mapped[float | None] = mapped_column(Float)
    roof: Mapped[str | None] = mapped_column(String(16))
    surface: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled|final|postponed
    home_score: Mapped[int | None] = mapped_column(Integer)
    away_score: Mapped[int | None] = mapped_column(Integer)
    overtime: Mapped[bool | None] = mapped_column(Boolean)
    extra: Mapped[dict | None] = mapped_column(JsonType)  # provider fields (QBs, coaches, rest)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (Index("ix_games_league_season", "league_id", "season"),)


class TeamStatistics(Base):
    __tablename__ = "team_statistics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), index=True)
    stats: Mapped[dict] = mapped_column(JsonType)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("game_id", "team_id", "source"),)


class PlayerStatistics(Base):
    __tablename__ = "player_statistics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[str | None] = mapped_column(String(64), index=True)
    player_id: Mapped[str] = mapped_column(String(64), index=True)
    team_id: Mapped[str | None] = mapped_column(String(32), index=True)
    season: Mapped[int] = mapped_column(Integer)
    week: Mapped[int | None] = mapped_column(Integer)
    game_date: Mapped[dt.date | None] = mapped_column(Date)
    minutes: Mapped[float | None] = mapped_column(Float)
    stats: Mapped[dict] = mapped_column(JsonType)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("game_id", "player_id", "source"),)


class Injury(Base):
    __tablename__ = "injuries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    league_id: Mapped[str] = mapped_column(String(16), index=True)
    player_id: Mapped[str] = mapped_column(String(64), index=True)
    player_name: Mapped[str] = mapped_column(String(128))
    position: Mapped[str | None] = mapped_column(String(16))
    team_id: Mapped[str] = mapped_column(String(32), index=True)
    season: Mapped[int] = mapped_column(Integer)
    week: Mapped[int | None] = mapped_column(Integer)
    report_status: Mapped[str | None] = mapped_column(String(32))  # Out/Doubtful/Questionable
    practice_status: Mapped[str | None] = mapped_column(Text)
    injury: Mapped[str | None] = mapped_column(Text)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=True)  # official report vs rumor
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("league_id", "season", "week", "player_id", "source"),)


class Lineup(Base):
    __tablename__ = "lineups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    team_id: Mapped[str] = mapped_column(String(32))
    player_id: Mapped[str] = mapped_column(String(64))
    player_name: Mapped[str | None] = mapped_column(String(128))
    position: Mapped[str | None] = mapped_column(String(16))
    is_starter: Mapped[bool] = mapped_column(Boolean, default=True)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("game_id", "team_id", "player_id", "source"),)


class WeatherData(Base):
    __tablename__ = "weather_data"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # observed | forecast | archive
    valid_time_utc: Mapped[dt.datetime | None] = mapped_column(TS)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    wind_speed_kph: Mapped[float | None] = mapped_column(Float)
    wind_direction_deg: Mapped[float | None] = mapped_column(Float)
    precipitation_mm: Mapped[float | None] = mapped_column(Float)
    humidity_pct: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("game_id", "kind", "source", "valid_time_utc"),)


class HistoricalMarketData(Base):
    """Archived market lines — used ONLY for historical research and benchmarks."""

    __tablename__ = "historical_market_data"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    snapshot: Mapped[str] = mapped_column(String(16))  # closing | opening | timestamped
    bookmaker: Mapped[str] = mapped_column(String(64), default="consensus")
    home_spread: Mapped[float | None] = mapped_column(Float)  # negative = home favoured
    total: Mapped[float | None] = mapped_column(Float)
    home_moneyline: Mapped[float | None] = mapped_column(Float)
    away_moneyline: Mapped[float | None] = mapped_column(Float)
    home_implied_prob_novig: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32))
    source_updated_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retrieved_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("game_id", "snapshot", "bookmaker", "source"),)


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(Text)
    base_url: Mapped[str] = mapped_column(String(256))
    requires_key: Mapped[bool] = mapped_column(Boolean)
    configured: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(24), default="untested")  # operational|failing|not_configured|untested
    last_test_at: Mapped[dt.datetime | None] = mapped_column(TS)
    last_success_at: Mapped[dt.datetime | None] = mapped_column(TS)
    last_error_at: Mapped[dt.datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)
    rate_limit_remaining: Mapped[int | None] = mapped_column(Integer)
    coverage: Mapped[dict | None] = mapped_column(JsonType)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sport_id: Mapped[str] = mapped_column(String(16), index=True)
    target: Mapped[str] = mapped_column(String(32))  # home_win | margin | total
    model_type: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="challenger")  # champion|challenger|retired
    feature_set: Mapped[list | None] = mapped_column(JsonType)
    params: Mapped[dict | None] = mapped_column(JsonType)
    train_seasons: Mapped[list | None] = mapped_column(JsonType)
    validation_metrics: Mapped[dict | None] = mapped_column(JsonType)
    artifact_path: Mapped[str | None] = mapped_column(String(512))
    artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    parent_version_id: Mapped[str | None] = mapped_column(String(64))
    promotion_evidence: Mapped[dict | None] = mapped_column(JsonType)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    promoted_at: Mapped[dt.datetime | None] = mapped_column(TS)
    retired_at: Mapped[dt.datetime | None] = mapped_column(TS)


class Prediction(Base):
    """Append-only. Postgres triggers in the migration forbid DELETE and edits."""

    __tablename__ = "predictions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    sport_id: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # live (made before event) | backtest
    stage: Mapped[str] = mapped_column(String(16), default="manual")  # morning|t-3h|t-1h|t-15m|manual
    status: Mapped[str] = mapped_column(String(24))  # published | insufficient_data | rejected
    model_version_id: Mapped[str | None] = mapped_column(String(64))
    input_data_version: Mapped[str] = mapped_column(String(64))  # sha256 of inputs
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    event_start_utc: Mapped[dt.datetime | None] = mapped_column(TS)
    projected_winner_team_id: Mapped[str | None] = mapped_column(String(32))
    prob_home_win: Mapped[float | None] = mapped_column(Float)
    prob_away_win: Mapped[float | None] = mapped_column(Float)
    prob_tie: Mapped[float | None] = mapped_column(Float)
    proj_home_score: Mapped[float | None] = mapped_column(Float)
    proj_away_score: Mapped[float | None] = mapped_column(Float)
    proj_margin: Mapped[float | None] = mapped_column(Float)
    proj_total: Mapped[float | None] = mapped_column(Float)
    research_confidence: Mapped[float | None] = mapped_column(Float)
    confidence_label: Mapped[str | None] = mapped_column(String(48))
    payload: Mapped[dict] = mapped_column(JsonType)  # full forecast document
    verification: Mapped[dict | None] = mapped_column(JsonType)
    __table_args__ = (Index("ix_predictions_kind_sport", "kind", "sport_id"),)


class PredictionResult(Base):
    __tablename__ = "prediction_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prediction_id: Mapped[str] = mapped_column(ForeignKey("predictions.id"), unique=True)
    home_score: Mapped[int] = mapped_column(Integer)
    away_score: Mapped[int] = mapped_column(Integer)
    home_won: Mapped[float] = mapped_column(Float)  # 1, 0 or 0.5 for tie
    correct_winner: Mapped[bool | None] = mapped_column(Boolean)
    brier: Mapped[float | None] = mapped_column(Float)
    log_loss: Mapped[float | None] = mapped_column(Float)
    margin_error: Mapped[float | None] = mapped_column(Float)
    total_error: Mapped[float | None] = mapped_column(Float)
    evaluated_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    result_source: Mapped[str] = mapped_column(String(32))


class SimulationResult(Base):
    __tablename__ = "simulation_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    prediction_id: Mapped[str | None] = mapped_column(String(36), index=True)
    game_id: Mapped[str | None] = mapped_column(String(64), index=True)
    sport_id: Mapped[str] = mapped_column(String(16))
    is_hypothetical: Mapped[bool] = mapped_column(Boolean, default=False)
    n_simulations: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(Integer)
    inputs: Mapped[dict] = mapped_column(JsonType)
    summary: Mapped[dict] = mapped_column(JsonType)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class ModelPerformance(Base):
    __tablename__ = "model_performance"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sport_id: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # live | backtest
    model_version_id: Mapped[str | None] = mapped_column(String(64))
    window: Mapped[str] = mapped_column(String(32))  # all | last_30d | season_2025 ...
    n: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(JsonType)
    computed_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class BacktestingResult(Base):
    __tablename__ = "backtesting_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    sport_id: Mapped[str] = mapped_column(String(16), index=True)
    target: Mapped[str] = mapped_column(String(32))
    model_type: Mapped[str] = mapped_column(String(64))
    test_season: Mapped[int] = mapped_column(Integer)
    n_games: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(JsonType)
    calibration: Mapped[dict | None] = mapped_column(JsonType)
    config: Mapped[dict | None] = mapped_column(JsonType)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class ApiLog(Base):
    __tablename__ = "api_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    endpoint: Mapped[str] = mapped_column(String(512))
    method: Mapped[str] = mapped_column(String(8), default="GET")
    status_code: Mapped[int | None] = mapped_column(Integer)
    ok: Mapped[bool] = mapped_column(Boolean)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    from_cache: Mapped[bool] = mapped_column(Boolean, default=False)
    rate_limit_remaining: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)


class JobRun(Base):
    """Audit trail of automated jobs (n8n / scheduler)."""

    __tablename__ = "job_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16))  # running | ok | failed
    started_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(TS)
    detail: Mapped[dict | None] = mapped_column(JsonType)
    error: Mapped[str | None] = mapped_column(Text)


class ModelArtifact(Base):
    """Serialized model bundles stored in the database, so stateless runners
    (GitHub Actions, containers without disks) can load the exact champion."""

    __tablename__ = "model_artifacts"
    artifact_path: Mapped[str] = mapped_column(String(512), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class ResearchReport(Base):
    """Latest research outputs (backtest, factor study, weather, player validation,
    live performance) as JSON for dashboards that read the database directly."""

    __tablename__ = "research_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sport_id: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(32))  # backtest | factors | weather | players | performance
    payload: Mapped[dict] = mapped_column(JsonType)
    generated_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    __table_args__ = (UniqueConstraint("sport_id", "kind"),)


class EngineRequest(Base):
    """On-demand work queued by the dashboard (simulation, forecast, job) and
    processed by the engine runner (`sportsintel process-requests`)."""

    __tablename__ = "engine_requests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    kind: Mapped[str] = mapped_column(String(16))  # simulate | forecast | job
    params: Mapped[dict] = mapped_column(JsonType)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)  # queued|running|done|failed
    result: Mapped[dict | None] = mapped_column(JsonType)
    error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    started_at: Mapped[dt.datetime | None] = mapped_column(TS)
    finished_at: Mapped[dt.datetime | None] = mapped_column(TS)


ALL_TABLES = [t.name for t in Base.metadata.sorted_tables]
