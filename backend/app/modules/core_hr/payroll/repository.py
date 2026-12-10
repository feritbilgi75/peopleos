"""Payroll repository (infrastructure): all SQL for the payroll slice.

Sums of money are taken in Python with ``Decimal``. SQLite has no exact decimal type,
so SQL ``SUM`` could drift by a fraction of a cent.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, insert, or_, select, update
from sqlalchemy.orm import Session

from app.modules.core_hr.attendance.models import HrAbsence, HrTimesheet
from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee
from app.modules.core_hr.payroll.models import (
    HrBankAccount,
    HrBankChange,
    HrBenefitEnrollment,
    HrBenefitPlan,
    HrBonus,
    HrDeduction,
    HrOvertimePaidWeek,
    HrPayChange,
    HrPayrollRun,
    HrPayslip,
    HrPayslipLine,
)


class PayrollRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def flush(self) -> None:
        self.db.flush()

    def add(self, obj: Any) -> None:
        self.db.add(obj)
        self.db.flush()

    # --- employees ---------------------------------------------------------

    def employee(self, employee_id: int) -> HrEmployee | None:
        return self.db.get(HrEmployee, employee_id)

    def employees(self, ids: Iterable[int]) -> dict[int, HrEmployee]:
        ids = list(set(ids))
        if not ids:
            return {}
        rows = self.db.execute(select(HrEmployee).where(HrEmployee.id.in_(ids))).scalars()
        return {e.id: e for e in rows}

    def department_names(self) -> dict[int, str]:
        return dict(self.db.execute(select(HrDepartment.id, HrDepartment.name)).all())

    def all_employees(self) -> Sequence[HrEmployee]:
        return self.db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars().all()

    # --- pay history -------------------------------------------------------

    def pay_changes(self, employee_id: int) -> Sequence[HrPayChange]:
        return (
            self.db.execute(
                select(HrPayChange)
                .where(HrPayChange.employee_id == employee_id)
                .order_by(HrPayChange.effective_from.desc(), HrPayChange.id.desc())
            )
            .scalars()
            .all()
        )

    def all_pay_changes(self) -> dict[int, list[HrPayChange]]:
        """Every pay row, oldest first, keyed by employee."""
        out: dict[int, list[HrPayChange]] = defaultdict(list)
        rows = self.db.execute(
            select(HrPayChange).order_by(HrPayChange.effective_from, HrPayChange.id)
        ).scalars()
        for r in rows:
            out[r.employee_id].append(r)
        return out

    def compensation(self, employee_id: int) -> HrCompensation | None:
        return self.db.get(HrCompensation, employee_id)

    def compensations(self) -> dict[int, HrCompensation]:
        return {c.employee_id: c for c in self.db.execute(select(HrCompensation)).scalars()}

    # --- bonuses and deductions -------------------------------------------

    def bonuses_of(self, employee_id: int) -> Sequence[HrBonus]:
        return (
            self.db.execute(
                select(HrBonus)
                .where(HrBonus.employee_id == employee_id)
                .order_by(HrBonus.period.desc(), HrBonus.id.desc())
            )
            .scalars()
            .all()
        )

    def bonuses_for_period(self, period: str) -> Sequence[HrBonus]:
        return (
            self.db.execute(select(HrBonus).where(HrBonus.period == period).order_by(HrBonus.id))
            .scalars()
            .all()
        )

    def bonus(self, bonus_id: int) -> HrBonus | None:
        return self.db.get(HrBonus, bonus_id)

    def duplicate_bonus(
        self, employee_id: int, period: str, amount: Decimal, reason: str
    ) -> HrBonus | None:
        return self.db.execute(
            select(HrBonus)
            .where(
                HrBonus.employee_id == employee_id,
                HrBonus.period == period,
                HrBonus.amount == amount,
                HrBonus.reason == reason,
            )
            .limit(1)
        ).scalar_one_or_none()

    def delete_bonus(self, bonus: HrBonus) -> None:
        self.db.delete(bonus)
        self.db.flush()

    def link_bonuses(self, period: str, run_id: int | None) -> None:
        self.db.execute(
            update(HrBonus).where(HrBonus.period == period).values(payroll_run_id=run_id)
        )

    def deductions_of(self, employee_id: int) -> Sequence[HrDeduction]:
        return (
            self.db.execute(
                select(HrDeduction)
                .where(HrDeduction.employee_id == employee_id)
                .order_by(HrDeduction.start_period.desc(), HrDeduction.id.desc())
            )
            .scalars()
            .all()
        )

    def deduction(self, deduction_id: int) -> HrDeduction | None:
        return self.db.get(HrDeduction, deduction_id)

    def duplicate_deduction(
        self,
        employee_id: int,
        kind: str,
        monthly_amount: Decimal,
        start_period: str,
        end_period: str | None,
    ) -> HrDeduction | None:
        return self.db.execute(
            select(HrDeduction)
            .where(
                HrDeduction.employee_id == employee_id,
                HrDeduction.kind == kind,
                HrDeduction.monthly_amount == monthly_amount,
                HrDeduction.start_period == start_period,
                HrDeduction.end_period.is_(None)
                if end_period is None
                else HrDeduction.end_period == end_period,
            )
            .limit(1)
        ).scalar_one_or_none()

    def delete_deduction(self, deduction: HrDeduction) -> None:
        self.db.delete(deduction)
        self.db.flush()

    def deductions_active(self, period: str) -> Sequence[HrDeduction]:
        return (
            self.db.execute(
                select(HrDeduction)
                .where(
                    HrDeduction.start_period <= period,
                    (HrDeduction.end_period.is_(None)) | (HrDeduction.end_period >= period),
                )
                .order_by(HrDeduction.id)
            )
            .scalars()
            .all()
        )

    # --- time facts (read-only; attendance owns the tables) ----------------

    def approved_overtime_weeks(
        self, weeks: Iterable[tuple[int, int]]
    ) -> list[tuple[int, int, int, int]]:
        """(employee, ISO year, ISO week, overtime minutes) of approved timesheets of the
        given weeks that have overtime, ordered by employee and week."""
        keys = list(weeks)
        if not keys:
            return []
        rows = self.db.execute(
            select(
                HrTimesheet.employee_id,
                HrTimesheet.iso_year,
                HrTimesheet.iso_week,
                HrTimesheet.overtime_minutes,
            )
            .where(
                HrTimesheet.status == "approved",
                HrTimesheet.overtime_minutes > 0,
                or_(*(and_(HrTimesheet.iso_year == y, HrTimesheet.iso_week == w) for y, w in keys)),
            )
            .order_by(HrTimesheet.employee_id, HrTimesheet.iso_year, HrTimesheet.iso_week)
        ).all()
        return [(e, y, w, m) for e, y, w, m in rows]

    def unclaimed_overtime_weeks(self, run_id: int | None) -> list[tuple[int, int, int, int]]:
        """Approved overtime weeks that no run has recorded as paid. Rows of ``run_id`` do
        not count, because that run is about to replace them."""
        claimed = select(HrOvertimePaidWeek.id).where(
            HrOvertimePaidWeek.employee_id == HrTimesheet.employee_id,
            HrOvertimePaidWeek.iso_year == HrTimesheet.iso_year,
            HrOvertimePaidWeek.iso_week == HrTimesheet.iso_week,
        )
        if run_id is not None:
            claimed = claimed.where(HrOvertimePaidWeek.run_id != run_id)
        rows = self.db.execute(
            select(
                HrTimesheet.employee_id,
                HrTimesheet.iso_year,
                HrTimesheet.iso_week,
                HrTimesheet.overtime_minutes,
            )
            .where(
                HrTimesheet.status == "approved",
                HrTimesheet.overtime_minutes > 0,
                ~claimed.exists(),
            )
            .order_by(HrTimesheet.employee_id, HrTimesheet.iso_year, HrTimesheet.iso_week)
        ).all()
        return [(e, y, w, m) for e, y, w, m in rows]

    def replace_paid_weeks(self, run_id: int, rows: list[dict[str, Any]]) -> None:
        """The overtime weeks a run pays. A recalculation replaces the run's own rows; the
        unique (employee, week) key refuses a week that another run already paid."""
        self.db.execute(delete(HrOvertimePaidWeek).where(HrOvertimePaidWeek.run_id == run_id))
        if rows:
            self.db.execute(insert(HrOvertimePaidWeek), [{**r, "run_id": run_id} for r in rows])

    def paid_weeks_of_run(self, run_id: int) -> Sequence[HrOvertimePaidWeek]:
        return (
            self.db.execute(
                select(HrOvertimePaidWeek)
                .where(HrOvertimePaidWeek.run_id == run_id)
                .order_by(HrOvertimePaidWeek.employee_id, HrOvertimePaidWeek.week_start)
            )
            .scalars()
            .all()
        )

    def unpaid_absences(self, start: date, end: date) -> dict[int, list[tuple[date, date]]]:
        """``unpaid`` absence spans per employee that overlap ``[start, end]``."""
        rows = self.db.execute(
            select(HrAbsence.employee_id, HrAbsence.start_date, HrAbsence.end_date)
            .where(
                HrAbsence.kind == "unpaid",
                HrAbsence.start_date <= end,
                HrAbsence.end_date >= start,
            )
            .order_by(HrAbsence.employee_id, HrAbsence.start_date)
        ).all()
        spans: dict[int, list[tuple[date, date]]] = defaultdict(list)
        for employee_id, a_start, a_end in rows:
            spans[employee_id].append((a_start, a_end))
        return dict(spans)

    # --- benefits ----------------------------------------------------------

    def plans(self) -> Sequence[HrBenefitPlan]:
        return self.db.execute(select(HrBenefitPlan).order_by(HrBenefitPlan.code)).scalars().all()

    def plan(self, plan_id: int) -> HrBenefitPlan | None:
        return self.db.get(HrBenefitPlan, plan_id)

    def plan_by_code(self, code: str) -> HrBenefitPlan | None:
        return self.db.execute(
            select(HrBenefitPlan).where(HrBenefitPlan.code == code)
        ).scalar_one_or_none()

    def enrollment(self, enrollment_id: int) -> HrBenefitEnrollment | None:
        return self.db.get(HrBenefitEnrollment, enrollment_id)

    def enrollments_of(
        self, employee_id: int
    ) -> Sequence[tuple[HrBenefitEnrollment, HrBenefitPlan]]:
        return self.db.execute(
            select(HrBenefitEnrollment, HrBenefitPlan)
            .join(HrBenefitPlan, HrBenefitPlan.id == HrBenefitEnrollment.plan_id)
            .where(HrBenefitEnrollment.employee_id == employee_id)
            .order_by(HrBenefitEnrollment.start_period.desc(), HrBenefitEnrollment.id)
        ).all()

    def open_enrollment(self, employee_id: int, plan_id: int) -> HrBenefitEnrollment | None:
        return self.db.execute(
            select(HrBenefitEnrollment).where(
                HrBenefitEnrollment.employee_id == employee_id,
                HrBenefitEnrollment.plan_id == plan_id,
                HrBenefitEnrollment.end_period.is_(None),
            )
        ).scalar_one_or_none()

    def enrollments_active(
        self, period: str
    ) -> Sequence[tuple[HrBenefitEnrollment, HrBenefitPlan]]:
        return self.db.execute(
            select(HrBenefitEnrollment, HrBenefitPlan)
            .join(HrBenefitPlan, HrBenefitPlan.id == HrBenefitEnrollment.plan_id)
            .where(
                HrBenefitPlan.active.is_(True),
                HrBenefitEnrollment.start_period <= period,
                (HrBenefitEnrollment.end_period.is_(None))
                | (HrBenefitEnrollment.end_period >= period),
            )
            .order_by(HrBenefitEnrollment.id)
        ).all()

    # --- runs --------------------------------------------------------------

    def runs(self) -> Sequence[HrPayrollRun]:
        return (
            self.db.execute(select(HrPayrollRun).order_by(HrPayrollRun.period.desc()))
            .scalars()
            .all()
        )

    def run(self, run_id: int, *, lock: bool = False) -> HrPayrollRun | None:
        q = select(HrPayrollRun).where(HrPayrollRun.id == run_id)
        if lock:
            q = q.with_for_update()
        return self.db.execute(q).scalar_one_or_none()

    def run_by_period(self, period: str) -> HrPayrollRun | None:
        return self.db.execute(
            select(HrPayrollRun).where(HrPayrollRun.period == period)
        ).scalar_one_or_none()

    def approved_periods(self) -> set[str]:
        return set(
            self.db.execute(
                select(HrPayrollRun.period).where(HrPayrollRun.status == "approved")
            ).scalars()
        )

    def approved_period_from(self, first_period: str, last_period: str | None = None) -> bool:
        """Is any run approved with ``first_period <= period <= last_period`` (open end)?"""
        q = select(HrPayrollRun.id).where(
            HrPayrollRun.status == "approved", HrPayrollRun.period >= first_period
        )
        if last_period is not None:
            q = q.where(HrPayrollRun.period <= last_period)
        return self.db.execute(q.limit(1)).first() is not None

    def runs_of_year(self, year: int) -> Sequence[HrPayrollRun]:
        return (
            self.db.execute(
                select(HrPayrollRun)
                .where(HrPayrollRun.period.like(f"{year:04d}-%"))
                .order_by(HrPayrollRun.period)
            )
            .scalars()
            .all()
        )

    def cumulative_tax_base(self, year: int, before_period: str) -> dict[int, Decimal]:
        """Taxable base per employee from approved runs earlier in the same year."""
        rows = self.db.execute(
            select(HrPayslip.employee_id, HrPayslip.taxable_base)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(
                HrPayrollRun.status == "approved",
                HrPayrollRun.period.like(f"{year:04d}-%"),
                HrPayrollRun.period < before_period,
            )
        )
        out: dict[int, Decimal] = defaultdict(Decimal)
        for emp, base in rows:
            out[emp] += Decimal(base)
        return out

    def bank_last4(self) -> dict[int, str]:
        rows = self.db.execute(select(HrBankAccount.employee_id, HrBankAccount.iban))
        return {emp: iban[-4:] for emp, iban in rows}

    def replace_payslips(
        self, run_id: int, slips: list[dict[str, Any]], lines: list[list[dict[str, Any]]]
    ) -> None:
        """Delete the run's payslips and bulk insert the new ones with their lines."""
        old = select(HrPayslip.id).where(HrPayslip.run_id == run_id).scalar_subquery()
        self.db.execute(delete(HrPayslipLine).where(HrPayslipLine.payslip_id.in_(old)))
        self.db.execute(delete(HrPayslip).where(HrPayslip.run_id == run_id))
        if not slips:
            return
        ids = (
            self.db.execute(
                insert(HrPayslip).returning(HrPayslip.id, sort_by_parameter_order=True), slips
            )
            .scalars()
            .all()
        )
        flat = [
            {**line, "payslip_id": pid}
            for pid, group in zip(ids, lines, strict=True)
            for line in group
        ]
        if flat:
            self.db.execute(insert(HrPayslipLine), flat)

    def payslips_of_run(self, run_id: int) -> Sequence[tuple[HrPayslip, HrEmployee]]:
        return self.db.execute(
            select(HrPayslip, HrEmployee)
            .join(HrEmployee, HrEmployee.id == HrPayslip.employee_id)
            .where(HrPayslip.run_id == run_id)
            .order_by(HrEmployee.last_name, HrEmployee.first_name, HrEmployee.id)
        ).all()

    def payslip(self, payslip_id: int) -> tuple[HrPayslip, HrPayrollRun] | None:
        row = self.db.execute(
            select(HrPayslip, HrPayrollRun)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(HrPayslip.id == payslip_id)
        ).first()
        return (row[0], row[1]) if row else None

    def lines(self, payslip_id: int) -> Sequence[HrPayslipLine]:
        return (
            self.db.execute(
                select(HrPayslipLine)
                .where(HrPayslipLine.payslip_id == payslip_id)
                .order_by(HrPayslipLine.id)
            )
            .scalars()
            .all()
        )

    def approved_payslips_of(self, employee_id: int) -> Sequence[tuple[HrPayslip, HrPayrollRun]]:
        return self.db.execute(
            select(HrPayslip, HrPayrollRun)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(HrPayslip.employee_id == employee_id, HrPayrollRun.status == "approved")
            .order_by(HrPayrollRun.period.desc())
        ).all()

    def approved_payslips_between(
        self, first_period: str, last_period: str
    ) -> Sequence[tuple[HrPayslip, str]]:
        return self.db.execute(
            select(HrPayslip, HrPayrollRun.period)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(
                HrPayrollRun.status == "approved",
                HrPayrollRun.period >= first_period,
                HrPayrollRun.period <= last_period,
            )
        ).all()

    # --- bank --------------------------------------------------------------

    def bank_account(self, employee_id: int) -> HrBankAccount | None:
        return self.db.get(HrBankAccount, employee_id)

    def pending_bank_change(self, employee_id: int) -> HrBankChange | None:
        return self.db.execute(
            select(HrBankChange).where(
                HrBankChange.employee_id == employee_id, HrBankChange.status == "pending"
            )
        ).scalar_one_or_none()

    def bank_change(self, change_id: int, *, lock: bool = False) -> HrBankChange | None:
        q = select(HrBankChange).where(HrBankChange.id == change_id)
        if lock:
            q = q.with_for_update()
        return self.db.execute(q).scalar_one_or_none()

    def bank_changes(self, status: str | None) -> Sequence[tuple[HrBankChange, HrEmployee]]:
        q = select(HrBankChange, HrEmployee).join(
            HrEmployee, HrEmployee.id == HrBankChange.employee_id
        )
        if status:
            q = q.where(HrBankChange.status == status)
        return self.db.execute(q.order_by(HrBankChange.requested_at, HrBankChange.id)).all()


def latest_effective(rows: Sequence[HrPayChange], on: date) -> HrPayChange | None:
    """Rows are oldest first. Returns the last row effective on ``on``."""
    found = None
    for r in rows:
        if r.effective_from <= on:
            found = r
    return found
