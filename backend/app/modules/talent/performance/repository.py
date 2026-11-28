"""Module 2 performance and goals: SQL access (infrastructure). No rules, no authorization."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.talent.performance.goals import GoalNode
from app.modules.talent.performance.models import (
    TaFeedbackNote,
    TaFeedbackRequest,
    TaFeedbackResponse,
    TaGoal,
    TaGoalCheckin,
    TaReview,
    TaReviewCycle,
)

CHUNK = 500


def _chunks(ids: Iterable[int]) -> Iterable[list[int]]:
    items = sorted(set(ids))
    for i in range(0, len(items), CHUNK):
        yield items[i : i + CHUNK]


def node_of(g: TaGoal) -> GoalNode:
    return GoalNode(
        id=g.id,
        parent_id=g.parent_goal_id,
        kind=g.kind,
        owner_kind=g.owner_kind,
        owner_employee_id=g.owner_employee_id,
        weight=g.weight,
        status=g.status,
        baseline=g.baseline,
        target=g.target,
        current=g.current,
    )


class PerformanceRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- cycles ---------------------------------------------------------------------

    def cycle(self, cycle_id: int) -> TaReviewCycle | None:
        return self._db.get(TaReviewCycle, cycle_id)

    def cycles(self, *, include_draft: bool) -> list[TaReviewCycle]:
        q = select(TaReviewCycle).order_by(
            TaReviewCycle.period_start.desc(), TaReviewCycle.id.desc()
        )
        if not include_draft:
            q = q.where(TaReviewCycle.status != "draft")
        return list(self._db.execute(q).scalars())

    def add(self, row: object) -> None:
        self._db.add(row)
        self._db.flush()

    # --- goals ----------------------------------------------------------------------

    def goal(self, goal_id: int) -> TaGoal | None:
        return self._db.get(TaGoal, goal_id)

    def cycle_goals(self, cycle_id: int) -> list[TaGoal]:
        return list(
            self._db.execute(
                select(TaGoal).where(TaGoal.cycle_id == cycle_id).order_by(TaGoal.id)
            ).scalars()
        )

    def checkins(self, goal_id: int, limit: int = 50) -> list[TaGoalCheckin]:
        return list(
            self._db.execute(
                select(TaGoalCheckin)
                .where(TaGoalCheckin.goal_id == goal_id)
                .order_by(TaGoalCheckin.at.desc(), TaGoalCheckin.id.desc())
                .limit(limit)
            ).scalars()
        )

    # --- reviews --------------------------------------------------------------------

    def review(self, cycle_id: int, employee_id: int, kind: str) -> TaReview | None:
        return self._db.execute(
            select(TaReview).where(
                TaReview.cycle_id == cycle_id,
                TaReview.employee_id == employee_id,
                TaReview.kind == kind,
            )
        ).scalar_one_or_none()

    def reviews_for(self, cycle_id: int, employee_ids: Iterable[int]) -> list[TaReview]:
        out: list[TaReview] = []
        for chunk in _chunks(employee_ids):
            out += self._db.execute(
                select(TaReview).where(
                    TaReview.cycle_id == cycle_id, TaReview.employee_id.in_(chunk)
                )
            ).scalars()
        return out

    def cycle_reviews(self, cycle_id: int, kind: str | None = None) -> list[TaReview]:
        q = select(TaReview).where(TaReview.cycle_id == cycle_id).order_by(TaReview.id)
        if kind is not None:
            q = q.where(TaReview.kind == kind)
        return list(self._db.execute(q).scalars())

    # --- 360 ------------------------------------------------------------------------

    def request(self, request_id: int) -> TaFeedbackRequest | None:
        return self._db.get(TaFeedbackRequest, request_id)

    def asked_providers(self, cycle_id: int, subject_id: int) -> set[int]:
        return set(
            self._db.execute(
                select(TaFeedbackRequest.provider_employee_id).where(
                    TaFeedbackRequest.cycle_id == cycle_id,
                    TaFeedbackRequest.subject_employee_id == subject_id,
                )
            ).scalars()
        )

    def pending_for_provider(self, provider_id: int) -> list[TaFeedbackRequest]:
        return list(
            self._db.execute(
                select(TaFeedbackRequest)
                .where(
                    TaFeedbackRequest.provider_employee_id == provider_id,
                    TaFeedbackRequest.status == "requested",
                )
                .order_by(TaFeedbackRequest.id)
            ).scalars()
        )

    def requests_sent(self, user_id: int) -> list[TaFeedbackRequest]:
        return list(
            self._db.execute(
                select(TaFeedbackRequest)
                .where(TaFeedbackRequest.requested_by_user_id == user_id)
                .order_by(TaFeedbackRequest.cycle_id.desc(), TaFeedbackRequest.id)
            ).scalars()
        )

    def answered_counts(self, cycle_id: int, subject_ids: Iterable[int]) -> dict[int, int]:
        out: dict[int, int] = {}
        for chunk in _chunks(subject_ids):
            rows = self._db.execute(
                select(TaFeedbackResponse.subject_employee_id, func.count())
                .where(
                    TaFeedbackResponse.cycle_id == cycle_id,
                    TaFeedbackResponse.subject_employee_id.in_(chunk),
                )
                .group_by(TaFeedbackResponse.subject_employee_id)
            ).all()
            out.update({int(s): int(n) for s, n in rows})
        return out

    def responses(self, cycle_id: int, subject_id: int) -> list[TaFeedbackResponse]:
        # Ordered by the random UUID, so the order carries no information.
        return list(
            self._db.execute(
                select(TaFeedbackResponse)
                .where(
                    TaFeedbackResponse.cycle_id == cycle_id,
                    TaFeedbackResponse.subject_employee_id == subject_id,
                )
                .order_by(TaFeedbackResponse.id)
            ).scalars()
        )

    # --- notes ----------------------------------------------------------------------

    def notes(
        self,
        *,
        to_ids: Sequence[int] | None = None,
        from_id: int | None = None,
        shared_only: bool = False,
        limit: int,
        offset: int,
    ) -> tuple[list[TaFeedbackNote], int]:
        q = select(TaFeedbackNote)
        if to_ids is not None:
            q = q.where(TaFeedbackNote.to_employee_id.in_(list(to_ids)))
        if from_id is not None:
            q = q.where(TaFeedbackNote.from_employee_id == from_id)
        if shared_only:
            q = q.where(TaFeedbackNote.visibility == "shared")
        total = self._db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = self._db.execute(
            q.order_by(TaFeedbackNote.created_at.desc(), TaFeedbackNote.id.desc())
            .limit(limit)
            .offset(offset)
        ).scalars()
        return list(rows), int(total)

    # --- facts for the ports --------------------------------------------------------

    def released_cycles(self) -> list[TaReviewCycle]:
        return list(
            self._db.execute(
                select(TaReviewCycle)
                .where(TaReviewCycle.status == "released")
                .order_by(TaReviewCycle.period_start, TaReviewCycle.id)
            ).scalars()
        )

    def released_ratings(
        self, cycle_id: int | None = None, employee_id: int | None = None
    ) -> list[TaReview]:
        q = select(TaReview).where(TaReview.kind == "manager", TaReview.final_overall.is_not(None))
        if cycle_id is not None:
            q = q.where(TaReview.cycle_id == cycle_id)
        if employee_id is not None:
            q = q.where(TaReview.employee_id == employee_id)
        return list(self._db.execute(q.order_by(TaReview.cycle_id, TaReview.employee_id)).scalars())

    def goals_due_between(self, start: date, end: date) -> list[tuple[TaGoal, date]]:
        """Person goals with a measure whose due date (or the cycle end) falls in [start, end]."""
        due = func.coalesce(TaGoal.due_on, TaReviewCycle.period_end)
        rows = self._db.execute(
            select(TaGoal, due)
            .join(TaReviewCycle, TaReviewCycle.id == TaGoal.cycle_id)
            .where(
                TaGoal.owner_kind == "person",
                TaGoal.kind.in_(("key_result", "kpi")),
                TaGoal.status != "dropped",
                due >= start,
                due <= end,
            )
            .order_by(TaGoal.id)
        ).all()
        return [(g, d) for g, d in rows]
