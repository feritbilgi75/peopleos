"""Module 3 persistence (prefix ``pa_``). All eight tables live here.

Foreign keys exist only between ``pa_`` tables. ``employee_id``, ``department_id``,
``skill_key`` and user ids are plain values (ADR-004, MODULE3_PLAN.md section 5).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class PaMetricSnapshot(Base):
    """Frozen month-end value of one indicator. ``department_id`` NULL means the company."""

    __tablename__ = "pa_metric_snapshot"
    __table_args__ = (
        UniqueConstraint("month", "department_id", "metric_key", name="uq_pa_metric_snapshot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month: Mapped[date] = mapped_column(Date)  # first day of the month
    department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metric_key: Mapped[str] = mapped_column(String(40))
    value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    n: Mapped[int] = mapped_column(Integer)
    suppressed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PaForecastRun(Base):
    __tablename__ = "pa_forecast_run"
    __table_args__ = (
        # One run per content (FR-FORECAST-009). NULL for runs saved before the column existed.
        UniqueConstraint("content_hash", name="uq_pa_forecast_run_content"),
        UniqueConstraint("created_by_user_id", "idempotency_key", name="uq_pa_forecast_run_idem"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    target: Mapped[str] = mapped_column(String(24))
    department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    method: Mapped[str] = mapped_column(String(24))
    params: Mapped[dict[str, Any]] = mapped_column(JSON)
    horizon: Mapped[int] = mapped_column(Integer)
    mape: Mapped[dict[str, Any]] = mapped_column(JSON)
    points: Mapped[list[Any]] = mapped_column(JSON)
    data_label: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class PaModelRun(Base):
    """One trained attrition model. At most one row has status ``active``."""

    __tablename__ = "pa_model_run"
    __table_args__ = (
        Index(
            "uq_pa_model_run_one_active",
            "status",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))  # candidate | active | retired
    algorithm: Mapped[str] = mapped_column(String(32))
    seed: Mapped[int] = mapped_column(Integer)
    features: Mapped[list[str]] = mapped_column(JSON)
    means: Mapped[list[float]] = mapped_column(JSON)
    stds: Mapped[list[float]] = mapped_column(JSON)
    coefficients: Mapped[list[float]] = mapped_column(JSON)
    intercept: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON)
    n_train: Mapped[int] = mapped_column(Integer)
    n_test: Mapped[int] = mapped_column(Integer)
    data_label: Mapped[str] = mapped_column(String(16))
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    trained_by_user_id: Mapped[int] = mapped_column(Integer)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaRiskScore(Base):
    __tablename__ = "pa_risk_score"

    model_run_id: Mapped[int] = mapped_column(ForeignKey("pa_model_run.id"), primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    probability: Mapped[float] = mapped_column(Float)
    band: Mapped[str] = mapped_column(String(8))
    contributions: Mapped[list[Any]] = mapped_column(JSON)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaRiskReview(Base):
    __tablename__ = "pa_risk_review"
    __table_args__ = (Index("ix_pa_risk_review_employee_created", "employee_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_run_id: Mapped[int] = mapped_column(ForeignKey("pa_model_run.id"))
    employee_id: Mapped[int] = mapped_column(Integer)
    reviewer_user_id: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaScenario(Base):
    __tablename__ = "pa_scenario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    levers: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    as_of: Mapped[date] = mapped_column(Date)
    owner_user_id: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaSkillTarget(Base):
    __tablename__ = "pa_skill_target"

    department_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    skill_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    target_level: Mapped[int] = mapped_column(Integer)
    target_share: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by_user_id: Mapped[int] = mapped_column(Integer)


class PaOutputEntry(Base):
    """Work output that HR enters by hand: one measure, one month, one department (or the company).

    ``department_id`` NULL means the whole company. ``measure_key`` is the measure name
    trimmed, with inner spaces collapsed and case folded: "Revenue" and "revenue " are one
    measure. The dashboard divides these values by the month's FTE (output per FTE).
    """

    __tablename__ = "pa_output_entry"
    __table_args__ = (
        UniqueConstraint("month", "department_id", "measure_key", name="uq_pa_output_entry"),
        # SQL treats NULLs as distinct, so company-wide rows need their own unique index.
        Index(
            "uq_pa_output_entry_company",
            "month",
            "measure_key",
            unique=True,
            sqlite_where=text("department_id IS NULL"),
            postgresql_where=text("department_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month: Mapped[date] = mapped_column(Date, index=True)  # first day of the month
    department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    measure_key: Mapped[str] = mapped_column(String(60))
    measure_name: Mapped[str] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(24))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
