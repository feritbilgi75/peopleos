"""Payroll and benefits: fictional demo data.

Rules: own tables only; draws only from ``rng``, so existing seed values stay the same.
Existing ``hr_compensation`` rows are read, never changed.

Creates benefit plans and enrolments, pay history, bonuses, deductions, bank accounts,
three pending bank changes and twelve approved monthly runs. The runs end in October
of the seed year, so the current month is free for a live calculate-and-approve demo.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import (
    HrBankAccount,
    HrBankChange,
    HrBenefitEnrollment,
    HrBenefitPlan,
    HrBonus,
    HrDeduction,
    HrPayChange,
    HrPayrollRun,
)
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.modules.core_hr.payroll.service import compute_run

if TYPE_CHECKING:
    from app.container import Ports

SEED_LAST_MONTH = 10  # last seeded run: October of the seed year
SEED_RUN_COUNT = 12

PLANS = (
    ("MEAL", "Meal card", "meal", Decimal("3000.00"), Decimal("150.00"), True),
    ("TRANSPORT", "Transport pass", "transport", Decimal("1500.00"), Decimal("75.00"), True),
    ("HEALTH", "Private health cover", "health", Decimal("2200.00"), Decimal("2200.00"), False),
    ("PENSION", "Pension top-up", "pension", Decimal("1000.00"), Decimal("1000.00"), False),
)


def _at(d: date) -> datetime:
    return datetime.combine(d, time(9, 0), tzinfo=UTC)


def _round_to(value: Decimal, step: int) -> Decimal:
    whole = (value / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
    return whole.quantize(Decimal("0.01"))


def _iban(rng: random.Random) -> str:
    bank = f"{rng.randint(10, 99999):05d}"
    account = "".join(str(rng.randint(0, 9)) for _ in range(16))
    return domain.tr_iban(bank + "0" + account)


def seed_payroll(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    latest = db.execute(select(func.max(HrCompensation.effective_from))).scalar_one()
    if latest is None:
        return
    year: int = latest.year
    last = f"{year:04d}-{SEED_LAST_MONTH:02d}"
    first = domain.add_months(last, -(SEED_RUN_COUNT - 1))
    employees = db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars().all()
    comps = {c.employee_id: c for c in db.execute(select(HrCompensation)).scalars()}
    opened = _at(domain.period_start(first))

    plans = [
        HrBenefitPlan(
            code=code,
            name=name,
            kind=kind,
            monthly_value=v,
            employer_cost=c,
            taxable=t,
            active=True,
        )
        for code, name, kind, v, c, t in PLANS
    ]
    db.add_all(plans)
    db.flush()
    by_code = {p.code: p.id for p in plans}

    pay_rows: list[dict[str, object]] = []
    enrolments: list[dict[str, object]] = []
    bonuses: list[dict[str, object]] = []
    deductions: list[dict[str, object]] = []
    accounts: list[dict[str, object]] = []
    review = date(year, 1, 1)
    for e in employees:
        comp = comps.get(e.id)
        if comp is None:
            continue
        # Pay history: an opening row, then the annual review that set today's pay.
        raise_pct = Decimal(rng.randint(8, 20))
        if e.hire_date < review:
            old = _round_to(comp.annual_base / (1 + raise_pct / 100), 1000)
            pay_rows.append(
                {
                    "employee_id": e.id,
                    "effective_from": max(e.hire_date, date(year - 2, 1, 1)),
                    "annual_base": max(old, Decimal(1000)),
                    "pay_grade": comp.pay_grade,
                    "bonus_target_pct": comp.bonus_target_pct,
                    "reason": "Opening balance",
                    "recorded_at": opened,
                }
            )
        pay_rows.append(
            {
                "employee_id": e.id,
                "effective_from": max(e.hire_date, review),
                "annual_base": comp.annual_base,
                "pay_grade": comp.pay_grade,
                "bonus_target_pct": comp.bonus_target_pct,
                "reason": "Annual review",
                "recorded_at": _at(review),
            }
        )
        start = max(first, domain.period_of(e.hire_date))
        enrolments.append({"employee_id": e.id, "plan_id": by_code["MEAL"], "start_period": start})
        for code, share in (("TRANSPORT", 0.6), ("HEALTH", 0.7), ("PENSION", 0.3)):
            if rng.random() < share:
                enrolments.append(
                    {"employee_id": e.id, "plan_id": by_code[code], "start_period": start}
                )
        if rng.random() < 0.85:
            amount = comp.annual_base * comp.bonus_target_pct / 100 * Decimal(rng.uniform(0.6, 1.2))
            bonuses.append(
                {
                    "employee_id": e.id,
                    "period": f"{year:04d}-03",
                    "amount": _round_to(amount, 100),
                    "reason": "Annual bonus",
                    "created_at": _at(date(year, 3, 1)),
                }
            )
        roll = rng.random()
        if roll < 0.08:
            deductions.append(
                {
                    "employee_id": e.id,
                    "kind": "union_fee",
                    "monthly_amount": Decimal("250.00"),
                    "start_period": first,
                    "end_period": None,
                }
            )
        elif roll < 0.10:
            begin = f"{year:04d}-{rng.randint(1, 7):02d}"
            window = _advance_window(e, begin)
            if window is not None:  # the draw above is made either way, so later draws stay put
                deductions.append(
                    {
                        "employee_id": e.id,
                        "kind": "advance",
                        "monthly_amount": Decimal("5000.00"),
                        "start_period": window[0],
                        "end_period": window[1],
                    }
                )
        accounts.append(
            {
                "employee_id": e.id,
                "iban": _iban(rng),
                "holder_name": f"{e.first_name} {e.last_name}",
                "updated_at": _at(e.hire_date),
            }
        )

    for model, rows in (
        (HrPayChange, pay_rows),
        (HrBenefitEnrollment, enrolments),
        (HrBonus, bonuses),
        (HrDeduction, deductions),
        (HrBankAccount, accounts),
    ):
        if rows:
            db.execute(insert(model), rows)

    _pending_bank_changes(db, rng, employees, year)
    _approved_runs(db, first, SEED_RUN_COUNT)


def _advance_window(e: HrEmployee, begin: str) -> tuple[str, str] | None:
    """Three months of salary advance, kept inside months the person works in full.

    The run cuts the base pay of a part month. A fixed 5,000 advance taken from a one-day
    month (hired on the 30th, or leaving on the 1st, as the ``--history`` seed produces)
    would make the net pay negative, and the run refuses that. None when no full month is left.
    """
    start = begin
    end = domain.add_months(begin, 2)
    hired = domain.period_of(e.hire_date)
    first_full = hired if e.hire_date.day == 1 else domain.add_months(hired, 1)
    start = max(start, first_full)
    if e.termination_date is not None:
        end = min(end, domain.add_months(domain.period_of(e.termination_date), -1))
    return (start, end) if start <= end else None


def _pending_bank_changes(
    db: Session, rng: random.Random, employees: Sequence[HrEmployee], year: int
) -> None:
    """Two fictional employees and the HR specialist (four-eyes demo) wait for HR."""
    picks = [e for e in employees if e.work_email.startswith("selin.aydin@")]
    others = [e for e in employees if not e.work_email.startswith(("selin.", "deniz."))]
    picks += rng.sample(others[10:], k=min(2, len(others[10:])))
    for i, e in enumerate(picks):
        db.add(
            HrBankChange(
                employee_id=e.id,
                iban=_iban(rng),
                holder_name=f"{e.first_name} {e.last_name}",
                status="pending",
                requested_by_user_id=None,
                requested_at=_at(date(year, 11, 1) + timedelta(days=i)),
            )
        )
    db.flush()


def _approved_runs(db: Session, first: str, count: int) -> None:
    repo = PayrollRepository(db)
    for i in range(count):
        period = domain.add_months(first, i)
        done = _at(domain.period_end(period))
        run = HrPayrollRun(
            period=period,
            status=domain.DRAFT,
            version=1,
            created_at=done,
            employee_count=0,
            total_gross=Decimal(0),
            total_net=Decimal(0),
            total_employer_cost=Decimal(0),
        )
        db.add(run)
        db.flush()
        slips, lines, paid_weeks = compute_run(repo, period, run.id)
        repo.replace_payslips(run.id, slips, lines)
        repo.replace_paid_weeks(run.id, paid_weeks)
        repo.link_bonuses(period, run.id)
        run.status = domain.APPROVED
        run.calculated_at = done
        run.approved_at = done
        run.employee_count = len(slips)
        run.total_gross = sum((s["gross"] for s in slips), Decimal(0))
        run.total_net = sum((s["net"] for s in slips), Decimal(0))
        run.total_employer_cost = sum((s["employer_cost"] for s in slips), Decimal(0))
        db.flush()
