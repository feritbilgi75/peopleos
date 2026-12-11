"""Environment-based configuration (12-factor). No secrets have defaults that work in production."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PEOPLEOS_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite+pysqlite:///./peopleos-dev.db"
    # Connection budget (ADR-009). Each API worker process has its own pool, so the server
    # can open up to web_workers x (db_pool_size + db_max_overflow) connections. PostgreSQL
    # allows 100 by default (max_connections); the API may use at most db_connection_budget
    # of them, the rest is left for the outbox worker, migrations and admin sessions.
    # Defaults: 4 x (10 + 5) = 60 <= 80. A request that finds the pool empty waits at most
    # db_pool_timeout_seconds, then gets 503 (logged as database_unavailable).
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=5, ge=0)
    db_pool_timeout_seconds: float = Field(default=5.0, gt=0)
    db_connection_budget: int = Field(default=80, ge=1)
    # uvicorn reads WEB_CONCURRENCY for its worker count; read here only for the budget check.
    web_workers: int = Field(
        default=1, ge=1, validation_alias=AliasChoices("WEB_CONCURRENCY", "PEOPLEOS_WEB_WORKERS")
    )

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

    # Module 2 — access provisioning for joiners and leavers (PDF §2.2.2). "recorded" calls no
    # outside system and is the default. "webhook" posts a signed JSON request (HMAC-SHA256)
    # to the one URL the operator sets here; no request ever carries a URL. The secret lives
    # in the environment only and is never logged. https only, except a localhost URL in
    # development and test.
    access_provisioner: Literal["recorded", "webhook"] = "recorded"
    access_webhook_url: str | None = None
    access_webhook_secret: SecretStr | None = None
    access_webhook_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    access_webhook_max_attempts: int = Field(default=5, ge=1, le=20)
    # Files on a completed joiner or leaver case are deleted this many days after it closed
    # (worker job ``lifecycle_file_retention``). A cancelled case loses its files at once.
    lifecycle_file_retention_days: int = Field(default=365, ge=1, le=3650)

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
            if self.web_workers * self.db_pool_limit > self.db_connection_budget:
                raise ValueError(
                    "WEB_CONCURRENCY x (PEOPLEOS_DB_POOL_SIZE + PEOPLEOS_DB_MAX_OVERFLOW) "
                    "exceeds PEOPLEOS_DB_CONNECTION_BUDGET"
                )
        if self.llm_provider == "openai_compatible" and not (self.llm_base_url and self.llm_model):
            raise ValueError("PEOPLEOS_LLM_BASE_URL and PEOPLEOS_LLM_MODEL are required")
        if self.access_provisioner == "webhook":
            self._check_access_webhook()
        return self

    def _check_access_webhook(self) -> None:
        """The webhook URL and secret come from the operator, never from a request."""
        url = urlsplit(self.access_webhook_url or "")
        local = url.hostname in ("localhost", "127.0.0.1", "::1")
        if not url.hostname or url.username or url.password:
            raise ValueError("PEOPLEOS_ACCESS_WEBHOOK_URL must be an absolute URL")
        if url.scheme != "https" and not (
            url.scheme == "http" and local and self.environment != "production"
        ):
            raise ValueError("PEOPLEOS_ACCESS_WEBHOOK_URL must use https")
        secret = self.access_webhook_secret.get_secret_value() if self.access_webhook_secret else ""
        if len(secret) < 32:
            raise ValueError("PEOPLEOS_ACCESS_WEBHOOK_SECRET must have at least 32 characters")

    @property
    def db_pool_limit(self) -> int:
        """Most connections one worker process can hold."""
        return self.db_pool_size + self.db_max_overflow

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
