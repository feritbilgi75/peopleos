"""ESS persistence: read-only queries that no other slice offers.

ESS owns one table, ``hr_profile_change`` (name / work e-mail requests). Other writes go
through the HRIS, time and payroll services.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.core_hr.attendance.models import HrAbsence, HrFlexArrangement, HrTimesheet
from app.modules.core_hr.ess.models import HrProfileChange
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from app.modules.core_hr.payroll.models import HrBankChange


class EssRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def my_bank_changes(self, employee_id: int, limit: int = 5) -> Sequence[HrBankChange]:
        return (
            self._db.execute(
                select(HrBankChange)
                .where(HrBankChange.employee_id == employee_id)
                .order_by(HrBankChange.requested_at.desc(), HrBankChange.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )

    # --- name / work e-mail change requests (FR-ESS-009) ---

    def add_profile_change(self, row: HrProfileChange) -> HrProfileChange:
        self._db.add(row)
        self._db.flush()
        return row

    def my_profile_changes(self, employee_id: int, limit: int = 5) -> Sequence[HrProfileChange]:
        return (
            self._db.execute(
                select(HrProfileChange)
                .where(HrProfileChange.employee_id == employee_id)
                .order_by(HrProfileChange.requested_at.desc(), HrProfileChange.id.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )

    def pending_profile_change(self, employee_id: int) -> HrProfileChange | None:
        return self._db.execute(
            select(HrProfileChange).where(
                HrProfileChange.employee_id == employee_id, HrProfileChange.status == "pending"
            )
        ).scalar_one_or_none()

    def profile_change(self, change_id: int, *, lock: bool = False) -> HrProfileChange | None:
        q = select(HrProfileChange).where(HrProfileChange.id == change_id)
        if lock:
            q = q.with_for_update()
        return self._db.execute(q).scalar_one_or_none()

    def profile_changes(self, status: str | None) -> Sequence[tuple[HrProfileChange, HrEmployee]]:
        q = select(HrProfileChange, HrEmployee).join(
            HrEmployee, HrEmployee.id == HrProfileChange.employee_id
        )
        if status:
            q = q.where(HrProfileChange.status == status)
        return self._db.execute(q.order_by(HrProfileChange.requested_at, HrProfileChange.id)).all()

    def latest_rejected_timesheet(self, employee_id: int) -> HrTimesheet | None:
        return self._db.execute(
            select(HrTimesheet)
            .where(HrTimesheet.employee_id == employee_id, HrTimesheet.status == "rejected")
            .order_by(HrTimesheet.iso_year.desc(), HrTimesheet.iso_week.desc())
            .limit(1)
        ).scalar_one_or_none()

    def my_open_flex(self, employee_id: int) -> Sequence[HrFlexArrangement]:
        return (
            self._db.execute(
                select(HrFlexArrangement)
                .where(
                    HrFlexArrangement.employee_id == employee_id,
                    HrFlexArrangement.status == "requested",
                )
                .order_by(HrFlexArrangement.requested_at.desc(), HrFlexArrangement.id.desc())
            )
            .scalars()
            .all()
        )

    # --- team (the caller passes ids it got from ``reports_of``) ---

    def employees(self, ids: Iterable[int]) -> list[HrEmployee]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrEmployee)
                .where(HrEmployee.id.in_(wanted), HrEmployee.status != "terminated")
                .order_by(HrEmployee.last_name, HrEmployee.first_name, HrEmployee.id)
            ).scalars()
        )

    def balances(self, ids: Iterable[int], year: int) -> list[HrLeaveBalance]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrLeaveBalance).where(
                    HrLeaveBalance.employee_id.in_(wanted), HrLeaveBalance.year == year
                )
            ).scalars()
        )

    def timesheets_for_week(
        self, ids: Iterable[int], iso_year: int, iso_week: int
    ) -> dict[int, HrTimesheet]:
        wanted = list(ids)
        if not wanted:
            return {}
        rows = self._db.execute(
            select(HrTimesheet).where(
                HrTimesheet.employee_id.in_(wanted),
                HrTimesheet.iso_year == iso_year,
                HrTimesheet.iso_week == iso_week,
            )
        ).scalars()
        return {t.employee_id: t for t in rows}

    def submitted_timesheets(self, ids: Iterable[int]) -> list[HrTimesheet]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrTimesheet)
                .where(HrTimesheet.employee_id.in_(wanted), HrTimesheet.status == "submitted")
                .order_by(HrTimesheet.iso_year, HrTimesheet.iso_week, HrTimesheet.employee_id)
            ).scalars()
        )

    def absences_between(self, ids: Iterable[int], start: date, end: date) -> list[HrAbsence]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrAbsence)
                .where(
                    HrAbsence.employee_id.in_(wanted),
                    HrAbsence.start_date <= end,
                    HrAbsence.end_date >= start,
                )
                .order_by(HrAbsence.start_date, HrAbsence.id)
            ).scalars()
        )

    def flex_between(
        self, ids: Iterable[int], status: str, start: date, end: date
    ) -> list[HrFlexArrangement]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrFlexArrangement)
                .where(
                    HrFlexArrangement.employee_id.in_(wanted),
                    HrFlexArrangement.status == status,
                    HrFlexArrangement.start_date <= end,
                    or_(HrFlexArrangement.end_date.is_(None), HrFlexArrangement.end_date >= start),
                )
                .order_by(HrFlexArrangement.start_date, HrFlexArrangement.id)
            ).scalars()
        )

    def pending_flex(self, ids: Iterable[int]) -> list[HrFlexArrangement]:
        wanted = list(ids)
        if not wanted:
            return []
        return list(
            self._db.execute(
                select(HrFlexArrangement)
                .where(
                    HrFlexArrangement.employee_id.in_(wanted),
                    HrFlexArrangement.status == "requested",
                )
                .order_by(HrFlexArrangement.requested_at, HrFlexArrangement.id)
            ).scalars()
        )
