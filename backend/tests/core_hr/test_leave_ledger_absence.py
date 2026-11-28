"""Booked leave becomes an absence record when the caller gives dates (integration fix)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.modules.core_hr.adapters import SqlLeaveLedger
from app.modules.core_hr.attendance.adapters import SqlAbsenceRecords
from app.modules.core_hr.attendance.models import HrAbsence
from tests.conftest import Ctx


def _absences(ctx: Ctx, employee_id: int, since: date) -> list[HrAbsence]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(HrAbsence)
                .where(HrAbsence.employee_id == employee_id, HrAbsence.start_date >= since)
                .order_by(HrAbsence.id)
            ).scalars()
        )


def test_dated_sick_booking_is_unplanned_and_annual_booking_is_planned(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        book = SqlLeaveLedger(db).book
        book(
            ayla, "sick", 2026, Decimal(2), start_date=date(2026, 12, 7), end_date=date(2026, 12, 8)
        )
        book(
            ayla,
            "annual",
            2026,
            Decimal(2),
            start_date=date(2026, 12, 14),
            end_date=date(2026, 12, 15),
        )
    rows = _absences(ctx, ayla, date(2026, 12, 1))
    assert [(r.kind, float(r.days)) for r in rows] == [("sick", 2.0), ("leave", 2.0)]
    with ctx.db() as db:
        month = [
            a
            for a in SqlAbsenceRecords(db).monthly_absence(
                start=date(2026, 12, 1), end=date(2026, 12, 31)
            )
            if a.employee_id == ayla
        ]
    assert [(float(a.unplanned_days), float(a.planned_days)) for a in month] == [(2.0, 2.0)]


def test_booking_without_dates_only_changes_the_balance(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    before = _absences(ctx, ayla, date(2000, 1, 1))
    with ctx.db() as db, db.begin():
        SqlLeaveLedger(db).book(ayla, "annual", 2026, Decimal(1))
    assert len(_absences(ctx, ayla, date(2000, 1, 1))) == len(before)


def test_overlap_with_an_existing_absence_is_not_counted_twice(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        SqlLeaveLedger(db).book(
            ayla, "sick", 2026, Decimal(2), start_date=date(2026, 12, 7), end_date=date(2026, 12, 8)
        )
        SqlLeaveLedger(db).book(
            ayla, "sick", 2026, Decimal(1), start_date=date(2026, 12, 8), end_date=date(2026, 12, 8)
        )
    assert len(_absences(ctx, ayla, date(2026, 12, 1))) == 1
    with ctx.db() as db:  # the balance still shows both bookings
        from app.modules.core_hr.models import HrLeaveBalance

        used = db.execute(
            select(HrLeaveBalance.used_days).where(
                HrLeaveBalance.employee_id == ayla, HrLeaveBalance.leave_type == "sick"
            )
        ).scalar_one()
    assert used >= 3
