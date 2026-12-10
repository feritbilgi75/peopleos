"""Payroll reads approved time (FR-PAY-009): overtime pay, part-month base, unpaid days.

The frozen clock is 24 Nov 2026 and the seed approves every run up to 2026-10, so these
tests calculate 2026-11. Ayla (the demo employee) gets a clean slate first: pay of 540,000 a
year from 1 Nov (45,000 a month, 300 per overtime hour at 1.5x), and no seeded timesheets,
unpaid days, bonuses, deductions or benefits. Rates are fictional.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal as D

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.modules.core_hr.attendance.models import HrAbsence, HrTimeEntry, HrTimesheet
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.payroll.models import (
    HrBenefitEnrollment,
    HrBonus,
    HrDeduction,
    HrPayslip,
)
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

BASE = "/api/v1/hr/payroll"
NOW = datetime(2026, 11, 24, 12, tzinfo=UTC)


def clean_slate(ctx: Ctx, hr: TestClient) -> int:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        db.execute(delete(HrTimeEntry).where(HrTimeEntry.employee_id == ayla))
        db.execute(delete(HrTimesheet).where(HrTimesheet.employee_id == ayla))
        db.execute(delete(HrAbsence).where(HrAbsence.employee_id == ayla))
        db.execute(delete(HrDeduction).where(HrDeduction.employee_id == ayla))
        db.execute(delete(HrBenefitEnrollment).where(HrBenefitEnrollment.employee_id == ayla))
        db.execute(delete(HrBonus).where(HrBonus.employee_id == ayla, HrBonus.period == "2026-11"))
    pay = {
        "effective_from": "2026-11-01",
        "annual_base": "540000.00",
        "pay_grade": "E2",
        "bonus_target_pct": "8.00",
        "reason": "Review",
    }
    assert ctx.post(hr, f"{BASE}/employees/{ayla}/pay-changes", pay).status_code == 201
    return ayla


def add_week(
    ctx: Ctx, employee_id: int, iso_week: int, overtime: int, status: str = "approved"
) -> None:
    with ctx.db() as db, db.begin():
        db.add(
            HrTimesheet(
                employee_id=employee_id,
                iso_year=2026,
                iso_week=iso_week,
                status=status,
                total_minutes=45 * 60 + overtime,
                overtime_minutes=overtime,
            )
        )


def add_unpaid(ctx: Ctx, employee_id: int, start: date, end: date, days: int) -> None:
    with ctx.db() as db, db.begin():
        db.add(
            HrAbsence(
                employee_id=employee_id,
                kind="unpaid",
                start_date=start,
                end_date=end,
                days=D(days),
                recorded_at=NOW,
            )
        )


def run_nov(ctx: Ctx, hr: TestClient) -> dict:
    r = ctx.post(hr, f"{BASE}/runs", {"period": "2026-11"})
    assert r.status_code == 201, r.text
    return calculate(ctx, hr, r.json()["id"])


def calculate(ctx: Ctx, hr: TestClient, run_id: int) -> dict:
    r = ctx.post(hr, f"{BASE}/runs/{run_id}/calculate")
    assert r.status_code == 200, r.text
    return r.json()


def slip_of(ctx: Ctx, hr: TestClient, run_id: int, employee_id: int) -> dict:
    with ctx.db() as db:
        sid = db.execute(
            select(HrPayslip.id).where(
                HrPayslip.run_id == run_id, HrPayslip.employee_id == employee_id
            )
        ).scalar_one()
    r = hr.get(f"{BASE}/payslips/{sid}")
    assert r.status_code == 200, r.text
    return r.json()


def earnings(slip: dict) -> list[tuple[str, str, str]]:
    return [
        (ln["code"], ln["label"], ln["amount"]) for ln in slip["lines"] if ln["kind"] == "earning"
    ]


def test_no_overtime_leaves_the_payslip_unchanged(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    run = run_nov(ctx, hr_specialist)
    slip = slip_of(ctx, hr_specialist, run["id"], ayla)
    assert earnings(slip) == [("BASE", "Base pay", "45000.00")]
    assert slip["gross"] == "45000.00"


def test_approved_overtime_is_paid_as_its_own_line(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    before = run_nov(ctx, hr_specialist)
    add_week(ctx, ayla, 46, 180)  # Mon 9 Nov to Sun 15 Nov: 48 hours, 3 hours overtime
    after = calculate(ctx, hr_specialist, before["id"])
    slip = slip_of(ctx, hr_specialist, after["id"], ayla)
    # Hand-worked: 45,000 / 225 h = 200/h; x 1.5 = 300/h; 3 h = 900.
    assert earnings(slip) == [
        ("BASE", "Base pay", "45000.00"),
        ("OVERTIME", "Overtime, 3:00 h at 1.5x", "900.00"),
    ]
    assert slip["gross"] == "45900.00"
    assert slip["employee_ssi"] == "6426.00"  # 45,900 x 14%
    assert slip["employee_unemployment"] == "459.00"  # 45,900 x 1%
    assert slip["taxable_base"] == "39015.00"  # 45,900 - 6,426 - 459
    assert slip["stamp_tax"] == "348.38"  # 45,900 x 0.759%
    assert slip["employer_cost"] == "53932.50"  # 45,900 + 7,114.50 + 918
    net = D(slip["gross"]) - sum(
        D(slip[k]) for k in ("employee_ssi", "employee_unemployment", "income_tax", "stamp_tax")
    )
    assert slip["net"] == f"{net:.2f}"
    # Only Ayla changed: the run total grows by her overtime and nothing else.
    assert D(after["total_gross"]) - D(before["total_gross"]) == D("900.00")
    assert after["employee_count"] == before["employee_count"]


def test_overtime_counts_only_approved_weeks_of_the_period(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    # Thursday 29 Oct: an October week. October is already locked, so it is not November's
    # own overtime; it comes only as a brought-forward line (test_payroll_overtime_carry).
    add_week(ctx, ayla, 44, 60)
    add_week(ctx, ayla, 49, 60)  # Thursday 3 Dec: paid in December
    add_week(ctx, ayla, 45, 120, status="submitted")  # not approved yet
    add_week(ctx, ayla, 47, 90, status="rejected")
    run = run_nov(ctx, hr_specialist)
    codes = [c for c, _, _ in earnings(slip_of(ctx, hr_specialist, run["id"], ayla))]
    assert codes == ["BASE", "OVERTIME_BF"]
    # Two approved weeks of November add up.
    add_week(ctx, ayla, 46, 45)
    add_week(ctx, ayla, 48, 30)
    slip = slip_of(ctx, hr_specialist, calculate(ctx, hr_specialist, run["id"])["id"], ayla)
    assert ("OVERTIME", "Overtime, 1:15 h at 1.5x", "375.00") in earnings(slip)


def test_recalculation_with_overtime_gives_the_same_payslip(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    add_week(ctx, ayla, 46, 180)
    add_unpaid(ctx, ayla, date(2026, 11, 2), date(2026, 11, 3), 2)
    first = run_nov(ctx, hr_specialist)
    one = slip_of(ctx, hr_specialist, first["id"], ayla)
    second = calculate(ctx, hr_specialist, first["id"])
    two = slip_of(ctx, hr_specialist, second["id"], ayla)
    assert second["version"] == first["version"] + 1
    for key in ("employee_count", "total_gross", "total_net", "total_employer_cost"):
        assert second[key] == first[key]
    strip = ("id", "version")
    assert {k: v for k, v in one.items() if k not in strip} == {
        k: v for k, v in two.items() if k not in strip
    }


def test_approved_run_keeps_overtime_locked(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    add_week(ctx, ayla, 46, 180)
    run = run_nov(ctx, hr_specialist)
    r = ctx.post(hr_admin, f"{BASE}/runs/{run['id']}/approve", {"version": run["version"]})
    assert r.status_code == 200, r.text
    before = slip_of(ctx, hr_specialist, run["id"], ayla)
    # A week approved after the run is locked does not reach the locked payslip.
    add_week(ctx, ayla, 47, 240)
    again = ctx.post(hr_specialist, f"{BASE}/runs/{run['id']}/calculate")
    assert again.status_code == 409 and again.json()["error"]["code"] == "run_locked"
    pay = {
        "effective_from": "2026-11-15",
        "annual_base": "600000.00",
        "pay_grade": "E2",
        "bonus_target_pct": "8.00",
        "reason": "Late",
    }
    late = ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", pay)
    assert late.status_code == 409 and late.json()["error"]["code"] == "period_locked"
    after = slip_of(ctx, hr_specialist, run["id"], ayla)
    assert after["lines"] == before["lines"] and after["gross"] == before["gross"] == "45900.00"


def test_overtime_payslip_needs_payroll_rights(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient, manager: TestClient
) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    add_week(ctx, ayla, 46, 180)
    created = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2026-11"}).json()
    # Neither the employee nor a manager may calculate a run.
    for client in (employee, manager):
        r = ctx.post(client, f"{BASE}/runs/{created['id']}/calculate")
        assert r.status_code == 403
    run = calculate(ctx, hr_specialist, created["id"])
    with ctx.db() as db:
        sid = db.execute(
            select(HrPayslip.id).where(HrPayslip.run_id == run["id"], HrPayslip.employee_id == ayla)
        ).scalar_one()
    # A manager never reads pay, overtime included; the refusal is audited.
    r = manager.get(f"{BASE}/payslips/{sid}")
    assert r.status_code == 403 and "900" not in r.text
    with ctx.db() as db:
        denial = db.execute(
            select(AuditEventRow)
            .where(AuditEventRow.event_type == "access.denied")
            .order_by(AuditEventRow.id.desc())
            .limit(1)
        ).scalar_one()
    assert denial.target == f"payslip:{sid}"
    assert denial.details == {"reason": "not_owner_or_payroll"}
    # The owner does not see it before approval.
    assert employee.get(f"{BASE}/payslips/{sid}").status_code == 404


def test_part_month_and_unpaid_days_cut_the_base(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == ayla)
            .values(status="terminated", termination_date=date(2026, 11, 16))
        )
    add_unpaid(ctx, ayla, date(2026, 11, 2), date(2026, 11, 3), 2)  # Mon and Tue
    add_unpaid(ctx, ayla, date(2026, 11, 18), date(2026, 11, 19), 2)  # after she left
    run = run_nov(ctx, hr_specialist)
    slip = slip_of(ctx, hr_specialist, run["id"], ayla)
    # Employed 1 to 15 Nov: 45,000 x 15 / 30 = 22,500. Two unpaid days of 21 working days:
    # 45,000 x 2 / 21 = 4,285.714... Base 18,214.285... -> 18,214.29.
    assert earnings(slip) == [("BASE", "Base pay, 15 of 30 days, less 2 unpaid days", "18214.29")]
    assert slip["gross"] == "18214.29"


def test_mid_month_hire_is_paid_from_the_hire_date(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = clean_slate(ctx, hr_specialist)
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrEmployee).where(HrEmployee.id == ayla).values(hire_date=date(2026, 11, 21))
        )
    run = run_nov(ctx, hr_specialist)
    slip = slip_of(ctx, hr_specialist, run["id"], ayla)
    # 21 to 30 Nov: 45,000 x 10 / 30 = 15,000.
    assert earnings(slip) == [("BASE", "Base pay, 10 of 30 days", "15000.00")]
