"""Module 3 attrition prediction: ``pa_model_run``, ``pa_risk_score`` and ``pa_risk_review``
persistence (infrastructure)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.analytics.models import PaModelRun, PaRiskReview, PaRiskScore

ACTIVE = "active"
CANDIDATE = "candidate"
RETIRED = "retired"


class AttritionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- model runs ---

    def add_run(self, run: PaModelRun) -> PaModelRun:
        self._db.add(run)
        self._db.flush()
        return run

    def runs(self) -> list[PaModelRun]:
        return list(self._db.execute(select(PaModelRun).order_by(PaModelRun.id.desc())).scalars())

    def run(self, run_id: int) -> PaModelRun | None:
        return self._db.get(PaModelRun, run_id)

    def active_run(self) -> PaModelRun | None:
        return self._db.execute(
            select(PaModelRun).where(PaModelRun.status == ACTIVE)
        ).scalar_one_or_none()

    def flush(self) -> None:
        self._db.flush()

    # --- scores ---

    def replace_scores(self, run_id: int, rows: Iterable[dict[str, Any]]) -> int:
        self._db.execute(delete(PaRiskScore).where(PaRiskScore.model_run_id == run_id))
        count = 0
        for row in rows:
            self._db.add(PaRiskScore(model_run_id=run_id, **row))
            count += 1
        self._db.flush()
        return count

    def scores(self, run_id: int) -> list[PaRiskScore]:
        return list(
            self._db.execute(
                select(PaRiskScore)
                .where(PaRiskScore.model_run_id == run_id)
                .order_by(PaRiskScore.probability.desc(), PaRiskScore.employee_id)
            ).scalars()
        )

    def score(self, run_id: int, employee_id: int) -> PaRiskScore | None:
        return self._db.get(PaRiskScore, (run_id, employee_id))

    # --- reviews ---

    def add_review(
        self,
        *,
        run_id: int,
        employee_id: int,
        reviewer_user_id: int,
        decision: str,
        note: str,
        created_at: datetime,
    ) -> PaRiskReview:
        review = PaRiskReview(
            model_run_id=run_id,
            employee_id=employee_id,
            reviewer_user_id=reviewer_user_id,
            decision=decision,
            note=note,
            created_at=created_at,
        )
        self._db.add(review)
        self._db.flush()
        return review

    def reviews(self, employee_id: int) -> list[PaRiskReview]:
        return list(
            self._db.execute(
                select(PaRiskReview)
                .where(PaRiskReview.employee_id == employee_id)
                .order_by(PaRiskReview.created_at.desc(), PaRiskReview.id.desc())
            ).scalars()
        )
