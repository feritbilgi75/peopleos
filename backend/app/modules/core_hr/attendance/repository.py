"""Module 1 time, attendance and leave: repository (infrastructure).

All SQL for the slice lives here. ``LeaveBalanceStore`` is the single place that changes
``hr_leave_balance`` and writes the matching ``hr_leave_entry`` line in the same flush.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock, SystemClock
from app.modules.core_hr.attendance.models import (
    HrAbsence,
    HrFlexArrangement,
    HrLeaveEntry,
    HrTimeEntry,
    HrTimesheet,
)
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from app.modules.core_hr.ports import InsufficientLeave


class DuplicateRecord(Exception):
    """A unique constraint rejected a row (two requests raced, or a rule was already met)."""


class LeaveBalanceStore:
    """Changes a leave balance and appends the ledger line behind it.

    Positive delta grants days (``entitled_days``). Negative delta consumes days (``used_days``).
    The balance row is locked with ``FOR UPDATE`` so concurrent writers serialise (QA-REL-003).
    """

    def __init__(self, db: Session, clock: Clock | None = None) -> None:
        self._db = db
        self._clock = clock or SystemClock()

    def lock(self, employee_id: int, leave_type: str, year: int) -> HrLeaveBalance | None:
        return self._db.execute(
            select(HrLeaveBalance)
            .where(
                HrLeaveBalance.employee_id == employee_id,
                HrLeaveBalance.leave_type == leave_type,
                HrLeaveBalance.year == year,
            )
            .with_for_update()
        ).scalar_one_or_none()

    def _line(
        self,
        row: HrLeaveBalance,
        delta: Decimal,
        source: str,
        reference: str | None,
        reason: str | None,
        user_id: int | None,
    ) -> None:
        self._db.add(
            HrLeaveEntry(
                employee_id=row.employee_id,
                leave_type=row.leave_type,
                year=row.year,
                delta_days=delta,
                source=source,
                reference=reference,
                reason=reason,
                created_by_user_id=user_id,
                created_at=self._clock.now(),
            )
        )

    def consume(
        self,
        employee_id: int,
        leave_type: str,
        year: int,
        days: Decimal,
        *,
        source: str,
        reference: str | None = None,
        reason: str | None = None,
        user_id: int | None = None,
    ) -> HrLeaveBalance:
        row = self.lock(employee_id, leave_type, year)
        if row is None or row.used_days + days > row.entitled_days:
            raise InsufficientLeave(leave_type)
        row.used_days = row.used_days + days
        if days != 0:
            self._line(row, -days, source, reference, reason, user_id)
        self._db.flush()
        return row

    def set_balance(
        self,
        row: HrLeaveBalance,
        *,
        entitled: Decimal,
        used: Decimal,
        delta: Decimal,
        source: str,
        reason: str,
        user_id: int | None,
    ) -> None:
        """Write the new totals of a locked row and the ledger line that explains them."""
        row.entitled_days = entitled
        row.used_days = used
        self._line(row, delta, source, None, reason, user_id)
        self._db.flush()


class TimeRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- employees (same package, so the ORM model may be read here) ---

    def employee(self, employee_id: int) -> HrEmployee | None:
        return self._db.get(HrEmployee, employee_id)

    def employees(self, ids: Iterable[int]) -> dict[int, HrEmployee]:
        wanted = list(ids)
        if not wanted:
            return {}
        rows = self._db.execute(select(HrEmployee).where(HrEmployee.id.in_(wanted))).scalars()
        return {e.id: e for e in rows}

    def active_employees(self, department_id: int | None = None) -> list[HrEmployee]:
        q = select(HrEmployee).where(HrEmployee.status != "terminated")
        if department_id is not None:
            q = q.where(HrEmployee.department_id == department_id)
        return list(self._db.execute(q.order_by(HrEmployee.last_name, HrEmployee.id)).scalars())

    # --- timesheets ---

    def timesheet(
        self, employee_id: int, iso_year: int, iso_week: int, *, for_update: bool = False
    ) -> HrTimesheet | None:
        q = select(HrTimesheet).where(
            HrTimesheet.employee_id == employee_id,
            HrTimesheet.iso_year == iso_year,
            HrTimesheet.iso_week == iso_week,
        )
        return self._db.execute(q.with_for_update() if for_update else q).scalar_one_or_none()

    def timesheet_by_id(self, timesheet_id: int, *, for_update: bool = False) -> HrTimesheet | None:
        q = select(HrTimesheet).where(HrTimesheet.id == timesheet_id)
        return self._db.execute(q.with_for_update() if for_update else q).scalar_one_or_none()

    def ensure_timesheet(self, employee_id: int, iso_year: int, iso_week: int) -> HrTimesheet:
        """Lock and return the week's timesheet, creating a draft on first use."""
        found = self.timesheet(employee_id, iso_year, iso_week, for_update=True)
        if found is not None:
            return found
        sheet = HrTimesheet(
            employee_id=employee_id, iso_year=iso_year, iso_week=iso_week, status="draft"
        )
        try:
            with self._db.begin_nested():
                self._db.add(sheet)
        except IntegrityError:  # a parallel request created it first
            found = self.timesheet(employee_id, iso_year, iso_week, for_update=True)
            assert found is not None
            return found
        return sheet

    def timesheets_for_week(
        self, employee_ids: Sequence[int], iso_year: int, iso_week: int
    ) -> dict[int, HrTimesheet]:
        if not employee_ids:
            return {}
        rows = self._db.execute(
            select(HrTimesheet).where(
                HrTimesheet.employee_id.in_(list(employee_ids)),
                HrTimesheet.iso_year == iso_year,
                HrTimesheet.iso_week == iso_week,
            )
        ).scalars()
        return {t.employee_id: t for t in rows}

    def overtime_minutes_in_year(self, employee_id: int, iso_year: int, *, exclude_id: int) -> int:
        total = self._db.execute(
            select(func.coalesce(func.sum(HrTimesheet.overtime_minutes), 0)).where(
                HrTimesheet.employee_id == employee_id,
                HrTimesheet.iso_year == iso_year,
                HrTimesheet.status.in_(("submitted", "approved")),
                HrTimesheet.id != exclude_id,
            )
        ).scalar_one()
        return int(total)

    # --- time entries ---

    def open_entry(self, employee_id: int) -> HrTimeEntry | None:
        return self._db.execute(
            select(HrTimeEntry).where(
                HrTimeEntry.employee_id == employee_id, HrTimeEntry.clock_out.is_(None)
            )
        ).scalar_one_or_none()

    def entries_between(self, employee_id: int, start: date, end: date) -> list[HrTimeEntry]:
        return list(
            self._db.execute(
                select(HrTimeEntry)
                .where(
                    HrTimeEntry.employee_id == employee_id,
                    HrTimeEntry.work_date >= start,
                    HrTimeEntry.work_date <= end,
                )
                .order_by(HrTimeEntry.work_date, HrTimeEntry.clock_in, HrTimeEntry.id)
            ).scalars()
        )

    def entry(self, entry_id: int) -> HrTimeEntry | None:
        return self._db.get(HrTimeEntry, entry_id)

    def add_entry(self, entry: HrTimeEntry) -> HrTimeEntry:
        """Insert or update an entry. The partial unique index allows one open entry per person."""
        try:
            with self._db.begin_nested():
                self._db.add(entry)
        except IntegrityError as exc:
            raise DuplicateRecord("open entry exists") from exc
        return entry

    def delete_entry(self, entry: HrTimeEntry) -> None:
        self._db.delete(entry)
        self._db.flush()

    def closed_minutes(self, timesheet_id: int) -> int:
        total = self._db.execute(
            select(func.coalesce(func.sum(HrTimeEntry.minutes), 0)).where(
                HrTimeEntry.timesheet_id == timesheet_id, HrTimeEntry.clock_out.is_not(None)
            )
        ).scalar_one()
        return int(total)

    # --- absences ---

    def overlapping_absence(self, employee_id: int, start: date, end: date) -> bool:
        found = self._db.execute(
            select(HrAbsence.id)
            .where(
                HrAbsence.employee_id == employee_id,
                HrAbsence.start_date <= end,
                HrAbsence.end_date >= start,
            )
            .limit(1)
        ).first()
        return found is not None

    def add_absence(self, absence: HrAbsence) -> HrAbsence:
        self._db.add(absence)
        self._db.flush()
        return absence

    def absences(
        self, *, employee_id: int | None, year: int | None, limit: int, offset: int
    ) -> tuple[list[tuple[HrAbsence, HrEmployee]], int]:
        cond = []
        if employee_id is not None:
            cond.append(HrAbsence.employee_id == employee_id)
        if year is not None:
            cond.append(
                and_(
                    HrAbsence.start_date <= date(year, 12, 31),
                    HrAbsence.end_date >= date(year, 1, 1),
                )
            )
        base = select(HrAbsence, HrEmployee).join(
            HrEmployee, HrEmployee.id == HrAbsence.employee_id
        )
        total = self._db.execute(
            select(func.count()).select_from(select(HrAbsence.id).where(*cond).subquery())
        ).scalar_one()
        rows = self._db.execute(
            base.where(*cond)
            .order_by(HrAbsence.start_date.desc(), HrAbsence.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [(a, e) for a, e in rows], int(total)

    # --- leave ---

    def balances(self, employee_id: int, year: int) -> list[HrLeaveBalance]:
        return list(
            self._db.execute(
                select(HrLeaveBalance)
                .where(HrLeaveBalance.employee_id == employee_id, HrLeaveBalance.year == year)
                .order_by(HrLeaveBalance.leave_type)
            ).scalars()
        )

    def ledger_entries(self, employee_id: int, year: int) -> list[HrLeaveEntry]:
        return list(
            self._db.execute(
                select(HrLeaveEntry)
                .where(HrLeaveEntry.employee_id == employee_id, HrLeaveEntry.year == year)
                .order_by(HrLeaveEntry.created_at.desc(), HrLeaveEntry.id.desc())
            ).scalars()
        )

    def balance_keys(self, year: int) -> set[tuple[int, str]]:
        rows = self._db.execute(
            select(HrLeaveBalance.employee_id, HrLeaveBalance.leave_type).where(
                HrLeaveBalance.year == year
            )
        ).all()
        return {(e, t) for e, t in rows}

    def insert_balances(self, rows: list[dict[str, object]]) -> None:
        """Bulk-create balances and their entitlement lines (used by the yearly run)."""
        if not rows:
            return
        try:
            with self._db.begin_nested():  # a parallel run hitting the unique key raises here
                self._db.execute(insert(HrLeaveBalance), rows)
        except IntegrityError as exc:
            raise DuplicateRecord("balance exists") from exc

    def insert_ledger_lines(self, rows: list[dict[str, object]]) -> None:
        if rows:
            self._db.execute(insert(HrLeaveEntry), rows)

    # --- flexible arrangements ---

    def flex(self, flex_id: int, *, for_update: bool = False) -> HrFlexArrangement | None:
        q = select(HrFlexArrangement).where(HrFlexArrangement.id == flex_id)
        return self._db.execute(q.with_for_update() if for_update else q).scalar_one_or_none()

    def add_flex(self, flex: HrFlexArrangement) -> HrFlexArrangement:
        self._db.add(flex)
        self._db.flush()
        return flex

    def overlapping_flex(self, employee_id: int, kind: str, start: date, end: date | None) -> bool:
        far = date(9999, 12, 31)
        found = self._db.execute(
            select(HrFlexArrangement.id)
            .where(
                HrFlexArrangement.employee_id == employee_id,
                HrFlexArrangement.kind == kind,
                HrFlexArrangement.status.in_(("requested", "approved")),
                HrFlexArrangement.start_date <= (end or far),
                or_(HrFlexArrangement.end_date.is_(None), HrFlexArrangement.end_date >= start),
            )
            .limit(1)
        ).first()
        return found is not None

    def flex_list(
        self,
        *,
        employee_ids: Sequence[int] | None,
        status: str | None,
        limit: int = 200,
    ) -> list[tuple[HrFlexArrangement, HrEmployee]]:
        q = select(HrFlexArrangement, HrEmployee).join(
            HrEmployee, HrEmployee.id == HrFlexArrangement.employee_id
        )
        if employee_ids is not None:
            q = q.where(HrFlexArrangement.employee_id.in_(list(employee_ids)))
        if status is not None:
            q = q.where(HrFlexArrangement.status == status)
        rows = self._db.execute(
            q.order_by(HrFlexArrangement.requested_at.desc(), HrFlexArrangement.id.desc()).limit(
                limit
            )
        ).all()
        return [(f, e) for f, e in rows]

    def pending_flex_counts(self, employee_ids: Sequence[int]) -> dict[int, int]:
        if not employee_ids:
            return {}
        rows = self._db.execute(
            select(HrFlexArrangement.employee_id, func.count())
            .where(
                HrFlexArrangement.employee_id.in_(list(employee_ids)),
                HrFlexArrangement.status == "requested",
            )
            .group_by(HrFlexArrangement.employee_id)
        ).all()
        return {e: int(n) for e, n in rows}
