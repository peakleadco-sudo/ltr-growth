"""Runtime configuration loaded from environment variables (never hard-coded).

Secrets (API keys, database passwords) are read only from the environment or
from an untracked `.env` file. They are never sent to the browser.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENGINE_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ENGINE_ROOT / ".env"), str(ENGINE_ROOT.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Database -------------------------------------------------------
    # Supabase: Project Settings -> Database -> Connection string (URI).
    # Use the "Session pooler" URI, and replace the prefix
    # "postgresql://" with "postgresql+psycopg://".
    database_url: str = Field(
        default=f"sqlite:///{ENGINE_ROOT / 'data' / 'engine.db'}",
        description="SQLAlchemy URL. Production must point at Supabase Postgres.",
    )

    # --- Engine security --------------------------------------------------
    engine_api_key: str = Field(default="", description="Required header X-API-Key for write/job endpoints.")
    allowed_origins: str = "http://localhost:3000"

    # --- Data providers ---------------------------------------------------
    # SportsDataIO issues one key per sport product. SPORTSDATAIO_API_KEY is used when the
    # sport-specific key is not set.
    sportsdataio_api_key: str = ""
    sportsdataio_nfl_api_key: str = ""
    sportsdataio_nba_api_key: str = ""
    # Free-trial keys return intentionally scrambled numbers: never forecast from them.
    sportsdataio_trial: bool = False
    apisports_api_key: str = ""
    odds_api_key: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    # Open-Meteo needs no key for non-commercial use. A commercial key is optional.
    openmeteo_api_key: str = ""

    # --- Caching / infra --------------------------------------------------
    redis_url: str = ""
    http_timeout_s: float = 30.0
    http_max_retries: int = 4
    cache_dir: str = str(ENGINE_ROOT / "data" / "cache")
    artifact_dir: str = str(ENGINE_ROOT / "data" / "models")

    # --- Research policy --------------------------------------------------
    monte_carlo_min_sims: int = 10_000
    monte_carlo_max_sims: int = 200_000
    monte_carlo_target_se: float = 0.0025  # std error on win probability
    # When True, a prediction is withheld unless critical fields were confirmed
    # by two independent providers. Off by default because only one provider is
    # reachable until keys are added; the confidence score is penalised instead.
    require_cross_source: bool = False
    max_injury_report_age_hours: float = 96.0
    nflverse_base: str = "https://github.com/nflverse/nflverse-data/releases/download"
    nflverse_schedule_url: str = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
    nba_public_base: str = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    Path(s.cache_dir).mkdir(parents=True, exist_ok=True)
    Path(s.artifact_dir).mkdir(parents=True, exist_ok=True)
    if s.is_sqlite:
        Path(s.database_url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)
    return s
