"""Late overtime is brought forward (FR-PAY-009).

A week whose own month was already approved (locked) when the week was approved is paid by
the next open run, once, as an ``OVERTIME_BF`` line. The frozen clock is 24 Nov 2026 and the
seed approves every run up to 2026-10. Ayla starts from the clean slate of
``test_payroll_time``: 45,000 a month from 1 Nov. For the rate test her October pay is set to
37,500 a month (250 per overtime hour at 1.5x), so a late October week shows which month's
rate was used. Rates are fictional.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.modules.core_hr import events
from app.modules.core_hr.attendance.models import HrTimesheet
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import (
    HrOvertimePaidWeek,
    HrPayChange,
    HrPayrollRun,
    HrPayslip,
)
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx
from tests.core_hr.test_payroll_time import (
    BASE,
    add_week,
    calculate,
    clean_slate,
    earnings,
    slip_of,
)

NOW = datetime(2026, 11, 24, 12, tzinfo=UTC)
LATE_OCT = ("OVERTIME_BF", "Overtime brought forward (week of 2026-10-19), 3:00 h at 1.5x")


def slate(ctx: Ctx, hr: TestClient) -> int:
    """Clean slate, plus: none of Ayla's weeks is recorded as paid, and October pays 37,500."""
    ayla = clean_slate(ctx, hr)
    with ctx.db() as db, db.begin():
        # Her timesheets are gone, so their paid records go too.
        db.execute(delete(HrOvertimePaidWeek).where(HrOvertimePaidWeek.employee_id == ayla))
        db.add(
            HrPayChange(
                employee_id=ayla,
                effective_from=date(2026, 10, 1),
                annual_base=D("450000.00"),
                pay_grade="E1",
                bonus_target_pct=D("0.00"),
                reason="Test rate",
                recorded_at=NOW,
            )
        )
    return ayla


def run_of(ctx: Ctx, hr: TestClient, period: str) -> dict:
    r = ctx.post(hr, f"{BASE}/runs", {"period": period})
    assert r.status_code == 201, r.text
    return calculate(ctx, hr, r.json()["id"])


def approve(ctx: Ctx, admin: TestClient, run: dict) -> None:
    r = ctx.post(admin, f"{BASE}/runs/{run['id']}/approve", {"version": run["version"]})
    assert r.status_code == 200, r.text


def run_id_of(ctx: Ctx, period: str) -> int:
    with ctx.db() as db:
        return db.execute(select(HrPayrollRun.id).where(HrPayrollRun.period == period)).scalar_one()


def paid(ctx: Ctx, employee_id: int) -> list[tuple[str, date, bool]]:
    with ctx.db() as db:
        rows = db.execute(
            select(
                HrPayrollRun.period,
                HrOvertimePaidWeek.week_start,
                HrOvertimePaidWeek.brought_forward,
            )
            .join(HrPayrollRun, HrPayrollRun.id == HrOvertimePaidWeek.run_id)
            .where(HrOvertimePaidWeek.employee_id == employee_id)
            .order_by(HrOvertimePaidWeek.week_start)
        ).all()
    return [(p, w, bf) for p, w, bf in rows]


def bf_lines(slip: dict) -> list[tuple[str, str, str]]:
    return [e for e in earnings(slip) if e[0] == "OVERTIME_BF"]


def test_week_approved_after_the_lock_is_paid_once_next_month(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = slate(ctx, hr_specialist)
    add_week(ctx, ayla, 43, 180)  # Mon 19 Oct, Thursday 22 Oct: October is already approved
    add_week(ctx, ayla, 46, 120)  # November's own week
    run = run_of(ctx, hr_specialist, "2026-11")
    slip = slip_of(ctx, hr_specialist, run["id"], ayla)
    # Hand-worked: own week 45,000 / 225 x 1.5 = 300/h x 2 h = 600. The late week uses
    # October's rate: 37,500 / 225 x 1.5 = 250/h x 3 h = 750.
    assert earnings(slip) == [
        ("BASE", "Base pay", "45000.00"),
        ("OVERTIME", "Overtime, 2:00 h at 1.5x", "600.00"),
        (*LATE_OCT, "750.00"),
    ]
    assert slip["gross"] == "46350.00"
    assert paid(ctx, ayla) == [
        ("2026-11", date(2026, 10, 19), True),
        ("2026-11", date(2026, 11, 9), False),
    ]
    # Calculating the draft again pays the late week once, not twice.
    again = calculate(ctx, hr_specialist, run["id"])
    slip2 = slip_of(ctx, hr_specialist, again["id"], ayla)
    assert bf_lines(slip2) == [(*LATE_OCT, "750.00")] and slip2["gross"] == "46350.00"
    assert again["total_gross"] == run["total_gross"]
    assert len(paid(ctx, ayla)) == 2


def test_the_next_approved_run_does_not_pay_it_again(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = slate(ctx, hr_specialist)
    add_week(ctx, ayla, 43, 180)
    nov = run_of(ctx, hr_specialist, "2026-11")
    approve(ctx, hr_admin, nov)
    dec = run_of(ctx, hr_specialist, "2026-12")
    assert bf_lines(slip_of(ctx, hr_specialist, dec["id"], ayla)) == []
    approve(ctx, hr_admin, dec)
    jan = run_of(ctx, hr_specialist, "2027-01")
    assert bf_lines(slip_of(ctx, hr_specialist, jan["id"], ayla)) == []
    assert paid(ctx, ayla) == [("2026-11", date(2026, 10, 19), True)]


def test_a_week_late_for_november_goes_to_december_not_also_to_january(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = slate(ctx, hr_specialist)
    nov = run_of(ctx, hr_specialist, "2026-11")
    approve(ctx, hr_admin, nov)
    add_week(ctx, ayla, 47, 60)  # Thursday 19 Nov, approved after November was locked
    nov_slip = slip_of(ctx, hr_specialist, nov["id"], ayla)
    dec = run_of(ctx, hr_specialist, "2026-12")
    late_nov = (
        "OVERTIME_BF",
        "Overtime brought forward (week of 2026-11-16), 1:00 h at 1.5x",
        "300.00",  # November's rate: 300/h x 1 h
    )
    assert bf_lines(slip_of(ctx, hr_specialist, dec["id"], ayla)) == [late_nov]
    # January is another year, so it may be calculated while December is still open.
    # December has claimed the week, so January does not pay it too.
    jan = run_of(ctx, hr_specialist, "2027-01")
    assert bf_lines(slip_of(ctx, hr_specialist, jan["id"], ayla)) == []
    approve(ctx, hr_admin, dec)
    jan2 = calculate(ctx, hr_specialist, jan["id"])
    assert bf_lines(slip_of(ctx, hr_specialist, jan2["id"], ayla)) == []
    # The locked November payslip did not change.
    assert slip_of(ctx, hr_specialist, nov["id"], ayla) == nov_slip


def test_locked_old_run_does_not_change(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = slate(ctx, hr_specialist)
    oct_id = run_id_of(ctx, "2026-10")
    before = slip_of(ctx, hr_specialist, oct_id, ayla)
    add_week(ctx, ayla, 43, 180)
    again = ctx.post(hr_specialist, f"{BASE}/runs/{oct_id}/calculate")
    assert again.status_code == 409 and again.json()["error"]["code"] == "run_locked"
    run_of(ctx, hr_specialist, "2026-11")
    assert slip_of(ctx, hr_specialist, oct_id, ayla) == before
    assert not any(code == "OVERTIME_BF" for code, _, _ in earnings(before))


def test_too_old_week_is_listed_and_not_paid(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = slate(ctx, hr_specialist)
    with ctx.db() as db, db.begin():
        # A locked October 2025, older than the twelve months a November 2026 run reaches.
        db.add(
            HrPayrollRun(
                period="2025-10",
                status=domain.APPROVED,
                version=1,
                created_at=NOW,
                approved_at=NOW,
            )
        )
    with ctx.db() as db, db.begin():
        db.add(  # ISO 2025 week 42: Mon 13 Oct, Thursday 16 Oct 2025
            HrTimesheet(
                employee_id=ayla,
                iso_year=2025,
                iso_week=42,
                status="approved",
                total_minutes=45 * 60 + 120,
                overtime_minutes=120,
            )
        )
    run = run_of(ctx, hr_specialist, "2026-11")
    assert bf_lines(slip_of(ctx, hr_specialist, run["id"], ayla)) == []
    detail = hr_specialist.get(f"{BASE}/runs/{run['id']}")
    assert detail.status_code == 200
    listed = [n for n in detail.json()["overtime_not_paid"] if n["employee_id"] == ayla]
    assert listed == [
        {
            "employee_id": ayla,
            "employee_number": listed[0]["employee_number"],
            "employee_name": listed[0]["employee_name"],
            "week_start": "2025-10-13",
            "reason": "too_old",
        }
    ]
    assert paid(ctx, ayla) == []


def test_brought_forward_limit_is_twelve_months() -> None:
    assert domain.BROUGHT_FORWARD_MONTHS == 12
    assert domain.late_week_status("2026-11", "2026-11") is None  # its own run pays it
    assert domain.late_week_status("2026-12", "2026-11") is None
    assert domain.late_week_status("2026-10", "2026-11") == domain.PAY_LATE
    assert domain.late_week_status("2025-11", "2026-11") == domain.PAY_LATE  # 12 months back
    assert domain.late_week_status("2025-10", "2026-11") == domain.TOO_OLD


def test_carry_needs_payroll_rights_and_audit_holds_no_pay(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient, manager: TestClient
) -> None:
    ayla = slate(ctx, hr_specialist)
    add_week(ctx, ayla, 43, 180)
    created = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2026-11"}).json()
    for client in (employee, manager):
        assert ctx.post(client, f"{BASE}/runs/{created['id']}/calculate").status_code == 403
        r = client.get(f"{BASE}/runs/{created['id']}")
        assert r.status_code == 403 and "overtime_not_paid" not in r.text
    run = calculate(ctx, hr_specialist, created["id"])
    with ctx.db() as db:
        event = db.execute(
            select(AuditEventRow)
            .where(AuditEventRow.event_type == events.PAYROLL_CALCULATED)
            .order_by(AuditEventRow.id.desc())
            .limit(1)
        ).scalar_one()
    assert event.target == f"payroll_run:{run['id']}"
    assert event.details["brought_forward_weeks"] >= 1
    assert set(event.details) == {"period", "employee_count", "version", "brought_forward_weeks"}
    assert "750" not in str(event.details)


def test_unique_week_key_refuses_a_second_payment(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two runs that read at the same moment both see the week as unclaimed. The unique
    (employee, week) key makes the second one fail instead of paying twice."""
    ayla = slate(ctx, hr_specialist)
    nov = run_of(ctx, hr_specialist, "2026-11")
    approve(ctx, hr_admin, nov)
    add_week(ctx, ayla, 47, 60)
    dec = run_of(ctx, hr_specialist, "2026-12")
    assert len(bf_lines(slip_of(ctx, hr_specialist, dec["id"], ayla))) == 1
    # January reads as if December's claim were not there yet (a concurrent reader).
    original = PayrollRepository.unclaimed_overtime_weeks
    week = (ayla, 2026, 47, 60)

    def stale(self: PayrollRepository, run_id: int | None) -> list[tuple[int, int, int, int]]:
        rows = original(self, run_id)
        return rows if week in rows else [*rows, week]

    monkeypatch.setattr(PayrollRepository, "unclaimed_overtime_weeks", stale)
    created = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2027-01"}).json()
    r = ctx.post(hr_specialist, f"{BASE}/runs/{created['id']}/calculate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "overtime_claimed"
    with ctx.db() as db:
        slips = db.execute(select(HrPayslip.id).where(HrPayslip.run_id == created["id"])).all()
    assert slips == []  # nothing of the failed calculation was kept
    assert paid(ctx, ayla) == [("2026-12", date(2026, 11, 16), True)]
    # And the database itself refuses a second row for the same week.
    with ctx.db() as db, pytest.raises(IntegrityError), db.begin():
        db.add(
            HrOvertimePaidWeek(
                employee_id=ayla,
                week_start=date(2026, 11, 16),
                iso_year=2026,
                iso_week=47,
                run_id=created["id"],
                overtime_minutes=60,
                brought_forward=True,
            )
        )
