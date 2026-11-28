"""SQL adapters for the performance ports (MODULE2_PLAN.md section 8).

Wired in ``app/container.py``. They return released facts only: final ratings and goal
progress. No 360 answers, no review text, no feedback notes, no calibration notes.
The ports carry no authorization: the caller (Module 3) applies its own rules.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.talent.performance import goals as goal_rules
from app.modules.talent.performance.repository import PerformanceRepository, node_of
from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO


class SqlPerformanceFacts:
    def __init__(self, db: Session) -> None:
        self._repo = PerformanceRepository(db)

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        """Released cycles, oldest first."""
        return [(c.id, c.name, c.period_start, c.period_end) for c in self._repo.released_cycles()]

    def _progress(self, cycle_id: int) -> dict[int, float | None]:
        return goal_rules.person_progress_map(
            [node_of(g) for g in self._repo.cycle_goals(cycle_id)]
        )

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        """The final rating of every employee in one released cycle."""
        progress = self._progress(cycle_id)
        return [
            RatingDTO(
                r.employee_id, r.cycle_id, int(r.final_overall or 0), progress.get(r.employee_id)
            )
            for r in self._repo.released_ratings(cycle_id=cycle_id)
        ]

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
        self._repo = PerformanceRepository(db)

    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]:
        """Measured personal goals due in [start, end] and whether each one is complete."""
        out: list[GoalOutcomeDTO] = []
        for g, due in self._repo.goals_due_between(start, end):
            if g.owner_employee_id is None:
                continue
            node = node_of(g)
            progress = goal_rules.rollup([node])[node.id]
            out.append(
                GoalOutcomeDTO(g.owner_employee_id, due, goal_rules.is_complete(node, progress))
            )
        return out
