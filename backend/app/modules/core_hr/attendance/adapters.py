"""SQL adapters for the time ports. Skeleton: WP-1c implements every method.

Wired in ``app/container.py``. Nothing calls them until WP-1c lands.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.core_hr.ports import (
    AbsenceFactDTO,
    LeaveBalanceDTO,
    MonthlyAbsenceDTO,
    OvertimeFactDTO,
)

_TODO = "Not built yet: WP-1c (MODULE1_PLAN.md section 3.3)"


class SqlTimeFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def absences(self, start: date, end: date) -> list[AbsenceFactDTO]:
        raise NotImplementedError(_TODO)

    def overtime(self, start: date, end: date) -> list[OvertimeFactDTO]:
        raise NotImplementedError(_TODO)

    def leave_usage(self, year: int) -> list[LeaveBalanceDTO]:
        raise NotImplementedError(_TODO)


class SqlAbsenceRecords:
    def __init__(self, db: Session) -> None:
        self._db = db

    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]:
        raise NotImplementedError(_TODO)
