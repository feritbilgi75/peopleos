"""Decision support persistence (prefix ``xp_``)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class XpRoleRequirement(Base):
    __tablename__ = "xp_role_requirement"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(300))
    skills: Mapped[list] = mapped_column(JSON)  # [{skill_key, level, weight}]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class XpRecommendation(Base):
    """A proposal for a human to review. Accepting it records a decision; it never
    changes an employee's role, pay or training enrolment by itself (FR-DECISION-004)."""

    __tablename__ = "xp_recommendation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # role_match | development
    subject_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    role_key: Mapped[str] = mapped_column(String(40))
    role_version_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    score: Mapped[float] = mapped_column(Float)
    breakdown: Mapped[list] = mapped_column(JSON)
    courses: Mapped[list] = mapped_column(JSON)
    explanation: Mapped[str] = mapped_column(String(600))
    status: Mapped[str] = mapped_column(String(16), index=True)  # proposed | accepted | dismissed
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class XpStaffingRecommendation(Base):
    """Recruitment shortlist or workforce allocation proposal (FR-DECISION-007/008).

    Its subject is a requisition or a team, not one employee. Accepting it records a decision
    only: no application changes stage and nobody moves team because of it."""

    __tablename__ = "xp_staffing_recommendation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # recruitment | allocation
    subject_ref: Mapped[str] = mapped_column(String(80))  # requisition:12 | department:3:skill:sql
    subject_label: Mapped[str] = mapped_column(String(200))
    # Hiring manager of the requisition: the one non-HR person who may see and review it.
    owner_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    details: Mapped[dict] = mapped_column(JSON)  # ranked applications or allocation option
    reasons: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), index=True)  # proposed | accepted | dismissed
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
