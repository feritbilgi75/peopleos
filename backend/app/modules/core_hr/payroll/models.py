"""Payroll, benefits and bank tables (prefix ``hr_``). Every row is fictional demo data.

Money columns are ``Numeric(12, 2)`` and map to ``Decimal``; floats are never used.
Bank values are confidential: the full IBAN never leaves the service layer.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

Money = Numeric(12, 2)
Rate = Numeric(5, 2)


class HrPayChange(Base):
    """Pay history. The latest effective row is copied into ``hr_compensation``."""

    __tablename__ = "hr_pay_change"
    __table_args__ = (CheckConstraint("annual_base > 0", name="positive_base"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    annual_base: Mapped[Decimal] = mapped_column(Money)
    pay_grade: Mapped[str] = mapped_column(String(8))
    bonus_target_pct: Mapped[Decimal] = mapped_column(Rate)
    reason: Mapped[str] = mapped_column(String(200))
    recorded_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrBonus(Base):
    __tablename__ = "hr_bonus"
    __table_args__ = (CheckConstraint("amount > 0", name="positive_amount"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    period: Mapped[str] = mapped_column(String(7), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    reason: Mapped[str] = mapped_column(String(200))
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when a run uses the bonus; an approved run locks it.
    payroll_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("hr_payroll_run.id"), nullable=True
    )


class HrDeduction(Base):
    __tablename__ = "hr_deduction"
    __table_args__ = (CheckConstraint("monthly_amount > 0", name="positive_amount"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # advance | garnishment | union_fee | other
    monthly_amount: Mapped[Decimal] = mapped_column(Money)
    start_period: Mapped[str] = mapped_column(String(7))
    end_period: Mapped[str | None] = mapped_column(String(7), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class HrBenefitPlan(Base):
    __tablename__ = "hr_benefit_plan"
    __table_args__ = (
        CheckConstraint("monthly_value >= 0 AND employer_cost >= 0", name="non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))  # meal | transport | health | pension
    monthly_value: Mapped[Decimal] = mapped_column(Money)
    employer_cost: Mapped[Decimal] = mapped_column(Money)
    taxable: Mapped[bool] = mapped_column(Boolean)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class HrBenefitEnrollment(Base):
    __tablename__ = "hr_benefit_enrollment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("hr_benefit_plan.id"), index=True)
    start_period: Mapped[str] = mapped_column(String(7))
    end_period: Mapped[str | None] = mapped_column(String(7), nullable=True)


class HrBankAccount(Base):
    """The account payroll pays into. Changed only through an approved ``hr_bank_change``."""

    __tablename__ = "hr_bank_account"

    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), primary_key=True)
    iban: Mapped[str] = mapped_column(String(34))
    holder_name: Mapped[str] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrBankChange(Base):
    __tablename__ = "hr_bank_change"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    iban: Mapped[str] = mapped_column(String(34))
    holder_name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(16), index=True)  # pending | approved | rejected
    requested_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)


class HrPayrollRun(Base):
    __tablename__ = "hr_payroll_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Unique period: a second run for the same month is impossible, even under a race.
    period: Mapped[str] = mapped_column(String(7), unique=True)
    status: Mapped[str] = mapped_column(String(16))  # draft | calculated | approved
    # Bumped by every calculation; approval must name the version it reviewed.
    version: Mapped[int] = mapped_column(Integer, default=0)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    calculated_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    employee_count: Mapped[int] = mapped_column(Integer, default=0)
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    total_employer_cost: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))


class HrPayslip(Base):
    __tablename__ = "hr_payslip"
    __table_args__ = (
        UniqueConstraint("run_id", "employee_id", name="uq_hr_payslip_run_employee"),
        CheckConstraint("net >= 0", name="non_negative_net"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("hr_payroll_run.id"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    department_id: Mapped[int] = mapped_column(Integer)
    gross: Mapped[Decimal] = mapped_column(Money)
    ssi_base: Mapped[Decimal] = mapped_column(Money)
    taxable_base: Mapped[Decimal] = mapped_column(Money)
    employee_ssi: Mapped[Decimal] = mapped_column(Money)
    employee_unemployment: Mapped[Decimal] = mapped_column(Money)
    income_tax: Mapped[Decimal] = mapped_column(Money)
    stamp_tax: Mapped[Decimal] = mapped_column(Money)
    other_deductions: Mapped[Decimal] = mapped_column(Money)
    net: Mapped[Decimal] = mapped_column(Money)
    employer_ssi: Mapped[Decimal] = mapped_column(Money)
    employer_unemployment: Mapped[Decimal] = mapped_column(Money)
    employer_cost: Mapped[Decimal] = mapped_column(Money)
    bank_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)


class HrOvertimePaidWeek(Base):
    """Which run paid the overtime of an employee's ISO week (FR-PAY-009).

    A calculation replaces the rows of its own run, so a draft run that is calculated again
    gives the same rows. An approved run cannot be calculated again, so its rows stay. The
    unique key is the guard against paying a week twice: a second run cannot claim it.
    """

    __tablename__ = "hr_overtime_paid_week"
    __table_args__ = (
        UniqueConstraint("employee_id", "week_start", name="uq_hr_overtime_paid_week"),
        CheckConstraint("overtime_minutes > 0", name="positive_minutes"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"))
    week_start: Mapped[date] = mapped_column(Date)  # Monday of the ISO week
    iso_year: Mapped[int] = mapped_column(Integer)
    iso_week: Mapped[int] = mapped_column(Integer)
    run_id: Mapped[int] = mapped_column(ForeignKey("hr_payroll_run.id"), index=True)
    overtime_minutes: Mapped[int] = mapped_column(Integer)
    # True when the week belongs to an earlier, already approved period.
    brought_forward: Mapped[bool] = mapped_column(Boolean, default=False)


class HrPayslipLine(Base):
    __tablename__ = "hr_payslip_line"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payslip_id: Mapped[int] = mapped_column(ForeignKey("hr_payslip.id"), index=True)
    code: Mapped[str] = mapped_column(String(24))
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12))  # earning | deduction | employer
    amount: Mapped[Decimal] = mapped_column(Money)
