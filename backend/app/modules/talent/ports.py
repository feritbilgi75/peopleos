"""Skills port consumed by Module 4 decision support (Ports & Adapters).

Deliberately contains *only* job-related data (skills, levels, courses): no age,
gender, nationality, health or family data can reach the scoring code (FR-DECISION-003).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class SkillDTO:
    key: str
    name: str
    category: str


@dataclass(frozen=True)
class CourseDTO:
    key: str
    title: str
    skill_key: str
    target_level: int
    hours: int


class SkillsDirectory(Protocol):
    def skills(self) -> list[SkillDTO]: ...

    def profile(self, employee_id: int) -> dict[str, int]:
        """Skill key → assessed level (1–5) for one employee."""
        ...

    def profiles(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]: ...

    def courses(self) -> list[CourseDTO]: ...


# --- Module 2 ports offered to other modules (MODULE2_PLAN.md section 8) ---
# Contracts only, read-only. SkillsDirectory above is frozen. Module 2 never sends
# 360 answers, feedback text, CV text, candidate identities or potential flags.

# Recruiting (2.2.1)


@dataclass(frozen=True)
class StageCountDTO:
    requisition_id: int
    department_id: int
    stage: str  # applied | screening | interview | offer | hired | rejected | withdrawn
    count: int


@dataclass(frozen=True)
class HireDTO:
    application_id: int
    requisition_id: int
    department_id: int
    position_id: int | None
    internal: bool
    applied_on: date
    decided_on: date
    days_to_hire: int
    source: str  # referral | job_board | agency | internal | other


class RecruitingFacts(Protocol):
    def pipeline(self, *, as_of: date, department_id: int | None = None) -> list[StageCountDTO]: ...

    def hires(self, *, since: date, until: date) -> list[HireDTO]: ...

    def open_requisitions(self, *, as_of: date) -> list[tuple[int, int, int]]:
        """(requisition_id, department_id, open headcount)."""
        ...


# Performance (2.2.3)


@dataclass(frozen=True)
class RatingDTO:
    employee_id: int
    cycle_id: int
    overall: int  # 1-5, released reviews only
    goal_progress_pct: float | None


class PerformanceFacts(Protocol):
    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        """(id, name, start, end) of released cycles."""
        ...

    def ratings(self, cycle_id: int) -> list[RatingDTO]: ...

    def latest_rating(self, employee_id: int) -> RatingDTO | None: ...


# Learning (2.2.4). Per-employee skill levels come from SkillsDirectory.profiles().


@dataclass(frozen=True)
class EnrolmentDTO:
    employee_id: int
    course_key: str
    skill_key: str
    status: str  # enrolled | completed | withdrawn
    outcome: str | None  # pass | fail
    hours: int
    enrolled_on: date
    completed_on: date | None


@dataclass(frozen=True)
class CertificationDTO:
    employee_id: int
    type_key: str
    issued_on: date
    expires_on: date | None


class LearningFacts(Protocol):
    def enrolments(self, *, since: date, until: date) -> list[EnrolmentDTO]: ...

    def certifications(self, *, as_of: date) -> list[CertificationDTO]:
        """Certifications valid on that date."""
        ...

    def skill_supply(self) -> dict[str, dict[int, int]]:
        """skill_key -> {level: number of employees}."""
        ...


# Career (2.2.5)


@dataclass(frozen=True)
class MovementDTO:
    employee_id: int
    kind: str  # promotion | lateral | exit
    on: date
    from_department_id: int | None
    to_department_id: int | None
    source_ref: str  # "application:42" or "lifecycle_case:7"


@dataclass(frozen=True)
class SuccessionCoverageDTO:
    """Counts only. Module 3 never learns who the successors are."""

    position_id: int
    department_id: int
    risk_of_loss: str
    successors_ready_now: int
    successors_total: int


class CareerFacts(Protocol):
    def movements(self, *, since: date, until: date) -> list[MovementDTO]: ...

    def succession_coverage(self) -> list[SuccessionCoverageDTO]: ...


# --- Ports Module 3 needs from Module 2 (MODULE3_PLAN.md section 8.3) ---
# Final ratings come from PerformanceFacts (released_cycles + ratings), not a second port.


@dataclass(frozen=True)
class RequisitionDTO:
    id: int
    department_id: int
    opened_on: date
    filled_on: date | None
    cancelled_on: date | None
    applicants: int
    offers_made: int
    offers_accepted: int


class RecruitingPipeline(Protocol):
    def requisitions(self, *, start: date, end: date) -> list[RequisitionDTO]:
        """Requisitions open at any point in [start, end]."""
        ...


@dataclass(frozen=True)
class GoalOutcomeDTO:
    employee_id: int
    due_on: date
    completed: bool


class PerformanceRecords(Protocol):
    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]: ...


# --- Port offered to Module 4 decision support (FR-DECISION-007) ---
# Read-only. Requisition terms and Module 2's stored CV screening result per open application.
# No candidate name, e-mail, photo, source, CV text or snippet crosses this port: the
# application id is the only handle, so nothing personal can reach Module 4's ranking.


@dataclass(frozen=True)
class OpenRequisitionDTO:
    id: int
    title: str
    department_id: int
    hiring_manager_employee_id: int
    headcount: int
    skills: tuple[tuple[str, int, int, bool], ...]  # (skill_key, min_level, weight, required)


@dataclass(frozen=True)
class ScreeningTermDTO:
    kind: str  # skill | keyword
    label: str  # the requisition's term, never CV text
    weight: int
    required: bool
    matched: bool


@dataclass(frozen=True)
class ScreenedApplicationDTO:
    application_id: int
    stage: str  # an open stage: applied | screening | interview | offer
    score: float | None  # Module 2's latest screening score, None when not screened yet
    rules_version: str | None
    terms: tuple[ScreeningTermDTO, ...]
    missing_required: tuple[str, ...]


class RecruitmentShortlist(Protocol):
    def open_requisitions(self) -> list[OpenRequisitionDTO]:
        """Requisitions with status ``open``."""
        ...

    def open_requisition(self, requisition_id: int) -> OpenRequisitionDTO | None:
        """One requisition, or None when it does not exist or is not open."""
        ...

    def screened_applications(self, requisition_id: int) -> list[ScreenedApplicationDTO]:
        """Applications still in an open stage, with their latest stored screening."""
        ...
