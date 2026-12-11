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
from app.modules.analytics.skills.adapters import SqlStaffingSignals
from app.modules.core_hr.adapters import SqlCoreHRDirectory, SqlLeaveLedger
from app.modules.core_hr.attendance.adapters import SqlAbsenceRecords, SqlTimeFacts
from app.modules.core_hr.hris.adapters import (
    SqlEmployeeLifecycle,
    SqlEmploymentHistory,
    SqlJobMoves,
    SqlQualificationDirectory,
    SqlWorkforceFacts,
)
from app.modules.core_hr.org.adapters import SqlOrgDirectory
from app.modules.core_hr.payroll.adapters import (
    SqlBenefitsDirectory,
    SqlPayrollAggregates,
    SqlPayrollTotals,
)
from app.modules.core_hr.ports import (
    AbsenceRecords,
    BenefitsDirectory,
    CoreHRDirectory,
    EmployeeLifecycle,
    EmploymentHistory,
    JobMoves,
    LeaveLedger,
    LeaveRequests,
    OrgDirectory,
    PayrollAggregates,
    PayrollTotals,
    QualificationDirectory,
    TimeFacts,
    WorkforceFacts,
)
from app.modules.experience.decision.adapters import SqlRoleMatcher
from app.modules.experience.ports import LLMProvider, RoleMatcher, StaffingSignals
from app.modules.experience.providers.factory import build_llm_provider
from app.modules.experience.workflows.adapters import WorkflowLeaveRequests
from app.modules.talent.adapters import SqlSkillsDirectory
from app.modules.talent.career.adapters import SqlCareerFacts
from app.modules.talent.hooks import HireListener, LifecycleHireListener
from app.modules.talent.learning.adapters import SqlLearningFacts
from app.modules.talent.performance.adapters import SqlPerformanceFacts, SqlPerformanceRecords
from app.modules.talent.ports import (
    CareerFacts,
    LearningFacts,
    PerformanceFacts,
    PerformanceRecords,
    RecruitingFacts,
    RecruitingPipeline,
    RecruitmentShortlist,
    SkillsDirectory,
)
from app.modules.talent.recruiting.adapters import SqlRecruitingFacts, SqlRecruitingPipeline
from app.modules.talent.recruiting.decision_adapters import SqlRecruitmentShortlist
from app.platform.audit.service import RequestMeta
from app.platform.identity.accounts import AccountAdmin, SqlAccountAdmin
from app.platform.identity.passwords import PasswordHasher


def _leave_requests(db: Session, clock: Clock, meta: RequestMeta) -> LeaveRequests:
    """Module 1 leave requests run on Module 4's workflow engine (FR-TIME-009)."""
    return WorkflowLeaveRequests(db, SqlCoreHRDirectory(db), SqlLeaveLedger(db), clock, meta)


@dataclass
class Ports:
    """Adapter factories for cross-module ports. Business modules receive a port built
    from the request's DB session and never import another module's adapters."""

    core_hr: Callable[[Session], CoreHRDirectory] = SqlCoreHRDirectory
    leave_ledger: Callable[[Session], LeaveLedger] = SqlLeaveLedger
    skills: Callable[[Session], SkillsDirectory] = SqlSkillsDirectory
    # Module 1 ports (SQL adapters in core_hr)
    org: Callable[[Session], OrgDirectory] = SqlOrgDirectory
    employee_lifecycle: Callable[[Session], EmployeeLifecycle] = SqlEmployeeLifecycle
    # Module 2 career applies an approved internal move to the employee record.
    job_moves: Callable[[Session], JobMoves] = SqlJobMoves
    qualifications: Callable[[Session], QualificationDirectory] = SqlQualificationDirectory
    workforce_facts: Callable[[Session], WorkforceFacts] = SqlWorkforceFacts
    employment_history: Callable[[Session], EmploymentHistory] = SqlEmploymentHistory
    time_facts: Callable[[Session], TimeFacts] = SqlTimeFacts
    absence: Callable[[Session], AbsenceRecords] = SqlAbsenceRecords
    payroll_totals: Callable[[Session], PayrollTotals] = SqlPayrollTotals
    payroll_aggregates: Callable[[Session], PayrollAggregates] = SqlPayrollAggregates
    # Module 4 HR Copilot reads the asker's own benefit enrolments (FR-AI-001).
    benefits: Callable[[Session], BenefitsDirectory] = SqlBenefitsDirectory
    # Module 2 ports (SQL adapters in talent)
    recruiting_facts: Callable[[Session], RecruitingFacts] = SqlRecruitingFacts
    recruiting_pipeline: Callable[[Session], RecruitingPipeline] = SqlRecruitingPipeline
    performance_facts: Callable[[Session], PerformanceFacts] = SqlPerformanceFacts
    performance_records: Callable[[Session], PerformanceRecords] = SqlPerformanceRecords
    learning_facts: Callable[[Session], LearningFacts] = SqlLearningFacts
    career_facts: Callable[[Session], CareerFacts] = SqlCareerFacts
    # In-module hook (talent/hooks.py): recruiting calls it after a hire decision;
    # the lifecycle slice opens the onboarding case.
    hire_listener: Callable[[Session], HireListener] = LifecycleHireListener
    role_matcher: Callable[[Session], RoleMatcher] = lambda db: SqlRoleMatcher(
        db, SqlSkillsDirectory(db)
    )
    # Module 4 decision support: recruitment (Module 2) and allocation (Module 3) signals
    recruitment_shortlist: Callable[[Session], RecruitmentShortlist] = SqlRecruitmentShortlist
    staffing_signals: Callable[[Session], StaffingSignals] = lambda db: SqlStaffingSignals(
        db, SqlCoreHRDirectory(db), SqlSkillsDirectory(db)
    )
    # Module 1 leave requests (FR-TIME-009): contract in core_hr, adapter in Module 4's engine.
    # Request-scoped clock and meta, because the engine writes audit rows and notifications.
    leave_requests: Callable[[Session, Clock, RequestMeta], LeaveRequests] = _leave_requests
    # Write port into the sign-in accounts (platform/identity): closing the sign-in of a
    # leaver, and moving the sign-in e-mail and name after an approved ESS change.
    account_admin: Callable[[Session, Clock], AccountAdmin] = SqlAccountAdmin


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
    engine = build_engine(
        settings.database_url,
        settings.db_pool_size,
        settings.db_max_overflow,
        settings.db_pool_timeout_seconds,
    )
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
