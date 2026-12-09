"""Module 2 career and succession: ORM models (infrastructure); own table prefix only.

M2-0 (WP-2.0) owns the four career path tables because learning (gaps) and career
both read them. WP-2e adds nomination and succession tables below this block.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaCareerPath(Base):
    __tablename__ = "ta_career_path"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class TaCareerStep(Base):
    __tablename__ = "ta_career_step"
    __table_args__ = (
        UniqueConstraint("path_key", "position", name="uq_ta_career_step_path_position"),
        CheckConstraint("position >= 1", name="position_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path_key: Mapped[str] = mapped_column(ForeignKey("ta_career_path.key"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")


class TaCareerStepSkill(Base):
    __tablename__ = "ta_career_step_skill"
    __table_args__ = (
        CheckConstraint("required_level BETWEEN 1 AND 5", name="required_level_range"),
        CheckConstraint("weight BETWEEN 1 AND 5", name="weight_range"),
    )

    step_id: Mapped[int] = mapped_column(ForeignKey("ta_career_step.id"), primary_key=True)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), primary_key=True)
    required_level: Mapped[int] = mapped_column(Integer)
    weight: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class TaCareerTarget(Base):
    __tablename__ = "ta_career_target"

    # Logical reference to hr_employee.id (no cross-module FK, ADR-004). One target each.
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("ta_career_step.id"), index=True)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --- WP-2e tables (migration m2_career) --------------------------------------------------
# Employees, departments, positions and users are plain integers (no cross-module key).


class TaCriticalPosition(Base):
    """A position HR marked as critical. Only these get a succession plan."""

    __tablename__ = "ta_critical_position"

    position_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Copied when the position is marked, so the CareerFacts port needs no Module 1 call.
    department_id: Mapped[int] = mapped_column(Integer, index=True)
    reason: Mapped[str] = mapped_column(String(300))
    marked_by_user_id: Mapped[int] = mapped_column(Integer)
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaPotentialNomination(Base):
    """A person put forward as high potential. The flag counts only once HR confirms it."""

    __tablename__ = "ta_potential_nomination"
    __table_args__ = (
        CheckConstraint(
            "status IN ('nominated','confirmed','declined','withdrawn')",
            name="nomination_status",
        ),
        # One open nomination (waiting or confirmed) per person.
        Index(
            "uq_ta_potential_open",
            "employee_id",
            unique=True,
            sqlite_where=text("status IN ('nominated','confirmed')"),
            postgresql_where=text("status IN ('nominated','confirmed')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    cycle_id: Mapped[int | None] = mapped_column(ForeignKey("ta_review_cycle.id"), nullable=True)
    # The three rule results at nomination time: values and met flags, no names.
    rule_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    rule_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="nominated")
    nominated_by_user_id: Mapped[int] = mapped_column(Integer)
    nominated_by_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(500))
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaSuccessionPlan(Base):
    __tablename__ = "ta_succession_plan"
    __table_args__ = (CheckConstraint("risk_of_loss IN ('low','medium','high')", name="plan_risk"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position_id: Mapped[int] = mapped_column(Integer, unique=True)
    incumbent_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_step_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_career_step.id"), nullable=True
    )
    risk_of_loss: Mapped[str] = mapped_column(String(6), default="medium")
    owner_user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaSuccessor(Base):
    __tablename__ = "ta_successor"
    __table_args__ = (
        CheckConstraint(
            "readiness IN ('ready_now','one_to_two_years','later')", name="successor_readiness"
        ),
        CheckConstraint("rank BETWEEN 1 AND 5", name="successor_rank"),
        UniqueConstraint("plan_id", "rank", name="uq_ta_successor_rank"),
    )

    plan_id: Mapped[int] = mapped_column(ForeignKey("ta_succession_plan.id"), primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    readiness: Mapped[str] = mapped_column(String(16))
    rank: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")


class TaInternalApplication(Base):
    """What career knows about an internal application when it is made (a snapshot)."""

    __tablename__ = "ta_internal_application"

    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    from_department_id: Mapped[int] = mapped_column(Integer)
    from_job_title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaInternalMove(Base):
    """Ledger of internal hires HR applied to the Module 1 employee record.

    The primary key makes each hire apply once: a second request finds the row and changes
    nothing. ``change_types`` lists the job-history types Module 1 wrote (comma separated).
    """

    __tablename__ = "ta_internal_move"

    application_id: Mapped[int] = mapped_column(ForeignKey("ta_application.id"), primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    effective_date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))  # promotion | lateral
    change_types: Mapped[str] = mapped_column(String(80), default="")
    applied_by_user_id: Mapped[int] = mapped_column(Integer)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaInternalNotice(Base):
    """Ledger of stage changes already handled by the internal mobility scan.

    The primary key makes each stage change count once, even with several workers.
    """

    __tablename__ = "ta_internal_notice"

    application_event_id: Mapped[int] = mapped_column(
        ForeignKey("ta_application_event.id"), primary_key=True
    )
    handled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
