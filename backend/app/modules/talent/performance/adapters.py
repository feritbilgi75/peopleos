"""SQL adapters for the performance ports (MODULE2_PLAN.md section 8).

Wired in ``app/container.py``. They return released facts only: final ratings and goal
progress. No 360 answers, no review text, no feedback notes, no calibration notes.
The ports carry no authorization: the caller (Module 3) applies its own rules.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.talent.performance import goals as goal_rules
from app.modules.talent.performance.models import TaGoal, TaReview, TaReviewCycle
from app.modules.talent.performance.repository import PerformanceRepository
from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO

# The GoalNode fields, read as plain columns (no ORM objects; QA-PERF-008).
_NODE_COLUMNS = (
    TaGoal.id,
    TaGoal.parent_goal_id,
    TaGoal.kind,
    TaGoal.owner_kind,
    TaGoal.owner_employee_id,
    TaGoal.weight,
    TaGoal.status,
    TaGoal.baseline,
    TaGoal.target,
    TaGoal.current,
)


def _person_progress(nodes: list[goal_rules.GoalNode]) -> dict[int, float | None]:
    """Same result as ``goal_rules.person_progress_map``, in one pass over the nodes
    instead of one pass per person. Top goals keep the node order, so the weighted
    means add up in the same order."""
    progress = goal_rules.rollup(nodes)
    mine: dict[int, set[int]] = {}
    for n in nodes:
        if n.owner_kind == "person" and n.owner_employee_id is not None:
            mine.setdefault(n.owner_employee_id, set()).add(n.id)
    tops: dict[int, list[goal_rules.GoalNode]] = {e: [] for e in mine}
    for n in nodes:
        if n.owner_kind == "person" and n.owner_employee_id is not None:
            ids = mine[n.owner_employee_id]
            if n.parent_id is None or n.parent_id not in ids:
                tops[n.owner_employee_id].append(n)
    return {
        e: goal_rules.weighted_progress(
            [(progress[n.id], n.weight) for n in top if n.status != "dropped"]
        )
        for e, top in tops.items()
    }


class SqlPerformanceFacts:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = PerformanceRepository(db)

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        """Released cycles, oldest first."""
        return [(c.id, c.name, c.period_start, c.period_end) for c in self._repo.released_cycles()]

    def _progress(self, cycle_id: int) -> dict[int, float | None]:
        rows = self._db.execute(
            select(*_NODE_COLUMNS).where(TaGoal.cycle_id == cycle_id).order_by(TaGoal.id)
        )
        return _person_progress([goal_rules.GoalNode(*list(row)) for row in rows])

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        """The final rating of every employee in one released cycle."""
        progress = self._progress(cycle_id)
        rows = self._db.execute(
            select(TaReview.employee_id, TaReview.cycle_id, TaReview.final_overall)
            .where(
                TaReview.kind == "manager",
                TaReview.final_overall.is_not(None),
                TaReview.cycle_id == cycle_id,
            )
            .order_by(TaReview.cycle_id, TaReview.employee_id)
        )
        return [RatingDTO(emp, cid, int(final or 0), progress.get(emp)) for emp, cid, final in rows]

    def latest_rating(self, employee_id: int) -> RatingDTO | None:
        """The employee's rating in the most recent released cycle they were rated in."""
        mine = {r.cycle_id: r for r in self._repo.released_ratings(employee_id=employee_id)}
        for cycle in reversed(self._repo.released_cycles()):
            r = mine.get(cycle.id)
            if r is not None:
                progress = self._progress(cycle.id).get(employee_id)
                return RatingDTO(employee_id, cycle.id, int(r.final_overall or 0), progress)
        return None


class SqlPerformanceRecords:
    def __init__(self, db: Session) -> None:
        self._db = db

    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]:
        """Measured personal goals due in [start, end] and whether each one is complete.

        The filter is ``PerformanceRepository.goals_due_between``; only the node columns
        are read (QA-PERF-008)."""
        due = func.coalesce(TaGoal.due_on, TaReviewCycle.period_end)
        rows = self._db.execute(
            select(*_NODE_COLUMNS, due)
            .join(TaReviewCycle, TaReviewCycle.id == TaGoal.cycle_id)
            .where(
                TaGoal.owner_kind == "person",
                TaGoal.kind.in_(("key_result", "kpi")),
                TaGoal.status != "dropped",
                due >= start,
                due <= end,
            )
            .order_by(TaGoal.id)
        )
        found = [(goal_rules.GoalNode(*columns), due_on) for *columns, due_on in rows]
        # One roll-up for all goals. They are all key results or KPIs, whose progress
        # comes from their own measure only, so this equals one roll-up per goal.
        rolled = goal_rules.rollup([node for node, _ in found])
        out: list[GoalOutcomeDTO] = []
        for node, due_on in found:
            if node.owner_employee_id is None:
                continue
            progress = rolled[node.id]
            out.append(
                GoalOutcomeDTO(
                    node.owner_employee_id, due_on, goal_rules.is_complete(node, progress)
                )
            )
        return out
