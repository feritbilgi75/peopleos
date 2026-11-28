"""Module 2 performance and goals: ORM models (infrastructure); own table prefix only.

Seven tables (MODULE2_PLAN.md section 3.3). All rows are fictional demo data. Foreign keys
stay inside ``ta_``; employee and user ids are plain integers (no cross-module key).

360 anonymity by design: ``ta_feedback_request`` says who still owes an answer, and
``ta_feedback_response`` holds the answers. The two tables have no key between them. A
response has a random UUID and only a calendar date, and the request keeps no time of
answering, so neither ids nor times line up. The response has no provider column at all.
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
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaReviewCycle(Base):
    __tablename__ = "ta_review_cycle"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','goal_setting','self_review','manager_review',"
            "'calibration','released')",
            name="cycle_status",
        ),
        CheckConstraint("period_end > period_start", name="cycle_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    self_due: Mapped[date] = mapped_column(Date)
    manager_due: Mapped[date] = mapped_column(Date)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaGoal(Base):
    __tablename__ = "ta_goal"
    __table_args__ = (
        CheckConstraint("kind IN ('objective','key_result','kpi')", name="goal_kind"),
        CheckConstraint("owner_kind IN ('company','department','person')", name="goal_owner_kind"),
        CheckConstraint("status IN ('active','done','dropped')", name="goal_status"),
        CheckConstraint("weight > 0", name="goal_weight"),
        Index("ix_ta_goal_owner", "cycle_id", "owner_employee_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("ta_review_cycle.id"), index=True)
    owner_kind: Mapped[str] = mapped_column(String(12))
    # Logical references to hr_employee.id and hr_department.id (no cross-module key, ADR-004).
    owner_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    owner_department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_goal_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_goal.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    baseline: Mapped[float | None] = mapped_column(Float, nullable=True)
    target: Mapped[float | None] = mapped_column(Float, nullable=True)
    current: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(8), default="active")
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaGoalCheckin(Base):
    """Append-only history of measurements. The goal's ``current`` is the latest value."""

    __tablename__ = "ta_goal_checkin"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("ta_goal.id"), index=True)
    value: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaReview(Base):
    __tablename__ = "ta_review"
    __table_args__ = (
        UniqueConstraint("cycle_id", "employee_id", "kind", name="uq_ta_review_person"),
        CheckConstraint("kind IN ('self','manager')", name="review_kind"),
        CheckConstraint("status IN ('draft','submitted')", name="review_status"),
        CheckConstraint("overall IS NULL OR overall BETWEEN 1 AND 5", name="review_overall"),
        CheckConstraint(
            "calibrated_overall IS NULL OR calibrated_overall BETWEEN 1 AND 5",
            name="review_calibrated",
        ),
        CheckConstraint(
            "final_overall IS NULL OR final_overall BETWEEN 1 AND 5", name="review_final"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("ta_review_cycle.id"), index=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    reviewer_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(8))
    ratings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    overall: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Calibration (manager reviews only): HR may change the overall rating once, with a reason.
    calibrated_overall: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calibration_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    calibrated_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calibrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Written once when the cycle is released. A released rating never changes.
    final_overall: Mapped[int | None] = mapped_column(Integer, nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaFeedbackRequest(Base):
    """Who still owes a 360 answer. It keeps no time of answering and no link to the answer."""

    __tablename__ = "ta_feedback_request"
    __table_args__ = (
        UniqueConstraint(
            "cycle_id", "subject_employee_id", "provider_employee_id", name="uq_ta_feedback_ask"
        ),
        CheckConstraint("status IN ('requested','answered')", name="feedback_request_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("ta_review_cycle.id"), index=True)
    subject_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    provider_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="requested")
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_on: Mapped[date] = mapped_column(Date)


class TaFeedbackResponse(Base):
    """One anonymous 360 answer. There is deliberately no provider column and no timestamp."""

    __tablename__ = "ta_feedback_response"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid4
    cycle_id: Mapped[int] = mapped_column(ForeignKey("ta_review_cycle.id"), index=True)
    subject_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    ratings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_on: Mapped[date] = mapped_column(Date)


class TaFeedbackNote(Base):
    """Continuous feedback between colleagues: a note or a recognition."""

    __tablename__ = "ta_feedback_note"
    __table_args__ = (
        CheckConstraint("visibility IN ('private','shared')", name="note_visibility"),
        CheckConstraint("kind IN ('note','recognition')", name="note_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    to_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(12), default="note")
    text: Mapped[str] = mapped_column(String(1000))
    visibility: Mapped[str] = mapped_column(String(8), default="private")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
