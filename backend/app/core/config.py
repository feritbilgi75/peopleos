"""Environment-based configuration (12-factor). No secrets have defaults that work in production."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PEOPLEOS_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+pysqlite:///./peopleos-dev.db"
    db_pool_size: int = 20
    db_max_overflow: int = 20

    # Browser origins allowed by CORS. The Vite dev server proxies /api, so in the
    # default setup no cross-origin request is needed at all.
    cors_origins: list[str] = Field(default_factory=list)

    session_cookie_name: str = "peopleos_session"
    csrf_cookie_name: str = "peopleos_csrf"
    csrf_header_name: str = "X-PeopleOS-CSRF"
    cookie_secure: bool = False
    session_idle_timeout_minutes: int = 30
    session_absolute_timeout_hours: int = 8
    session_touch_interval_seconds: int = 60

    lockout_threshold: int = 5
    lockout_minutes: int = 15
    login_rate_limit_per_minute: int = 20

    # scrypt cost (N). 2**14 matches Project #1; tests lower it for speed.
    scrypt_n: int = 2**14

    # Module 4 — HR Copilot. "deterministic" needs no network and is the default;
    # "openai_compatible" sends only the question, the asker's own facts and policy
    # excerpts to the configured endpoint (ADR-007, ADR-011).
    llm_provider: Literal["deterministic", "openai_compatible"] = "deterministic"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_timeout_seconds: float = 8.0
    copilot_rate_limit_per_minute: int = 20
    survey_min_group_size: int = 5

    log_level: str = "INFO"
    log_json: bool = True

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.environment == "production":
            if not self.cookie_secure:
                raise ValueError("PEOPLEOS_COOKIE_SECURE must be true in production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("SQLite is not supported in production")
            if self.survey_min_group_size < 5:
                raise ValueError("survey anonymity threshold must be at least 5 in production")
            if self.scrypt_n < 2**14:
                raise ValueError("scrypt cost too low for production")
        if self.llm_provider == "openai_compatible" and not (self.llm_base_url and self.llm_model):
            raise ValueError("PEOPLEOS_LLM_BASE_URL and PEOPLEOS_LLM_MODEL are required")
        return self

    @property
    def session_idle_timeout(self) -> timedelta:
        return timedelta(minutes=self.session_idle_timeout_minutes)

    @property
    def session_absolute_timeout(self) -> timedelta:
        return timedelta(hours=self.session_absolute_timeout_hours)

    @property
    def lockout_duration(self) -> timedelta:
        return timedelta(minutes=self.lockout_minutes)


@lru_cache
def get_settings() -> Settings:
    return Settings()
