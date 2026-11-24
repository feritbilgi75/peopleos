"""Composition root: builds long-lived infrastructure once per process (Dependency Injection).

Request-scoped objects (DB session, services) are built by FastAPI dependencies from
these singletons, so tests can swap any of them (clock, hasher, database) in one place.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.db import build_engine, build_session_factory
from app.core.metrics import RequestMetrics
from app.core.rate_limit import SlidingWindowLimiter
from app.modules.core_hr.adapters import SqlCoreHRDirectory, SqlLeaveLedger
from app.modules.core_hr.ports import CoreHRDirectory, LeaveLedger
from app.modules.experience.ports import LLMProvider
from app.modules.experience.providers.factory import build_llm_provider
from app.modules.talent.adapters import SqlSkillsDirectory
from app.modules.talent.ports import SkillsDirectory
from app.platform.identity.passwords import PasswordHasher


@dataclass
class Ports:
    """Adapter factories for cross-module ports. Business modules receive a port built
    from the request's DB session and never import another module's adapters."""

    core_hr: Callable[[Session], CoreHRDirectory] = SqlCoreHRDirectory
    leave_ledger: Callable[[Session], LeaveLedger] = SqlLeaveLedger
    skills: Callable[[Session], SkillsDirectory] = SqlSkillsDirectory


@dataclass
class Container:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    clock: Clock
    hasher: PasswordHasher
    login_limiter: SlidingWindowLimiter
    metrics: RequestMetrics
    llm: LLMProvider
    copilot_limiter: SlidingWindowLimiter
    ports: Ports = field(default_factory=Ports)


def build_container(settings: Settings, clock: Clock | None = None) -> Container:
    engine = build_engine(settings.database_url, settings.db_pool_size, settings.db_max_overflow)
    return Container(
        settings=settings,
        engine=engine,
        session_factory=build_session_factory(engine),
        clock=clock or SystemClock(),
        hasher=PasswordHasher(n=settings.scrypt_n),
        login_limiter=SlidingWindowLimiter(settings.login_rate_limit_per_minute, 60),
        metrics=RequestMetrics(),
        llm=build_llm_provider(settings),
        copilot_limiter=SlidingWindowLimiter(settings.copilot_rate_limit_per_minute, 60),
    )
