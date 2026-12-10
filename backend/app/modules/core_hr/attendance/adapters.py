"""SQL adapters for the time ports (MODULE1_PLAN.md section 8).

``SqlTimeFacts`` and ``SqlAbsenceRecords`` are read-only and carry no authorization: the
consuming module applies its own policy and group-size rules. Wired in ``app/container.py``.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.modules.core_hr.attendance import domain as rules
from app.modules.core_hr.attendance.models import HrAbsence, HrTimesheet
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from app.modules.core_hr.ports import (
    AbsenceFactDTO,
    LeaveBalanceDTO,
    MonthlyAbsenceDTO,
    OvertimeFactDTO,
)

# Booked or arranged absence counts as planned. Illness and no-shows count as unplanned.
PLANNED_KINDS = frozenset({"leave", "unpaid"})


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


class SqlTimeFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def absences(self, start: date, end: date) -> list[AbsenceFactDTO]:
        """Absence records that overlap ``[start, end]``, as stored (days are not clipped)."""
        rows = self._db.execute(
            select(HrAbsence, HrEmployee.department_id)
            .join(HrEmployee, HrEmployee.id == HrAbsence.employee_id)
            .where(HrAbsence.start_date <= end, HrAbsence.end_date >= start)
            .order_by(HrAbsence.start_date, HrAbsence.id)
        ).all()
        return [
            AbsenceFactDTO(a.employee_id, dept, a.kind, a.start_date, a.end_date, a.days)
            for a, dept in rows
        ]

    def overtime(self, start: date, end: date) -> list[OvertimeFactDTO]:
        """Approved weeks with overtime, for ISO weeks that overlap ``[start, end]``."""
        sy, sw = rules.week_of(start)
        ey, ew = rules.week_of(end)
        rows = self._db.execute(
            select(HrTimesheet, HrEmployee.department_id)
            .join(HrEmployee, HrEmployee.id == HrTimesheet.employee_id)
            .where(
                HrTimesheet.status == "approved",
                HrTimesheet.overtime_minutes > 0,
                or_(
                    HrTimesheet.iso_year > sy,
                    and_(HrTimesheet.iso_year == sy, HrTimesheet.iso_week >= sw),
                ),
                or_(
                    HrTimesheet.iso_year < ey,
                    and_(HrTimesheet.iso_year == ey, HrTimesheet.iso_week <= ew),
                ),
            )
            .order_by(HrTimesheet.iso_year, HrTimesheet.iso_week, HrTimesheet.employee_id)
        ).all()
        return [
            OvertimeFactDTO(t.employee_id, dept, t.iso_year, t.iso_week, t.overtime_minutes)
            for t, dept in rows
        ]

    def leave_usage(self, year: int) -> list[LeaveBalanceDTO]:
        rows = self._db.execute(
            select(HrLeaveBalance)
            .where(HrLeaveBalance.year == year)
            .order_by(HrLeaveBalance.employee_id, HrLeaveBalance.leave_type)
        ).scalars()
        return [
            LeaveBalanceDTO(r.employee_id, r.leave_type, r.year, r.entitled_days, r.used_days)
            for r in rows
        ]


class SqlAbsenceRecords:
    """Working days of absence per employee and month, split into planned and unplanned."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]:
        rows = self._db.execute(
            select(
                HrAbsence.employee_id, HrAbsence.kind, HrAbsence.start_date, HrAbsence.end_date
            ).where(HrAbsence.start_date <= end, HrAbsence.end_date >= start)
        ).all()
        planned: dict[tuple[int, date], int] = {}
        unplanned: dict[tuple[int, date], int] = {}
        weekdays: dict[tuple[date, date], int] = {}  # memo of working_days_between

        def working_days(first: date, final: date) -> int:
            count = weekdays.get((first, final))
            if count is None:
                count = weekdays[(first, final)] = rules.working_days_between(first, final)
            return count

        for employee_id, kind, a_start, a_end in rows:
            target = planned if kind in PLANNED_KINDS else unplanned
            month = _month_start(max(a_start, start))
            last = min(a_end, end)
            if month == _month_start(last):
                # Fast path (most rows): the clipped span lies in one month, so the loop
                # below would run once with first = max(a_start, start), final = last.
                days = working_days(max(a_start, start), last)
                if days:
                    target[(employee_id, month)] = target.get((employee_id, month), 0) + days
                continue
            while month <= last:
                first = max(a_start, start, month)
                final = min(a_end, end, _next_month(month) - timedelta(days=1))
                days = working_days(first, final)
                if days:
                    target[(employee_id, month)] = target.get((employee_id, month), 0) + days
                month = _next_month(month)
        keys = sorted(set(planned) | set(unplanned))
        return [
            MonthlyAbsenceDTO(
                employee_id=e,
                month=m,
                planned_days=Decimal(planned.get((e, m), 0)),
                unplanned_days=Decimal(unplanned.get((e, m), 0)),
            )
            for e, m in keys
        ]
