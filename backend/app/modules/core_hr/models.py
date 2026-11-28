"""SYNTHETIC Core HR tables (prefix ``hr_``). Every row is fictional demo data."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class HrDepartment(Base):
    __tablename__ = "hr_department"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    head_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Module 1 (MODULE1_PLAN.md section 5, m1_core_columns): department tree, null = top level.
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("hr_department.id"), nullable=True)


class HrEmployee(Base):
    __tablename__ = "hr_employee"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_number: Mapped[str] = mapped_column(String(16), unique=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80), index=True)
    work_email: Mapped[str] = mapped_column(String(254), unique=True)
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("hr_department.id"), index=True)
    manager_id: Mapped[int | None] = mapped_column(
        ForeignKey("hr_employee.id"), nullable=True, index=True
    )
    location: Mapped[str] = mapped_column(String(80))
    hire_date: Mapped[date] = mapped_column(Date)
    employment_type: Mapped[str] = mapped_column(String(24))
    birth_date: Mapped[date] = mapped_column(Date)
    phone: Mapped[str] = mapped_column(String(32))
    home_city: Mapped[str] = mapped_column(String(80))
    # Module 1 (MODULE1_PLAN.md section 5, m1_core_columns). All new columns are nullable or
    # have a server default so existing rows and Module 4 reads are unchanged.
    status: Mapped[str] = mapped_column(
        String(16), server_default="active", default="active", index=True
    )
    termination_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    termination_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # FK to hr_position (org/models.py) is created by the m1_org migration.
    position_id: Mapped[int | None] = mapped_column(
        ForeignKey("hr_position.id"), nullable=True, index=True
    )
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)


class HrCompensation(Base):
    __tablename__ = "hr_compensation"
    __table_args__ = (CheckConstraint("annual_base > 0", name="positive_base"),)

    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3))
    annual_base: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    bonus_target_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    pay_grade: Mapped[str] = mapped_column(String(8))
    effective_from: Mapped[date] = mapped_column(Date)


class HrLeaveBalance(Base):
    __tablename__ = "hr_leave_balance"
    __table_args__ = (
        UniqueConstraint("employee_id", "leave_type", "year", name="uq_hr_leave_balance_key"),
        CheckConstraint("used_days >= 0 AND used_days <= entitled_days", name="used_in_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    leave_type: Mapped[str] = mapped_column(String(24))
    year: Mapped[int] = mapped_column(Integer)
    entitled_days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    used_days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
