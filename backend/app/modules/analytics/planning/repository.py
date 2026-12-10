"""Module 3 planning: persistence of ``pa_forecast_run`` and ``pa_scenario`` (infrastructure).

Also reads frozen month-end values from ``pa_metric_snapshot`` (own table, written by the
dashboard slice) so a forecast over frozen months is reproducible.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.analytics.models import PaForecastRun, PaMetricSnapshot, PaScenario


@dataclass(frozen=True)
class Frozen:
    value: float | None
    n: int
    suppressed: bool


class FrozenRepository:
    """Read-only view of frozen metric values."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def values(
        self, keys: Collection[str], department_id: int | None, months: Collection[date]
    ) -> dict[tuple[date, str], Frozen]:
        if not keys or not months:
            return {}
        stmt = select(PaMetricSnapshot).where(
            PaMetricSnapshot.metric_key.in_(keys), PaMetricSnapshot.month.in_(months)
        )
        if department_id is None:
            stmt = stmt.where(PaMetricSnapshot.department_id.is_(None))
        else:
            stmt = stmt.where(PaMetricSnapshot.department_id == department_id)
        return {
            (row.month, row.metric_key): Frozen(
                None if row.value is None else float(row.value), row.n, row.suppressed
            )
            for row in self._db.execute(stmt).scalars()
        }


class ForecastRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(
        self,
        *,
        name: str,
        target: str,
        department_id: int | None,
        method: str,
        params: Mapping[str, Any],
        horizon: int,
        mape: Mapping[str, Any],
        points: Sequence[Any],
        data_label: str,
        created_at: datetime,
        created_by_user_id: int,
        content_hash: str | None = None,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> PaForecastRun:
        row = PaForecastRun(
            name=name,
            target=target,
            department_id=department_id,
            method=method,
            params=dict(params),
            horizon=horizon,
            mape=dict(mape),
            points=list(points),
            data_label=data_label,
            created_at=created_at,
            created_by_user_id=created_by_user_id,
            content_hash=content_hash,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def try_add(self, **values: Any) -> PaForecastRun | None:
        """Insert in a savepoint; None if a unique constraint says the run already exists.

        ``add`` takes the same keywords. Only the savepoint is rolled back, so the request's
        other writes survive and the caller can read the winning row.
        """
        if self._db.get_bind().dialect.name == "sqlite":
            # pysqlite opens its transaction at the first INSERT/UPDATE/DELETE, not at
            # SAVEPOINT. Without this no-op write the savepoint would start the transaction
            # and its RELEASE would commit it, outside the request's own transaction.
            self._db.execute(text("UPDATE pa_forecast_run SET id = id WHERE 0"))
        try:
            with self._db.begin_nested():
                return self.add(**values)
        except IntegrityError:
            return None

    def by_content_hash(self, digest: str) -> PaForecastRun | None:
        return self._db.execute(
            select(PaForecastRun).where(PaForecastRun.content_hash == digest)
        ).scalar_one_or_none()

    def by_idempotency_key(self, user_id: int, key: str) -> PaForecastRun | None:
        return self._db.execute(
            select(PaForecastRun).where(
                PaForecastRun.created_by_user_id == user_id,
                PaForecastRun.idempotency_key == key,
            )
        ).scalar_one_or_none()

    def get(self, run_id: int) -> PaForecastRun | None:
        return self._db.get(PaForecastRun, run_id)

    def list(self, limit: int) -> list[PaForecastRun]:
        return list(
            self._db.execute(
                select(PaForecastRun)
                .order_by(PaForecastRun.created_at.desc(), PaForecastRun.id.desc())
                .limit(limit)
            ).scalars()
        )

    def count(self) -> int:
        return len(list(self._db.execute(select(PaForecastRun.id)).scalars()))


class ScenarioRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(
        self,
        *,
        name: str,
        levers: Mapping[str, Any],
        result: Mapping[str, Any],
        as_of: date,
        owner_user_id: int,
        now: datetime,
    ) -> PaScenario:
        row = PaScenario(
            name=name,
            levers=dict(levers),
            result=dict(result),
            as_of=as_of,
            owner_user_id=owner_user_id,
            created_at=now,
            updated_at=now,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def get(self, scenario_id: int) -> PaScenario | None:
        return self._db.get(PaScenario, scenario_id)

    def get_many(self, ids: Collection[int]) -> dict[int, PaScenario]:
        rows = self._db.execute(select(PaScenario).where(PaScenario.id.in_(ids))).scalars()
        return {r.id: r for r in rows}

    def list(self, limit: int) -> list[PaScenario]:
        return list(
            self._db.execute(
                select(PaScenario)
                .order_by(PaScenario.updated_at.desc(), PaScenario.id.desc())
                .limit(limit)
            ).scalars()
        )

    def update(
        self,
        row: PaScenario,
        *,
        name: str,
        levers: Mapping[str, Any],
        result: Mapping[str, Any],
        as_of: date,
        now: datetime,
    ) -> PaScenario:
        row.name = name
        row.levers = dict(levers)
        row.result = dict(result)
        row.as_of = as_of
        row.updated_at = now
        self._db.flush()
        return row

    def delete(self, row: PaScenario) -> None:
        self._db.delete(row)
        self._db.flush()

    def count(self) -> int:
        return len(list(self._db.execute(select(PaScenario.id)).scalars()))
