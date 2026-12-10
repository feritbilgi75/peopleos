"""Payroll and benefits: HTTP API (presentation). MODULE1_PLAN.md section 3.4 and the
bank change queue of 3.5. All rates are fictional; every response says so."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import (
    HrBankChange,
    HrBenefitEnrollment,
    HrBenefitPlan,
    HrBonus,
    HrDeduction,
    HrPayChange,
    HrPayrollRun,
)
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.modules.core_hr.payroll.service import BankChangeRow, PayrollService
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import (
    DB,
    csrf_protect,
    get_audit,
    get_container,
    request_meta,
    require,
)
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/hr", tags=["hr-payroll"])
T = TypeVar("T")

PAYROLL_NOTICE = "Fictional demo data. Rates are simplified and not legal payroll advice."
PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
CSRF = [Depends(csrf_protect)]

MoneyIn = Field(gt=0, max_digits=12, decimal_places=2)


def get_payroll(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> PayrollService:
    return PayrollService(PayrollRepository(db), audit, container.clock, meta)


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AccessDeniedAudited:
        db.commit()  # keep the access.denied row; the 403 follows
        raise


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- pay history, bonuses, deductions -------------------------------------


class PayChangeIn(_In):
    effective_from: date
    annual_base: Decimal = MoneyIn
    pay_grade: str = Field(min_length=1, max_length=8)
    bonus_target_pct: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    reason: str = Field(min_length=1, max_length=200)


class PayChangeOut(BaseModel):
    id: int
    effective_from: date
    annual_base: Decimal
    pay_grade: str
    bonus_target_pct: Decimal
    reason: str
    recorded_at: datetime


class BonusIn(_In):
    employee_id: int = Field(ge=1)
    period: str = Field(pattern=PERIOD_PATTERN)
    amount: Decimal = MoneyIn
    reason: str = Field(min_length=1, max_length=200)


class BonusOut(BaseModel):
    id: int
    employee_id: int
    period: str
    amount: Decimal
    reason: str
    locked: bool


class DeductionIn(_In):
    employee_id: int = Field(ge=1)
    kind: Literal["advance", "garnishment", "union_fee", "other"]
    monthly_amount: Decimal = MoneyIn
    start_period: str = Field(pattern=PERIOD_PATTERN)
    end_period: str | None = Field(default=None, pattern=PERIOD_PATTERN)


class DeductionOut(BaseModel):
    id: int
    employee_id: int
    kind: str
    monthly_amount: Decimal
    start_period: str
    end_period: str | None


class PayHistoryOut(BaseModel):
    employee_id: int
    changes: list[PayChangeOut]
    bonuses: list[BonusOut]
    deductions: list[DeductionOut]
    data_notice: str = PAYROLL_NOTICE


def _bonus(b: HrBonus) -> BonusOut:
    return BonusOut(
        id=b.id,
        employee_id=b.employee_id,
        period=b.period,
        amount=b.amount,
        reason=b.reason,
        locked=b.payroll_run_id is not None,
    )


def _deduction(d: HrDeduction) -> DeductionOut:
    return DeductionOut(
        id=d.id,
        employee_id=d.employee_id,
        kind=d.kind,
        monthly_amount=d.monthly_amount,
        start_period=d.start_period,
        end_period=d.end_period,
    )


def _change(c: HrPayChange) -> PayChangeOut:
    return PayChangeOut(
        id=c.id,
        effective_from=c.effective_from,
        annual_base=c.annual_base,
        pay_grade=c.pay_grade,
        bonus_target_pct=c.bonus_target_pct,
        reason=c.reason,
        recorded_at=c.recorded_at,
    )


@router.get("/payroll/employees/{employee_id}/pay-history", response_model=PayHistoryOut)
def pay_history(
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> PayHistoryOut:
    h = _committing_denials(db, lambda: svc.pay_history(principal, employee_id))
    return PayHistoryOut(
        employee_id=employee_id,
        changes=[_change(c) for c in h.changes],
        bonuses=[_bonus(b) for b in h.bonuses],
        deductions=[_deduction(d) for d in h.deductions],
    )


@router.post(
    "/payroll/employees/{employee_id}/pay-changes",
    response_model=PayChangeOut,
    status_code=201,
    dependencies=CSRF,
)
def add_pay_change(
    body: PayChangeIn,
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> PayChangeOut:
    row = _committing_denials(
        db, lambda: svc.change_pay(principal, employee_id, **body.model_dump())
    )
    return _change(row)


@router.post("/payroll/bonuses", response_model=BonusOut, status_code=201, dependencies=CSRF)
def add_bonus(
    body: BonusIn,
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> BonusOut:
    return _bonus(_committing_denials(db, lambda: svc.add_bonus(principal, **body.model_dump())))


@router.post("/payroll/deductions", response_model=DeductionOut, status_code=201, dependencies=CSRF)
def add_deduction(
    body: DeductionIn,
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> DeductionOut:
    return _deduction(
        _committing_denials(db, lambda: svc.add_deduction(principal, **body.model_dump()))
    )


@router.delete("/payroll/bonuses/{bonus_id}", status_code=204, dependencies=CSRF)
def delete_bonus(
    bonus_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> Response:
    _committing_denials(db, lambda: svc.delete_bonus(principal, bonus_id))
    return Response(status_code=204)


@router.delete("/payroll/deductions/{deduction_id}", status_code=204, dependencies=CSRF)
def delete_deduction(
    deduction_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> Response:
    _committing_denials(db, lambda: svc.delete_deduction(principal, deduction_id))
    return Response(status_code=204)


# --- benefits --------------------------------------------------------------


class BenefitPlanIn(_In):
    code: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9_]+$")
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["meal", "transport", "health", "pension"]
    monthly_value: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    employer_cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    taxable: bool


class BenefitPlanPatch(_In):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    monthly_value: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    employer_cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    taxable: bool | None = None
    active: bool | None = None


class BenefitPlanOut(BaseModel):
    id: int
    code: str
    name: str
    kind: str
    monthly_value: Decimal
    employer_cost: Decimal
    taxable: bool
    active: bool


class EnrollmentIn(_In):
    employee_id: int = Field(ge=1)
    plan_id: int = Field(ge=1)
    start_period: str = Field(pattern=PERIOD_PATTERN)


class EnrollmentEndIn(_In):
    end_period: str = Field(pattern=PERIOD_PATTERN)


class EnrollmentOut(BaseModel):
    id: int
    employee_id: int
    plan_id: int
    plan_code: str
    plan_name: str
    kind: str
    monthly_value: Decimal
    taxable: bool
    start_period: str
    end_period: str | None


def _plan(p: HrBenefitPlan) -> BenefitPlanOut:
    return BenefitPlanOut(
        id=p.id,
        code=p.code,
        name=p.name,
        kind=p.kind,
        monthly_value=p.monthly_value,
        employer_cost=p.employer_cost,
        taxable=p.taxable,
        active=p.active,
    )


def _enrollment(e: HrBenefitEnrollment, plan: HrBenefitPlan) -> EnrollmentOut:
    return EnrollmentOut(
        id=e.id,
        employee_id=e.employee_id,
        plan_id=plan.id,
        plan_code=plan.code,
        plan_name=plan.name,
        kind=plan.kind,
        monthly_value=plan.monthly_value,
        taxable=plan.taxable,
        start_period=e.start_period,
        end_period=e.end_period,
    )


@router.get("/payroll/benefit-plans", response_model=list[BenefitPlanOut])
def list_plans(
    _: Principal = Depends(require(Permission.PAYROLL_READ)),
    svc: PayrollService = Depends(get_payroll),
) -> list[BenefitPlanOut]:
    return [_plan(p) for p in svc.plans()]


@router.post(
    "/payroll/benefit-plans", response_model=BenefitPlanOut, status_code=201, dependencies=CSRF
)
def create_plan(
    body: BenefitPlanIn,
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
) -> BenefitPlanOut:
    return _plan(svc.create_plan(principal, **body.model_dump()))


@router.patch("/payroll/benefit-plans/{plan_id}", response_model=BenefitPlanOut, dependencies=CSRF)
def update_plan(
    body: BenefitPlanPatch,
    plan_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
) -> BenefitPlanOut:
    return _plan(svc.update_plan(principal, plan_id, body.model_dump(exclude_none=True)))


@router.post(
    "/payroll/enrollments", response_model=EnrollmentOut, status_code=201, dependencies=CSRF
)
def enroll(
    body: EnrollmentIn,
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> EnrollmentOut:
    row = _committing_denials(db, lambda: svc.enroll(principal, **body.model_dump()))
    plan = svc.plans()
    return _enrollment(row, next(p for p in plan if p.id == row.plan_id))


@router.post(
    "/payroll/enrollments/{enrollment_id}/end", response_model=EnrollmentOut, dependencies=CSRF
)
def end_enrollment(
    body: EnrollmentEndIn,
    enrollment_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> EnrollmentOut:
    row = _committing_denials(
        db, lambda: svc.end_enrollment(principal, enrollment_id, body.end_period)
    )
    plan = next(p for p in svc.plans() if p.id == row.plan_id)
    return _enrollment(row, plan)


@router.get("/payroll/employees/{employee_id}/benefits", response_model=list[EnrollmentOut])
def employee_benefits(
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> list[EnrollmentOut]:
    rows = _committing_denials(db, lambda: svc.benefits(principal, employee_id))
    return [_enrollment(e, plan) for e, plan in rows]


# --- runs ------------------------------------------------------------------


class RunIn(_In):
    period: str = Field(pattern=PERIOD_PATTERN)


class ApproveIn(_In):
    version: int = Field(ge=1)


class RunOut(BaseModel):
    id: int
    period: str
    status: str
    version: int
    calculated_by_user_id: int | None
    calculated_at: datetime | None
    approved_by_user_id: int | None
    approved_at: datetime | None
    employee_count: int
    total_gross: Decimal
    total_net: Decimal
    total_employer_cost: Decimal
    data_notice: str = PAYROLL_NOTICE


class RunPayslipOut(BaseModel):
    id: int
    employee_id: int
    employee_number: str
    employee_name: str
    department_name: str
    gross: Decimal
    net: Decimal
    employer_cost: Decimal
    bank_last4: str | None


class OvertimeNotPaidOut(BaseModel):
    """An approved late overtime week the open run does not pay (FR-PAY-009)."""

    employee_id: int
    employee_number: str
    employee_name: str
    week_start: date
    reason: str  # too_old: older than the brought-forward limit


class RunDetailOut(RunOut):
    payslips: list[RunPayslipOut]
    overtime_not_paid: list[OvertimeNotPaidOut] = []


def _run(r: HrPayrollRun) -> RunOut:
    return RunOut(
        id=r.id,
        period=r.period,
        status=r.status,
        version=r.version,
        calculated_by_user_id=r.calculated_by_user_id,
        calculated_at=r.calculated_at,
        approved_by_user_id=r.approved_by_user_id,
        approved_at=r.approved_at,
        employee_count=r.employee_count,
        total_gross=r.total_gross,
        total_net=r.total_net,
        total_employer_cost=r.total_employer_cost,
    )


@router.get("/payroll/runs", response_model=list[RunOut])
def list_runs(
    _: Principal = Depends(require(Permission.PAYROLL_READ)),
    svc: PayrollService = Depends(get_payroll),
) -> list[RunOut]:
    return [_run(r) for r in svc.runs()]


@router.post("/payroll/runs", response_model=RunOut, status_code=201, dependencies=CSRF)
def create_run(
    body: RunIn,
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
) -> RunOut:
    return _run(svc.create_run(principal, body.period))


@router.get("/payroll/runs/{run_id}", response_model=RunDetailOut)
def get_run(
    run_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_READ)),
    svc: PayrollService = Depends(get_payroll),
) -> RunDetailOut:
    run, rows = svc.run_detail(principal, run_id)
    return RunDetailOut(
        **_run(run).model_dump(),
        payslips=[
            RunPayslipOut(
                id=r.payslip.id,
                employee_id=r.employee.id,
                employee_number=r.employee.employee_number,
                employee_name=f"{r.employee.first_name} {r.employee.last_name}",
                department_name=r.department_name,
                gross=r.payslip.gross,
                net=r.payslip.net,
                employer_cost=r.payslip.employer_cost,
                bank_last4=r.payslip.bank_last4,
            )
            for r in rows
        ],
        overtime_not_paid=[
            OvertimeNotPaidOut(
                employee_id=n.employee.id,
                employee_number=n.employee.employee_number,
                employee_name=f"{n.employee.first_name} {n.employee.last_name}",
                week_start=n.week_start,
                reason=n.reason,
            )
            for n in svc.overtime_not_paid(run)
        ],
    )


@router.post("/payroll/runs/{run_id}/calculate", response_model=RunOut, dependencies=CSRF)
def calculate_run(
    run_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
) -> RunOut:
    return _run(svc.calculate(principal, run_id))


@router.post("/payroll/runs/{run_id}/approve", response_model=RunOut, dependencies=CSRF)
def approve_run(
    body: ApproveIn,
    run_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_APPROVE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> RunOut:
    return _run(_committing_denials(db, lambda: svc.approve(principal, run_id, body.version)))


class ReportRowOut(BaseModel):
    department_id: int | None
    department_name: str
    headcount: int
    gross: Decimal
    ssi_base: Decimal
    employee_ssi: Decimal
    employer_ssi: Decimal
    employee_unemployment: Decimal
    employer_unemployment: Decimal
    income_tax: Decimal
    stamp_tax: Decimal
    net: Decimal


class StatutoryReportOut(BaseModel):
    run_id: int
    period: str
    rows: list[ReportRowOut]
    data_notice: str = PAYROLL_NOTICE


@router.get(
    "/payroll/runs/{run_id}/statutory-report",
    response_model=StatutoryReportOut,
    responses={200: {"content": {"text/csv": {}}}},
)
def statutory_report(
    run_id: int = Path(ge=1),
    format: Literal["json", "csv"] = Query("json"),
    principal: Principal = Depends(require(Permission.PAYROLL_REPORT)),
    svc: PayrollService = Depends(get_payroll),
) -> StatutoryReportOut | Response:
    run, rows = svc.statutory_report(principal, run_id, export_csv=format == "csv")
    if format == "csv":
        return Response(
            content=svc.report_csv(run, rows),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="statutory-{run.period}.csv"',
                "Cache-Control": "no-store",
            },
        )
    return StatutoryReportOut(
        run_id=run.id,
        period=run.period,
        rows=[
            ReportRowOut(
                department_id=r.department_id,
                department_name=r.department_name,
                headcount=int(r.values["headcount"]),
                **{c: r.values[c] for c in domain.REPORT_COLUMNS[1:]},
            )
            for r in rows
        ],
    )


# --- payslips --------------------------------------------------------------


class PayslipSummaryOut(BaseModel):
    id: int
    run_id: int
    period: str
    gross: Decimal
    net: Decimal


class PayslipLineOut(BaseModel):
    code: str
    label: str
    kind: str
    amount: Decimal


class PayslipOut(BaseModel):
    id: int
    run_id: int
    period: str
    run_status: str
    employee_id: int
    employee_name: str
    employee_number: str
    gross: Decimal
    ssi_base: Decimal
    taxable_base: Decimal
    employee_ssi: Decimal
    employee_unemployment: Decimal
    income_tax: Decimal
    stamp_tax: Decimal
    other_deductions: Decimal
    net: Decimal
    employer_ssi: Decimal
    employer_unemployment: Decimal
    employer_cost: Decimal
    bank_account: str | None  # masked, last four only
    lines: list[PayslipLineOut]
    data_notice: str = PAYROLL_NOTICE


@router.get("/payroll/payslips/me", response_model=list[PayslipSummaryOut])
def my_payslips(
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: PayrollService = Depends(get_payroll),
) -> list[PayslipSummaryOut]:
    return [
        PayslipSummaryOut(id=s.id, run_id=r.id, period=r.period, gross=s.gross, net=s.net)
        for s, r in svc.my_payslips(principal)
    ]


@router.get("/payroll/payslips/{payslip_id}", response_model=PayslipOut)
def get_payslip(
    payslip_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> PayslipOut:
    d = _committing_denials(db, lambda: svc.payslip(principal, payslip_id))
    s = d.payslip
    return PayslipOut(
        id=s.id,
        run_id=d.run.id,
        period=d.run.period,
        run_status=d.run.status,
        employee_id=s.employee_id,
        employee_name=f"{d.employee.first_name} {d.employee.last_name}",
        employee_number=d.employee.employee_number,
        gross=s.gross,
        ssi_base=s.ssi_base,
        taxable_base=s.taxable_base,
        employee_ssi=s.employee_ssi,
        employee_unemployment=s.employee_unemployment,
        income_tax=s.income_tax,
        stamp_tax=s.stamp_tax,
        other_deductions=s.other_deductions,
        net=s.net,
        employer_ssi=s.employer_ssi,
        employer_unemployment=s.employer_unemployment,
        employer_cost=s.employer_cost,
        bank_account=f"**** {s.bank_last4}" if s.bank_last4 else None,
        lines=[
            PayslipLineOut(code=ln.code, label=ln.label, kind=ln.kind, amount=ln.amount)
            for ln in d.lines
        ],
    )


# --- bank change queue (plan 3.5) -------------------------------------------


class BankChangeOut(BaseModel):
    id: int
    employee_id: int
    employee_name: str
    employee_number: str
    iban_masked: str
    holder_name: str
    status: str
    requested_at: datetime
    decided_at: datetime | None
    note: str | None


class BankDecisionIn(_In):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=200)


def _bank_change(r: BankChangeRow) -> BankChangeOut:
    c: HrBankChange = r.change
    return BankChangeOut(
        id=c.id,
        employee_id=c.employee_id,
        employee_name=f"{r.employee.first_name} {r.employee.last_name}",
        employee_number=r.employee.employee_number,
        iban_masked=domain.mask_iban(c.iban),
        holder_name=c.holder_name,
        status=c.status,
        requested_at=c.requested_at,
        decided_at=c.decided_at,
        note=c.note,
    )


@router.get("/bank-changes", response_model=list[BankChangeOut])
def list_bank_changes(
    status: Literal["pending", "approved", "rejected"] | None = Query("pending"),
    _: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
) -> list[BankChangeOut]:
    return [_bank_change(r) for r in svc.bank_changes(status)]


@router.post("/bank-changes/{change_id}/decide", response_model=BankChangeOut, dependencies=CSRF)
def decide_bank_change(
    body: BankDecisionIn,
    change_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.PAYROLL_MANAGE)),
    svc: PayrollService = Depends(get_payroll),
    db: Session = DB,
) -> BankChangeOut:
    row = _committing_denials(
        db,
        lambda: svc.decide_bank_change(
            principal, change_id, approve=body.decision == "approve", note=body.note
        ),
    )
    return _bank_change(row)
