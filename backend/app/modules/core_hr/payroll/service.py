"""Payroll and benefits: application service (no FastAPI imports).

Privacy rule: no pay or bank value goes into an audit detail, a log line or an error
message. Audit details carry field names, counts, periods and ids only.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr import events
from app.modules.core_hr.attendance import domain as time_rules
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.payroll import calc, domain
from app.modules.core_hr.payroll.models import (
    HrBankAccount,
    HrBankChange,
    HrBenefitEnrollment,
    HrBenefitPlan,
    HrBonus,
    HrDeduction,
    HrPayChange,
    HrPayrollRun,
    HrPayslip,
    HrPayslipLine,
)
from app.modules.core_hr.payroll.repository import PayrollRepository, latest_effective
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal

BENEFIT_ENDED = "hr.benefit.ended"


class Unprocessable(AppError):
    status_code = 422
    code = "unprocessable"


@dataclass(frozen=True)
class PayHistory:
    changes: list[HrPayChange]
    bonuses: list[HrBonus]
    deductions: list[HrDeduction]


@dataclass(frozen=True)
class PayslipRow:
    payslip: HrPayslip
    employee: HrEmployee
    department_name: str


@dataclass(frozen=True)
class PayslipDetail:
    payslip: HrPayslip
    run: HrPayrollRun
    employee: HrEmployee
    lines: list[HrPayslipLine]


@dataclass(frozen=True)
class OvertimeNotPaid:
    """An approved overtime week that the run does not pay, with the reason."""

    employee: HrEmployee
    week_start: date
    reason: str  # domain.TOO_OLD


@dataclass(frozen=True)
class BankChangeRow:
    change: HrBankChange
    employee: HrEmployee


def _period(value: str) -> str:
    try:
        domain.parse_period(value)
    except domain.InvalidPeriod:
        raise Unprocessable("Period must use the YYYY-MM format.", code="invalid_period") from None
    return value


class PayrollService:
    def __init__(
        self, repo: PayrollRepository, audit: AuditService, clock: Clock, meta: RequestMeta
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._clock = clock
        self._meta = meta

    # --- audit helpers -----------------------------------------------------

    def _record(self, p: Principal, event: str, target: str, details: dict[str, Any]) -> None:
        self._audit.record(
            event,
            AuditOutcome.SUCCESS,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details=details,
        )

    def _deny(self, p: Principal, target: str, reason: str) -> AccessDeniedAudited:
        self._audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details={"reason": reason},
        )
        return AccessDeniedAudited("You do not have access to this resource.")

    def _sensitive_read(self, p: Principal, target: str) -> None:
        self._audit.record(
            AuditEventType.SENSITIVE_READ,
            AuditOutcome.SUCCESS,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
        )

    def _employee(self, employee_id: int) -> HrEmployee:
        emp = self._repo.employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        return emp

    def _not_self(self, p: Principal, employee_id: int, target: str) -> None:
        if domain.is_self(p, employee_id):
            raise self._deny(p, target, "self_change")

    def _period_open(self, period: str) -> None:
        run = self._repo.run_by_period(period)
        if run is not None and run.status == domain.APPROVED:
            raise Conflict(
                "The payroll run for this period is approved and locked.", code="run_locked"
            )

    # --- pay history -------------------------------------------------------

    def pay_history(self, p: Principal, employee_id: int) -> PayHistory:
        self._employee(employee_id)
        target = f"employee:{employee_id}:pay"
        if not domain.can_read_pay_record(p, employee_id):
            raise self._deny(p, target, "not_self_or_hr")
        if not domain.is_self(p, employee_id):
            self._sensitive_read(p, target)
        return PayHistory(
            list(self._repo.pay_changes(employee_id)),
            list(self._repo.bonuses_of(employee_id)),
            list(self._repo.deductions_of(employee_id)),
        )

    def change_pay(
        self,
        p: Principal,
        employee_id: int,
        *,
        effective_from: date,
        annual_base: Decimal,
        pay_grade: str,
        bonus_target_pct: Decimal,
        reason: str,
    ) -> HrPayChange:
        emp = self._employee(employee_id)
        self._not_self(p, employee_id, f"employee:{employee_id}:pay")
        if effective_from < emp.hire_date:
            raise Unprocessable("The change cannot start before the hire date.", code="before_hire")
        # A change that starts in, or before, an approved period would make the pay history
        # disagree with payslips that are already locked.
        if self._repo.approved_period_from(domain.period_of(effective_from)):
            raise Conflict(
                "The change reaches a period whose payroll run is approved and locked.",
                code="period_locked",
            )
        row = HrPayChange(
            employee_id=employee_id,
            effective_from=effective_from,
            annual_base=annual_base,
            pay_grade=pay_grade,
            bonus_target_pct=bonus_target_pct,
            reason=reason,
            recorded_by_user_id=p.user_id,
            recorded_at=self._clock.now(),
        )
        self._repo.add(row)
        self._sync_compensation(emp)
        self._record(
            p,
            events.PAY_CHANGED,
            f"employee:{employee_id}:pay",
            {"fields": ["annual_base", "pay_grade", "bonus_target_pct"], "change_id": row.id},
        )
        return row

    def _sync_compensation(self, emp: HrEmployee) -> None:
        """Copy the pay row effective today into ``hr_compensation`` (the current row)."""
        today = self._clock.now().date()
        rows = list(reversed(self._repo.pay_changes(emp.id)))  # oldest first
        current = latest_effective(rows, today)
        if current is None:
            return
        comp = self._repo.compensation(emp.id)
        if comp is None:
            comp = HrCompensation(employee_id=emp.id, currency="TRY")
            self._repo.db.add(comp)
        comp.annual_base = current.annual_base
        comp.pay_grade = current.pay_grade
        comp.bonus_target_pct = current.bonus_target_pct
        comp.effective_from = current.effective_from
        self._repo.flush()

    def add_bonus(
        self, p: Principal, *, employee_id: int, period: str, amount: Decimal, reason: str
    ) -> HrBonus:
        self._employee(employee_id)
        _period(period)
        self._not_self(p, employee_id, f"employee:{employee_id}:bonus")
        self._period_open(period)
        if self._repo.duplicate_bonus(employee_id, period, amount, reason) is not None:
            raise Conflict("This bonus was already recorded.", code="duplicate")
        row = HrBonus(
            employee_id=employee_id,
            period=period,
            amount=amount,
            reason=reason,
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
        )
        self._repo.add(row)
        self._record(
            p,
            events.BONUS_CREATED,
            f"employee:{employee_id}:bonus",
            {"bonus_id": row.id, "period": period},
        )
        return row

    def add_deduction(
        self,
        p: Principal,
        *,
        employee_id: int,
        kind: str,
        monthly_amount: Decimal,
        start_period: str,
        end_period: str | None,
    ) -> HrDeduction:
        self._employee(employee_id)
        _period(start_period)
        if end_period is not None:
            _period(end_period)
            if end_period < start_period:
                raise Unprocessable("The end period is before the start.", code="period_order")
        self._not_self(p, employee_id, f"employee:{employee_id}:deduction")
        self._period_open(start_period)
        if (
            self._repo.duplicate_deduction(
                employee_id, kind, monthly_amount, start_period, end_period
            )
            is not None
        ):
            raise Conflict("This deduction was already recorded.", code="duplicate")
        row = HrDeduction(
            employee_id=employee_id,
            kind=kind,
            monthly_amount=monthly_amount,
            start_period=start_period,
            end_period=end_period,
            created_by_user_id=p.user_id,
        )
        self._repo.add(row)
        self._record(
            p,
            events.DEDUCTION_CREATED,
            f"employee:{employee_id}:deduction",
            {"deduction_id": row.id, "kind": kind},
        )
        return row

    def delete_bonus(self, p: Principal, bonus_id: int) -> None:
        row = self._repo.bonus(bonus_id)
        if row is None:
            raise NotFound("Bonus not found.")
        target = f"employee:{row.employee_id}:bonus"
        self._not_self(p, row.employee_id, target)
        run = self._repo.run_by_period(row.period)
        if run is not None and run.status == domain.APPROVED:
            raise Conflict("The payroll run for this period is locked.", code="period_locked")
        self._repo.delete_bonus(row)
        self._record(p, events.BONUS_DELETED, target, {"bonus_id": bonus_id, "period": row.period})

    def delete_deduction(self, p: Principal, deduction_id: int) -> None:
        row = self._repo.deduction(deduction_id)
        if row is None:
            raise NotFound("Deduction not found.")
        target = f"employee:{row.employee_id}:deduction"
        self._not_self(p, row.employee_id, target)
        if self._repo.approved_period_from(row.start_period, row.end_period):
            raise Conflict(
                "An approved payroll run already used this deduction.", code="period_locked"
            )
        self._repo.delete_deduction(row)
        self._record(p, events.DEDUCTION_DELETED, target, {"deduction_id": deduction_id})

    # --- benefits ----------------------------------------------------------

    def plans(self) -> list[HrBenefitPlan]:
        return list(self._repo.plans())

    def create_plan(self, p: Principal, **fields: Any) -> HrBenefitPlan:
        if self._repo.plan_by_code(fields["code"]) is not None:
            raise Conflict("A plan with this code exists.", code="code_taken")
        plan = HrBenefitPlan(active=True, **fields)
        self._repo.add(plan)
        self._record(p, events.BENEFIT_PLAN_CREATED, f"benefit_plan:{plan.id}", {"code": plan.code})
        return plan

    def update_plan(self, p: Principal, plan_id: int, changes: dict[str, Any]) -> HrBenefitPlan:
        plan = self._repo.plan(plan_id)
        if plan is None:
            raise NotFound("Benefit plan not found.")
        for key, value in changes.items():
            setattr(plan, key, value)
        self._repo.flush()
        self._record(
            p, events.BENEFIT_PLAN_UPDATED, f"benefit_plan:{plan.id}", {"fields": sorted(changes)}
        )
        return plan

    def enroll(
        self, p: Principal, *, employee_id: int, plan_id: int, start_period: str
    ) -> HrBenefitEnrollment:
        self._employee(employee_id)
        _period(start_period)
        self._not_self(p, employee_id, f"employee:{employee_id}:benefit")
        plan = self._repo.plan(plan_id)
        if plan is None:
            raise NotFound("Benefit plan not found.")
        if not plan.active:
            raise Conflict("This plan is not active.", code="plan_inactive")
        if self._repo.open_enrollment(employee_id, plan_id) is not None:
            raise Conflict(
                "The employee is already enrolled in this plan.", code="already_enrolled"
            )
        row = HrBenefitEnrollment(
            employee_id=employee_id, plan_id=plan_id, start_period=start_period
        )
        self._repo.add(row)
        self._record(
            p,
            events.BENEFIT_ENROLLED,
            f"employee:{employee_id}:benefit",
            {"enrollment_id": row.id, "plan_code": plan.code},
        )
        return row

    def end_enrollment(
        self, p: Principal, enrollment_id: int, end_period: str
    ) -> HrBenefitEnrollment:
        row = self._repo.enrollment(enrollment_id)
        if row is None:
            raise NotFound("Enrolment not found.")
        self._not_self(p, row.employee_id, f"employee:{row.employee_id}:benefit")
        _period(end_period)
        if row.end_period is not None:
            raise Conflict("This enrolment has already ended.", code="already_ended")
        if end_period < row.start_period:
            raise Unprocessable("The end period is before the start.", code="period_order")
        row.end_period = end_period
        self._repo.flush()
        self._record(
            p, BENEFIT_ENDED, f"employee:{row.employee_id}:benefit", {"enrollment_id": row.id}
        )
        return row

    def benefits(
        self, p: Principal, employee_id: int
    ) -> list[tuple[HrBenefitEnrollment, HrBenefitPlan]]:
        self._employee(employee_id)
        target = f"employee:{employee_id}:benefits"
        if not domain.can_read_pay_record(p, employee_id):
            raise self._deny(p, target, "not_self_or_hr")
        if not domain.is_self(p, employee_id):
            self._sensitive_read(p, target)
        return list(self._repo.enrollments_of(employee_id))

    # --- runs --------------------------------------------------------------

    def runs(self) -> list[HrPayrollRun]:
        return list(self._repo.runs())

    def create_run(self, p: Principal, period: str) -> HrPayrollRun:
        _period(period)
        if self._repo.run_by_period(period) is not None:
            raise Conflict("A run for this period exists.", code="run_exists")
        year, _ = domain.parse_period(period)
        if any(r.period > period for r in self._repo.runs_of_year(year)):
            raise Conflict(
                "A later period of this year already has a run.", code="later_run_exists"
            )
        run = HrPayrollRun(
            period=period,
            status=domain.DRAFT,
            version=0,
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
            employee_count=0,
            total_gross=Decimal(0),
            total_net=Decimal(0),
            total_employer_cost=Decimal(0),
        )
        try:
            self._repo.add(run)
        except IntegrityError:
            # A parallel request created the same period first (unique constraint).
            raise Conflict("A run for this period exists.", code="run_exists") from None
        return run

    def _run(self, run_id: int, *, lock: bool = False) -> HrPayrollRun:
        run = self._repo.run(run_id, lock=lock)
        if run is None:
            raise NotFound("Payroll run not found.")
        return run

    def _previous_open(self, run: HrPayrollRun) -> bool:
        year, _ = domain.parse_period(run.period)
        return any(
            r.period < run.period and r.status != domain.APPROVED
            for r in self._repo.runs_of_year(year)
        )

    def calculate(self, p: Principal, run_id: int) -> HrPayrollRun:
        run = self._run(run_id, lock=True)  # row lock: one calculation at a time
        if not domain.can_calculate(run.status):
            raise Conflict("The run is approved and locked.", code="run_locked")
        if self._previous_open(run):
            raise Conflict("An earlier run of this year is not approved.", code="previous_run_open")
        slips, lines, paid_weeks = compute_run(self._repo, run.period, run.id)
        self._repo.replace_payslips(run.id, slips, lines)
        try:
            self._repo.replace_paid_weeks(run.id, paid_weeks)
        except IntegrityError:
            # Another run claimed one of these overtime weeks at the same time.
            raise Conflict(
                "Another payroll run is paying the same overtime; calculate again.",
                code="overtime_claimed",
            ) from None
        self._repo.link_bonuses(run.period, run.id)
        run.status = domain.CALCULATED
        run.version = (run.version or 0) + 1
        run.calculated_by_user_id = p.user_id
        run.calculated_at = self._clock.now()
        run.employee_count = len(slips)
        run.total_gross = sum((s["gross"] for s in slips), Decimal(0))
        run.total_net = sum((s["net"] for s in slips), Decimal(0))
        run.total_employer_cost = sum((s["employer_cost"] for s in slips), Decimal(0))
        self._repo.flush()
        self._record(
            p,
            events.PAYROLL_CALCULATED,
            f"payroll_run:{run.id}",
            {
                "period": run.period,
                "employee_count": run.employee_count,
                "version": run.version,
                "brought_forward_weeks": sum(1 for w in paid_weeks if w["brought_forward"]),
            },
        )
        return run

    def approve(self, p: Principal, run_id: int, version: int) -> HrPayrollRun:
        run = self._run(run_id, lock=True)
        if run.status == domain.APPROVED:
            raise Conflict("The run is approved and locked.", code="run_locked")
        if not domain.can_approve(run.status):
            raise Conflict("Calculate the run before approval.", code="not_calculated")
        block = domain.approval_block(p.user_id, run.calculated_by_user_id)
        if block:
            raise self._deny(p, f"payroll_run:{run.id}", block)
        if run.version != version:
            raise Conflict("The run changed since you reviewed it.", code="version_mismatch")
        if self._previous_open(run):
            raise Conflict("An earlier run of this year is not approved.", code="previous_run_open")
        run.status = domain.APPROVED
        run.approved_by_user_id = p.user_id
        run.approved_at = self._clock.now()
        self._repo.flush()
        self._record(
            p,
            events.PAYROLL_APPROVED,
            f"payroll_run:{run.id}",
            {"period": run.period, "employee_count": run.employee_count, "version": run.version},
        )
        return run

    def run_detail(self, p: Principal, run_id: int) -> tuple[HrPayrollRun, list[PayslipRow]]:
        run = self._run(run_id)
        names = self._repo.department_names()
        rows = [
            PayslipRow(s, e, names.get(s.department_id, ""))
            for s, e in self._repo.payslips_of_run(run.id)
        ]
        if rows:
            self._sensitive_read(p, f"payroll_run:{run.id}:payslips")
        return run, rows

    def overtime_not_paid(self, run: HrPayrollRun) -> list[OvertimeNotPaid]:
        """Late approved overtime weeks this open run will not pay (too old). An approved run
        is history: it lists nothing. No pay value is returned, only who and which week."""
        if run.status == domain.APPROVED:
            return []
        found = [
            (emp_id, week)
            for emp_id, week, status in _late_weeks(self._repo, run.period, run.id)
            if status == domain.TOO_OLD
        ]
        people = self._repo.employees(e for e, _ in found)
        return [
            OvertimeNotPaid(people[e], domain.week_start(*week), domain.TOO_OLD)
            for e, week in found
            if e in people
        ]

    # --- payslips ----------------------------------------------------------

    def my_payslips(self, p: Principal) -> list[tuple[HrPayslip, HrPayrollRun]]:
        if p.employee_id is None:
            raise NotFound("No employee record.", code="no_employee_record")
        return list(self._repo.approved_payslips_of(p.employee_id))

    def payslip(self, p: Principal, payslip_id: int) -> PayslipDetail:
        found = self._repo.payslip(payslip_id)
        if found is None:
            raise NotFound("Payslip not found.")
        slip, run = found
        target = f"payslip:{slip.id}"
        access = domain.payslip_access(p, slip.employee_id, run.status)
        if access == "deny":
            raise self._deny(p, target, "not_owner_or_payroll")
        if access == "not_found":
            raise NotFound("Payslip not found.")
        if not domain.is_self(p, slip.employee_id):
            self._sensitive_read(p, target)
        return PayslipDetail(
            slip, run, self._employee(slip.employee_id), list(self._repo.lines(slip.id))
        )

    # --- statutory report --------------------------------------------------

    def statutory_report(
        self, p: Principal, run_id: int, *, export_csv: bool
    ) -> tuple[HrPayrollRun, list[domain.ReportRow]]:
        run = self._run(run_id)
        if run.status != domain.APPROVED:
            raise Conflict("The report needs an approved run.", code="run_not_approved")
        names = self._repo.department_names()
        by_dept: dict[int, dict[str, Decimal]] = defaultdict(domain.empty_values)
        total = domain.empty_values()
        for slip, _emp in self._repo.payslips_of_run(run.id):
            for values in (by_dept[slip.department_id], total):
                values["headcount"] += 1
                for col in domain.REPORT_COLUMNS[1:]:
                    values[col] += getattr(slip, col)
        rows = [
            domain.ReportRow(dept_id, names.get(dept_id, str(dept_id)), values)
            for dept_id, values in sorted(by_dept.items(), key=lambda kv: names.get(kv[0], ""))
        ]
        rows.append(domain.ReportRow(None, "Total", total))
        if export_csv:
            self._record(
                p,
                events.PAYROLL_REPORT_EXPORTED,
                f"payroll_run:{run.id}",
                {"format": "csv", "period": run.period},
            )
        return run, rows

    @staticmethod
    def report_csv(run: HrPayrollRun, rows: list[domain.ReportRow]) -> str:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(["period", "department", *domain.REPORT_COLUMNS])
        for r in rows:
            w.writerow(
                [domain.csv_cell(run.period), domain.csv_cell(r.department_name)]
                + [
                    str(int(r.values[c])) if c == "headcount" else f"{r.values[c]:.2f}"
                    for c in domain.REPORT_COLUMNS
                ]
            )
        return buf.getvalue()

    # --- bank account changes (plan 3.5; tables live in payroll) -----------

    def bank_account(self, employee_id: int) -> HrBankAccount | None:
        return self._repo.bank_account(employee_id)

    def request_bank_change(
        self, p: Principal, *, employee_id: int, iban: str, holder_name: str
    ) -> HrBankChange:
        """Used by ESS (``/hr/me/bank-account/changes``). Payroll ignores it until approved."""
        emp = self._employee(employee_id)
        value = domain.normalise_iban(iban)
        if not domain.valid_tr_iban(value):
            raise Unprocessable("The IBAN is not valid.", code="iban_invalid")
        if not domain.holder_matches(holder_name, emp.first_name, emp.last_name):
            raise Unprocessable("The holder name must match the employee.", code="holder_mismatch")
        if self._repo.pending_bank_change(employee_id) is not None:
            raise Conflict("A bank change is already pending.", code="change_pending")
        row = HrBankChange(
            employee_id=employee_id,
            iban=value,
            holder_name=holder_name.strip(),
            status="pending",
            requested_by_user_id=p.user_id,
            requested_at=self._clock.now(),
        )
        self._repo.add(row)
        self._record(
            p, events.BANK_CHANGE_REQUESTED, f"employee:{employee_id}:bank", {"change_id": row.id}
        )
        return row

    def bank_changes(self, status: str | None) -> list[BankChangeRow]:
        return [BankChangeRow(c, e) for c, e in self._repo.bank_changes(status)]

    def decide_bank_change(
        self, p: Principal, change_id: int, *, approve: bool, note: str | None
    ) -> BankChangeRow:
        change = self._repo.bank_change(change_id, lock=True)
        if change is None:
            raise NotFound("Bank change not found.")
        if domain.is_self(p, change.employee_id) or change.requested_by_user_id == p.user_id:
            raise self._deny(p, f"bank_change:{change.id}", "self_decision")
        if change.status != "pending":
            raise Conflict("This change is already decided.", code="already_decided")
        now = self._clock.now()
        change.status = "approved" if approve else "rejected"
        change.decided_by_user_id = p.user_id
        change.decided_at = now
        change.note = note
        if approve:
            account = self._repo.bank_account(change.employee_id)
            if account is None:
                self._repo.db.add(
                    HrBankAccount(
                        employee_id=change.employee_id,
                        iban=change.iban,
                        holder_name=change.holder_name,
                        updated_at=now,
                    )
                )
            else:
                account.iban = change.iban
                account.holder_name = change.holder_name
                account.updated_at = now
        self._repo.flush()
        event = events.BANK_CHANGE_APPROVED if approve else events.BANK_CHANGE_REJECTED
        self._record(p, event, f"employee:{change.employee_id}:bank", {"change_id": change.id})
        return BankChangeRow(change, self._employee(change.employee_id))


# --- run computation (shared with the seed) ---------------------------------


def _late_weeks(
    repo: PayrollRepository, period: str, run_id: int | None
) -> list[tuple[int, tuple[int, int], str]]:
    """Approved overtime weeks of earlier, locked months that no run paid:
    (employee, (ISO year, ISO week), ``pay`` or ``too_old``). A week of a month without an
    approved run is not late: that month's own run will pay it."""
    locked = repo.approved_periods()
    out: list[tuple[int, tuple[int, int], str]] = []
    for emp_id, y, w, _minutes in repo.unclaimed_overtime_weeks(run_id):
        week_period = domain.week_period(y, w)
        if week_period not in locked:
            continue
        status = domain.late_week_status(week_period, period)
        if status is not None:
            out.append((emp_id, (y, w), status))
    return out


def compute_run(
    repo: PayrollRepository, period: str, run_id: int
) -> tuple[list[dict[str, Any]], list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Build payslip and line rows for every employee paid in ``period``, and the overtime
    weeks the run pays (its own weeks and late weeks brought forward, FR-PAY-009)."""
    year, _ = domain.parse_period(period)
    first_day = domain.period_start(period)
    pay_rows = repo.all_pay_changes()
    comps = repo.compensations()
    cumulative = repo.cumulative_tax_base(year, period)
    last4 = repo.bank_last4()
    bonuses: dict[int, list[Decimal]] = defaultdict(list)
    for b in repo.bonuses_for_period(period):
        bonuses[b.employee_id].append(b.amount)
    deductions: dict[int, list[calc.DeductionItem]] = defaultdict(list)
    for d in repo.deductions_active(period):
        deductions[d.employee_id].append(calc.DeductionItem(d.kind, d.monthly_amount))
    benefits: dict[int, list[calc.BenefitItem]] = defaultdict(list)
    for enr, plan in repo.enrollments_active(period):
        benefits[enr.employee_id].append(
            calc.BenefitItem(
                plan.code, plan.name, plan.monthly_value, plan.employer_cost, plan.taxable
            )
        )

    # Time facts (FR-PAY-009): approved overtime of the weeks whose Thursday is in the period,
    # and unpaid absence days. Attendance owns these tables; payroll only reads them.
    # Late weeks: approved after their own month was locked, not paid by any run yet, and
    # not older than domain.BROUGHT_FORWARD_MONTHS. They are paid here once.
    last_day = domain.period_end(period)
    own_weeks: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for emp_id, y, w, minutes in repo.approved_overtime_weeks(domain.weeks_of_period(period)):
        own_weeks[emp_id].append((y, w, minutes))
    late_minutes = {(e, y, w): m for e, y, w, m in repo.unclaimed_overtime_weeks(run_id)}
    late_weeks: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for emp_id, (y, w), status in _late_weeks(repo, period, run_id):
        if status == domain.PAY_LATE:
            late_weeks[emp_id].append((y, w, late_minutes[(emp_id, y, w)]))
    unpaid = repo.unpaid_absences(first_day, last_day)
    calendar_days = last_day.day
    working_days = time_rules.working_days_between(first_day, last_day)

    slips: list[dict[str, Any]] = []
    lines: list[list[dict[str, Any]]] = []
    paid_weeks: list[dict[str, Any]] = []
    for emp in repo.all_employees():
        if not domain.is_paid_in(emp.hire_date, emp.termination_date, period):
            continue
        span = domain.employed_span(emp.hire_date, emp.termination_date, period)
        annual = _annual_base(pay_rows.get(emp.id, []), comps.get(emp.id), first_day, period)
        if annual is None or span is None:
            continue
        worked = calc.WorkedTime(
            calendar_days=calendar_days,
            employed_days=(span[1] - span[0]).days + 1,
            working_days=working_days,
            unpaid_days=sum(
                time_rules.working_days_between(max(a, span[0]), min(b, span[1]))
                for a, b in unpaid.get(emp.id, [])
            ),
            overtime_minutes=sum(m for _, _, m in own_weeks.get(emp.id, [])),
        )
        carried: list[calc.BroughtForward] = []
        for y, w, minutes in late_weeks.get(emp.id, []):
            week_period = domain.week_period(y, w)
            # The rate of the week's own month: what it would have paid on time.
            then = _annual_base(
                pay_rows.get(emp.id, []),
                comps.get(emp.id),
                domain.period_start(week_period),
                week_period,
            )
            carried.append(
                calc.BroughtForward(domain.week_start(y, w), minutes, calc.base_pay(then or annual))
            )
        try:
            r = calc.calculate(
                calc.PayInput(
                    annual_base=annual,
                    bonuses=tuple(bonuses[emp.id]),
                    benefits=tuple(benefits[emp.id]),
                    deductions=tuple(deductions[emp.id]),
                    cumulative_tax_base=cumulative.get(emp.id, Decimal(0)),
                    time=worked,
                    brought_forward=tuple(carried),
                )
            )
        except calc.NegativeNet:
            raise Unprocessable(
                f"Net pay of employee {emp.employee_number} would be negative.", code="negative_net"
            ) from None
        slips.append(
            {
                "run_id": run_id,
                "employee_id": emp.id,
                "department_id": emp.department_id,
                "gross": r.gross,
                "ssi_base": r.ssi_base,
                "taxable_base": r.taxable_base,
                "employee_ssi": r.employee_ssi,
                "employee_unemployment": r.employee_unemployment,
                "income_tax": r.income_tax,
                "stamp_tax": r.stamp_tax,
                "other_deductions": r.other_deductions,
                "net": r.net,
                "employer_ssi": r.employer_ssi,
                "employer_unemployment": r.employer_unemployment,
                "employer_cost": r.employer_cost,
                "bank_last4": last4.get(emp.id),
            }
        )
        lines.append(
            [
                {"code": ln.code, "label": ln.label, "kind": ln.kind, "amount": ln.amount}
                for ln in r.lines
            ]
        )
        for weeks, late in ((own_weeks.get(emp.id, []), False), (late_weeks.get(emp.id, []), True)):
            paid_weeks += [
                {
                    "employee_id": emp.id,
                    "week_start": domain.week_start(y, w),
                    "iso_year": y,
                    "iso_week": w,
                    "overtime_minutes": minutes,
                    "brought_forward": late,
                }
                for y, w, minutes in weeks
            ]
    return slips, lines, paid_weeks


def _annual_base(
    rows: list[HrPayChange], comp: HrCompensation | None, first_day: date, period: str
) -> Decimal | None:
    """Pay row effective on the first day; a mid-month hire uses their first row."""
    row = latest_effective(rows, first_day) or latest_effective(rows, domain.period_end(period))
    if row is not None:
        return row.annual_base
    return comp.annual_base if comp is not None else None
