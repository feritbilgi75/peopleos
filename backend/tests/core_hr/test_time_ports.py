"""The time ports other modules use: ``TimeFacts`` and ``AbsenceRecords`` (plan section 8)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import delete, select

from app.modules.core_hr.attendance.models import HrAbsence, HrTimesheet
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from tests.conftest import Ctx
from tests.core_hr.test_time_support import wipe_time

NOW = datetime(2026, 11, 24, tzinfo=UTC)


def add_absence(db, emp: int, kind: str, start: date, end: date, days: int) -> None:  # type: ignore[no-untyped-def]
    db.add(
        HrAbsence(
            employee_id=emp,
            kind=kind,
            start_date=start,
            end_date=end,
            days=Decimal(days),
            recorded_at=NOW,
        )
    )


def add_sheet(db, emp: int, week: int, status: str, overtime: int) -> None:  # type: ignore[no-untyped-def]
    db.add(
        HrTimesheet(
            employee_id=emp,
            iso_year=2026,
            iso_week=week,
            status=status,
            total_minutes=2700 + overtime,
            overtime_minutes=overtime,
        )
    )


def department_of(ctx: Ctx, emp: int) -> int:
    with ctx.db() as db:
        return db.execute(select(HrEmployee.department_id).where(HrEmployee.id == emp)).scalar_one()


def test_time_facts_absences_overlapping_a_range(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", "manager", absences=True)
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    with ctx.db() as db, db.begin():
        add_absence(db, ayla, "sick", date(2026, 10, 26), date(2026, 10, 27), 2)
        add_absence(db, mert, "unpaid", date(2026, 11, 2), date(2026, 11, 2), 1)
        add_absence(db, ayla, "leave", date(2026, 10, 29), date(2026, 11, 3), 4)
    port = ctx.client.app.state.container.ports.time_facts
    with ctx.db() as db:
        ours = [
            f
            for f in port(db).absences(date(2026, 10, 27), date(2026, 10, 30))
            if f.employee_id in (ayla, mert)
        ]
    assert [(f.kind, f.start_date) for f in ours] == [
        ("sick", date(2026, 10, 26)),  # ends on 27 Oct, so it overlaps the range
        ("leave", date(2026, 10, 29)),
    ]
    assert ours[0].department_id == department_of(ctx, ayla)
    assert ours[0].days == Decimal(2)


def test_time_facts_overtime_counts_approved_weeks_only(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        add_sheet(db, ayla, 44, "approved", 200)  # week 44 ends on 1 Nov: before the range
        add_sheet(db, ayla, 45, "approved", 120)
        add_sheet(db, ayla, 46, "submitted", 300)  # not decided yet
        add_sheet(db, ayla, 47, "approved", 60)
        add_sheet(db, ayla, 48, "approved", 90)  # after the range
        add_sheet(db, ayla, 49, "approved", 0)  # no overtime
    with ctx.db() as db:
        # 2 Nov 2026 is in week 45; 20 Nov 2026 is in week 47.
        rows = [
            r
            for r in ctx.client.app.state.container.ports.time_facts(db).overtime(
                date(2026, 11, 2), date(2026, 11, 20)
            )
            if r.employee_id == ayla
        ]
    assert [(r.iso_week, r.overtime_minutes) for r in rows] == [(45, 120), (47, 60)]
    assert rows[0].iso_year == 2026
    assert rows[0].department_id == department_of(ctx, ayla)


def test_time_facts_leave_usage_matches_balances(ctx: Ctx) -> None:
    with ctx.db() as db:
        usage = ctx.client.app.state.container.ports.time_facts(db).leave_usage(2026)
        stored = (
            db.execute(select(HrLeaveBalance).where(HrLeaveBalance.year == 2026)).scalars().all()
        )
        assert len(usage) == len(stored) == 40 * 3
        assert {(u.employee_id, u.leave_type): u.used_days for u in usage} == {
            (b.employee_id, b.leave_type): b.used_days for b in stored
        }
        assert ctx.client.app.state.container.ports.time_facts(db).leave_usage(2031) == []


def test_monthly_absence_splits_months_and_planned_from_unplanned(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        db.execute(delete(HrAbsence).where(HrAbsence.employee_id == ayla))
        # Thu 29 Oct to Tue 3 Nov: 2 working days in October, 2 in November.
        add_absence(db, ayla, "leave", date(2026, 10, 29), date(2026, 11, 3), 4)
        add_absence(db, ayla, "sick", date(2026, 11, 10), date(2026, 11, 11), 2)
        add_absence(db, ayla, "unexcused", date(2026, 11, 12), date(2026, 11, 12), 1)
        add_absence(db, ayla, "unpaid", date(2026, 11, 16), date(2026, 11, 16), 1)
        add_absence(db, ayla, "sick", date(2026, 11, 28), date(2026, 11, 29), 1)  # weekend: no day
    port = ctx.client.app.state.container.ports.absence

    def month_rows(start: date, end: date) -> dict[date, tuple[Decimal, Decimal]]:
        with ctx.db() as db:
            return {
                r.month: (r.planned_days, r.unplanned_days)
                for r in port(db).monthly_absence(start=start, end=end)
                if r.employee_id == ayla
            }

    assert month_rows(date(2026, 10, 1), date(2026, 11, 30)) == {
        date(2026, 10, 1): (Decimal(2), Decimal(0)),
        date(2026, 11, 1): (Decimal(3), Decimal(3)),  # leave 2 + unpaid 1; sick 2 + unexcused 1
    }
    # Days outside the asked range are not counted (the absence started in October).
    assert month_rows(date(2026, 11, 1), date(2026, 11, 2)) == {
        date(2026, 11, 1): (Decimal(1), Decimal(0))
    }
    assert month_rows(date(2025, 1, 1), date(2025, 3, 31)) == {}


def test_monthly_absence_lists_every_employee_with_absence(ctx: Ctx) -> None:
    with ctx.db() as db:
        rows = ctx.client.app.state.container.ports.absence(db).monthly_absence(
            start=date(2025, 1, 1), end=date(2026, 12, 31)
        )
    assert len({r.employee_id for r in rows}) > 30  # nearly all 40 people have history
    assert all(r.month.day == 1 for r in rows)
    assert all(r.planned_days + r.unplanned_days > 0 for r in rows)
    assert rows == sorted(rows, key=lambda r: (r.employee_id, r.month))
