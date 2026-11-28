"""Module 1 time, attendance and leave: ORM models (infrastructure); own table prefix only.

Five tables (MODULE1_PLAN.md section 3.3). All rows are fictional demo data.
Foreign keys point to ``hr_`` tables only; user ids are plain integers (no cross-module FK).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class HrTimesheet(Base):
    __tablename__ = "hr_timesheet"
    __table_args__ = (
        UniqueConstraint("employee_id", "iso_year", "iso_week", name="uq_hr_timesheet_week"),
        CheckConstraint(
            "status IN ('draft','submitted','approved','rejected')", name="timesheet_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    iso_year: Mapped[int] = mapped_column(Integer)
    iso_week: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    total_minutes: Mapped[int] = mapped_column(Integer, default=0)
    overtime_minutes: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class HrTimeEntry(Base):
    __tablename__ = "hr_time_entry"
    __table_args__ = (
        CheckConstraint("source IN ('clock','manual')", name="time_entry_source"),
        CheckConstraint("minutes >= 0", name="time_entry_minutes"),
        # At most one open clock entry per employee, enforced by the database too.
        Index(
            "uq_hr_time_entry_open",
            "employee_id",
            unique=True,
            sqlite_where=text("clock_out IS NULL"),
            postgresql_where=text("clock_out IS NULL"),
        ),
        Index("ix_hr_time_entry_employee_date", "employee_id", "work_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"))
    work_date: Mapped[date] = mapped_column(Date)
    clock_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    clock_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(8))
    timesheet_id: Mapped[int | None] = mapped_column(
        ForeignKey("hr_timesheet.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrAbsence(Base):
    __tablename__ = "hr_absence"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="absence_dates"),
        CheckConstraint("days > 0", name="absence_days"),
        Index("ix_hr_absence_employee_start", "employee_id", "start_date"),
        Index("ix_hr_absence_start", "start_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"))
    # sick | unpaid | unexcused (recorded by HR); leave (taken leave, demo history only)
    kind: Mapped[str] = mapped_column(String(12))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recorded_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrLeaveEntry(Base):
    """Append-only ledger behind ``hr_leave_balance``.

    Positive delta grants days (``entitled_days``), negative delta consumes days (``used_days``).
    """

    __tablename__ = "hr_leave_entry"
    __table_args__ = (
        CheckConstraint(
            "source IN ('workflow','absence','adjustment','entitlement')", name="leave_entry_source"
        ),
        Index("ix_hr_leave_entry_key", "employee_id", "year", "leave_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"))
    leave_type: Mapped[str] = mapped_column(String(24))
    year: Mapped[int] = mapped_column(Integer)
    delta_days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    source: Mapped[str] = mapped_column(String(12))
    reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrFlexArrangement(Base):
    __tablename__ = "hr_flex_arrangement"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('remote_days','compressed_week','reduced_hours')", name="flex_kind"
        ),
        CheckConstraint(
            "status IN ('requested','approved','rejected','ended')", name="flex_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    weekdays: Mapped[str] = mapped_column(String(32), default="")  # e.g. "MON,FRI"
    weekly_hours: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="requested")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
