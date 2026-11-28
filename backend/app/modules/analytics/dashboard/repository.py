"""Module 3 dashboard: ``pa_metric_snapshot`` persistence (infrastructure)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analytics.models import PaMetricSnapshot


class SnapshotRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def count(self, month: date) -> int:
        return int(
            self._db.execute(
                select(func.count())
                .select_from(PaMetricSnapshot)
                .where(PaMetricSnapshot.month == month)
            ).scalar_one()
        )

    def add_all(
        self,
        month: date,
        rows: Iterable[tuple[int | None, str, float | None, int, bool]],
        *,
        created_at: datetime,
        created_by_user_id: int | None,
    ) -> int:
        """Insert ``(department_id, metric_key, value, n, suppressed)`` rows for one month."""
        added = 0
        for department_id, key, value, n, suppressed in rows:
            self._db.add(
                PaMetricSnapshot(
                    month=month,
                    department_id=department_id,
                    metric_key=key,
                    value=None if value is None else Decimal(str(value)),
                    n=n,
                    suppressed=suppressed,
                    created_at=created_at,
                    created_by_user_id=created_by_user_id,
                )
            )
            added += 1
        self._db.flush()
        return added

    def list(self, month: date) -> list[PaMetricSnapshot]:
        return list(
            self._db.execute(
                select(PaMetricSnapshot)
                .where(PaMetricSnapshot.month == month)
                .order_by(PaMetricSnapshot.department_id, PaMetricSnapshot.metric_key)
            ).scalars()
        )
