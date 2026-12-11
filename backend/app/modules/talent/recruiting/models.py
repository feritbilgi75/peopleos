"""Module 2 recruitment and applicant tracking: ORM models (infrastructure); own table prefix only.

Twelve tables (MODULE2_PLAN.md section 3.1). All rows are fictional demo data.
Foreign keys stay inside ``ta_``. Employees, departments, positions and users are plain integers.
The screened CV is plain text in ``ta_application.cv_text``. An uploaded CV file (if any) is
kept in ``ta_application_cv`` until it is replaced, deleted or the candidate is erased.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaRequisition(Base):
    __tablename__ = "ta_requisition"
    __table_args__ = (
        CheckConstraint("headcount BETWEEN 1 AND 50", name="requisition_headcount"),
        CheckConstraint(
            "status IN ('draft','pending','open','on_hold','closed','cancelled')",
            name="requisition_status",
        ),
        CheckConstraint(
            "visibility IN ('external','internal','both')", name="requisition_visibility"
        ),
        UniqueConstraint("created_by_user_id", "idempotency_key", name="uq_ta_requisition_idem"),
        Index("ix_ta_requisition_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(Integer, index=True)
    position_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hiring_manager_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    headcount: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    # Module 2 internal mobility (WP-2e) reads this; recruiting only stores it.
    visibility: Mapped[str] = mapped_column(
        String(10), default="external", server_default="external"
    )
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    approved_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaRequisitionSkill(Base):
    __tablename__ = "ta_requisition_skill"
    __table_args__ = (
        CheckConstraint("min_level BETWEEN 1 AND 5", name="req_skill_level"),
        CheckConstraint("weight BETWEEN 1 AND 5", name="req_skill_weight"),
    )

    requisition_id: Mapped[int] = mapped_column(ForeignKey("ta_requisition.id"), primary_key=True)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), primary_key=True)
    min_level: Mapped[int] = mapped_column(Integer, default=1)
    weight: Mapped[int] = mapped_column(Integer, default=3)
    required: Mapped[bool] = mapped_column(default=False)


class TaRequisitionKeyword(Base):
    __tablename__ = "ta_requisition_keyword"
    __table_args__ = (
        CheckConstraint("weight BETWEEN 1 AND 5", name="req_keyword_weight"),
        UniqueConstraint("requisition_id", "term", name="uq_ta_requisition_keyword_term"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    requisition_id: Mapped[int] = mapped_column(ForeignKey("ta_requisition.id"), index=True)
    term: Mapped[str] = mapped_column(String(60))
    weight: Mapped[int] = mapped_column(Integer, default=2)


class TaCandidate(Base):
    """A person outside the company. Not a user account: candidates never sign in."""

    __tablename__ = "ta_candidate"
    __table_args__ = (
        CheckConstraint(
            "source IN ('referral','job_board','agency','internal','other')",
            name="candidate_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    display_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    source: Mapped[str] = mapped_column(String(12), default="other")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # HR lists candidates past this date and erases them (FR-ATS-009). Cleared on erasure.
    retain_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Set when HR erased the personal data. The row stays so pipeline counts and hire
    # statistics keep their numbers; name and e-mail hold placeholders from then on.
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaApplication(Base):
    __tablename__ = "ta_application"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('applied','screening','interview','offer','hired','rejected','withdrawn')",
            name="application_stage",
        ),
        # Internal mobility (WP-2e): exactly one of candidate_id and employee_id is set.
        CheckConstraint(
            "(candidate_id IS NULL) <> (employee_id IS NULL)", name="application_applicant"
        ),
        CheckConstraint("length(cv_text) <= 20000", name="application_cv_length"),
        UniqueConstraint("candidate_id", "requisition_id", name="uq_ta_application_candidate"),
        UniqueConstraint("employee_id", "requisition_id", name="uq_ta_application_employee"),
        UniqueConstraint("created_by_user_id", "idempotency_key", name="uq_ta_application_idem"),
        Index("ix_ta_application_requisition_stage", "requisition_id", "stage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_candidate.id"), nullable=True, index=True
    )
    employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requisition_id: Mapped[int] = mapped_column(ForeignKey("ta_requisition.id"))
    stage: Mapped[str] = mapped_column(String(12), default="applied")
    cv_text: Mapped[str] = mapped_column(Text, default="")
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaApplicationCv(Base):
    """The CV file of one application (.txt or text-based .pdf, at most 2 MB).

    The extracted text goes to ``ta_application.cv_text``, where HR can correct it and the
    screening reads it. A new upload replaces this row. Candidate erasure deletes it.
    """

    __tablename__ = "ta_application_cv"
    __table_args__ = (
        CheckConstraint(
            "content_type IN ('text/plain','application/pdf')", name="application_cv_type"
        ),
        CheckConstraint("size_bytes BETWEEN 1 AND 2097152", name="application_cv_size"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), unique=True)
    filename: Mapped[str] = mapped_column(String(100))
    content_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_truncated: Mapped[bool] = mapped_column(default=False)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by_user_id: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaApplicationEvent(Base):
    """Append-only stage history."""

    __tablename__ = "ta_application_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), index=True)
    from_stage: Mapped[str | None] = mapped_column(String(12), nullable=True)
    to_stage: Mapped[str] = mapped_column(String(12))
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaScreeningResult(Base):
    """One scoring run. History is kept so an old score stays explainable."""

    __tablename__ = "ta_screening_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), index=True)
    score: Mapped[float] = mapped_column(Float)
    explanation: Mapped[dict[str, Any]] = mapped_column(JSON)
    rules_version: Mapped[str] = mapped_column(String(20))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaInterview(Base):
    __tablename__ = "ta_interview"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('screening_call','technical','panel','culture')", name="interview_kind"
        ),
        CheckConstraint("status IN ('scheduled','completed','cancelled')", name="interview_status"),
        CheckConstraint("duration_min BETWEEN 15 AND 240", name="interview_duration"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_min: Mapped[int] = mapped_column(Integer, default=45)
    status: Mapped[str] = mapped_column(String(10), default="scheduled")
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TaInterviewPanelist(Base):
    __tablename__ = "ta_interview_panelist"

    interview_id: Mapped[int] = mapped_column(ForeignKey("ta_interview.id"), primary_key=True)
    # Logical reference to hr_employee.id (no cross-module FK).
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)


class TaInterviewFeedback(Base):
    __tablename__ = "ta_interview_feedback"
    __table_args__ = (
        UniqueConstraint("interview_id", "panelist_employee_id", name="uq_ta_feedback_panelist"),
        CheckConstraint(
            "recommendation IN ('strong_yes','yes','no','strong_no')",
            name="feedback_recommendation",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("ta_interview.id"), index=True)
    panelist_employee_id: Mapped[int] = mapped_column(Integer)
    ratings: Mapped[dict[str, int]] = mapped_column(JSON)
    recommendation: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaHireDecision(Base):
    __tablename__ = "ta_hire_decision"
    __table_args__ = (CheckConstraint("outcome IN ('hire','reject')", name="decision_outcome"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), unique=True)
    outcome: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(String(1000))
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    decided_by_user_id: Mapped[int] = mapped_column(Integer)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
