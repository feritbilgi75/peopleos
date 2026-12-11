"""Module 3 dashboard: snapshot and output-entry persistence (infrastructure)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analytics.dashboard.metrics import OutputEntry
from app.modules.analytics.models import PaMetricSnapshot, PaOutputEntry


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


class OutputRepository:
    """Work output entered by HR (``pa_output_entry``)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def to_entry(row: PaOutputEntry) -> OutputEntry:
        return OutputEntry(
            month=row.month,
            department_id=row.department_id,
            measure_key=row.measure_key,
            measure_name=row.measure_name,
            unit=row.unit,
            value=row.value,
        )

    def between(self, first: date, last: date) -> list[PaOutputEntry]:
        """Entries for months ``first`` to ``last`` (first days of months), newest month first."""
        return list(
            self._db.execute(
                select(PaOutputEntry)
                .where(PaOutputEntry.month >= first, PaOutputEntry.month <= last)
                .order_by(PaOutputEntry.month.desc(), PaOutputEntry.measure_key, PaOutputEntry.id)
            ).scalars()
        )

    def get(self, entry_id: int) -> PaOutputEntry | None:
        return self._db.get(PaOutputEntry, entry_id)

    def find(self, month: date, department_id: int | None, key: str) -> PaOutputEntry | None:
        stmt = select(PaOutputEntry).where(
            PaOutputEntry.month == month, PaOutputEntry.measure_key == key
        )
        stmt = stmt.where(
            PaOutputEntry.department_id.is_(None)
            if department_id is None
            else PaOutputEntry.department_id == department_id
        )
        return self._db.execute(stmt).scalars().first()

    def of_measure(self, key: str) -> list[PaOutputEntry]:
        """Every entry of one measure, any month: for its display name and unit."""
        return list(
            self._db.execute(
                select(PaOutputEntry)
                .where(PaOutputEntry.measure_key == key)
                .order_by(PaOutputEntry.id)
            ).scalars()
        )

    def add(self, row: PaOutputEntry) -> PaOutputEntry:
        self._db.add(row)
        self._db.flush()
        return row

    def delete(self, row: PaOutputEntry) -> None:
        self._db.delete(row)
        self._db.flush()
