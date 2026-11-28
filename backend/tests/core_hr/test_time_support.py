"""Helpers shared by the Module 1 time tests (no tests live here).

The seed gives the demo people eight weeks of hours and a few flexible arrangements. Tests
that need an empty calendar call ``wipe_time`` first, so they do not depend on the date the
suite runs on. The frozen clock is Tuesday 24 Nov 2026, ISO week 2026-W48.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.modules.core_hr.attendance.models import (
    HrAbsence,
    HrFlexArrangement,
    HrLeaveEntry,
    HrTimeEntry,
    HrTimesheet,
)
from app.modules.core_hr.models import HrLeaveBalance
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/hr"
WEEK = "2026-W48"  # Mon 23 Nov to Sun 29 Nov 2026; the frozen clock is Tue 24 Nov
PAST_WEEK = "2026-W46"  # Mon 9 Nov to Sun 15 Nov


def wipe_time(ctx: Ctx, *roles: str, absences: bool = False) -> None:
    ids = [ctx.employee_id(r) for r in roles]
    with ctx.db() as db, db.begin():
        db.execute(delete(HrTimeEntry).where(HrTimeEntry.employee_id.in_(ids)))
        db.execute(delete(HrTimesheet).where(HrTimesheet.employee_id.in_(ids)))
        db.execute(delete(HrFlexArrangement).where(HrFlexArrangement.employee_id.in_(ids)))
        if absences:
            db.execute(delete(HrAbsence).where(HrAbsence.employee_id.in_(ids)))


def set_clock(ctx: Ctx, year: int, month: int, day: int, hour: int = 9, minute: int = 0) -> None:
    ctx.clock._now = datetime(year, month, day, hour, minute, tzinfo=UTC)  # type: ignore[attr-defined]


def add_entry(ctx: Ctx, c: TestClient, day: str, start: str, end: str):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/time/entries", {"work_date": day, "start": start, "end": end})


def fill_week(ctx: Ctx, c: TestClient, monday: date, span_end: str = "18:54") -> None:
    """Five days 09:00 to ``span_end``. The default 09:54 span minus the break gives 564 minutes
    a day, so five days are 47 hours (2,820 minutes)."""
    for offset in range(5):
        day = date.fromordinal(monday.toordinal() + offset).isoformat()
        r = add_entry(ctx, c, day, "09:00", span_end)
        assert r.status_code == 201, r.text


def week_of(c: TestClient, employee_id: int, week: str = WEEK) -> dict:
    r = c.get(f"{API}/time/timesheets/{employee_id}", params={"week": week})
    assert r.status_code == 200, r.text
    return r.json()


def denials(ctx: Ctx) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == "access.denied")
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def balance(ctx: Ctx, role: str, leave_type: str, year: int = 2026) -> HrLeaveBalance:
    with ctx.db() as db:
        return db.execute(
            select(HrLeaveBalance).where(
                HrLeaveBalance.employee_id == ctx.employee_id(role),
                HrLeaveBalance.leave_type == leave_type,
                HrLeaveBalance.year == year,
            )
        ).scalar_one()


def set_balance(
    ctx: Ctx, role: str, leave_type: str, entitled: int, used: int, year: int = 2026
) -> None:
    """Set a balance and its ledger lines together, so the ledger invariant keeps holding."""
    emp = ctx.employee_id(role)
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrLeaveBalance)
            .where(
                HrLeaveBalance.employee_id == emp,
                HrLeaveBalance.leave_type == leave_type,
                HrLeaveBalance.year == year,
            )
            .values(entitled_days=Decimal(entitled), used_days=Decimal(used))
        )
        db.execute(
            delete(HrLeaveEntry).where(
                HrLeaveEntry.employee_id == emp,
                HrLeaveEntry.leave_type == leave_type,
                HrLeaveEntry.year == year,
            )
        )
        now = datetime(year, 1, 1, tzinfo=UTC)
        base = {
            "employee_id": emp,
            "leave_type": leave_type,
            "year": year,
            "source": "adjustment",
            "reason": "opening balance",
            "created_at": now,
        }
        db.add(HrLeaveEntry(delta_days=Decimal(entitled), **base))
        if used:
            db.add(HrLeaveEntry(delta_days=Decimal(-used), **base))
