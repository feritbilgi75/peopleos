"""SQL adapters for the performance ports. Skeleton: WP-2c implements every method.

Wired in ``app/container.py``. Nothing calls them until WP-2c lands.
Released ratings only; no 360 answers or feedback text.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO

_TODO = "Not built yet: WP-2c (MODULE2_PLAN.md section 3.3)"


class SqlPerformanceFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        raise NotImplementedError(_TODO)

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        raise NotImplementedError(_TODO)

    def latest_rating(self, employee_id: int) -> RatingDTO | None:
        raise NotImplementedError(_TODO)


class SqlPerformanceRecords:
    def __init__(self, db: Session) -> None:
        self._db = db

    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]:
        raise NotImplementedError(_TODO)
