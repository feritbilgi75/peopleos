"""SQL adapter for the CareerFacts port (read-only, ids and codes only).

Wired in ``app/container.py``. Module 3 reads internal movements and succession coverage
through it. Counts only for succession: successor names never leave Module 2. The port
carries no authorization: the caller (Module 3) applies its own rules.

Movements come from internal hires: a hire decision on an application made by an employee.
A move is a "promotion" when the new title is a later step than the old title on the same
career path, and "lateral" otherwise. Exits are not produced here: Module 1 owns
termination records, and offboarding cases arrive with the lifecycle slice.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

from sqlalchemy.orm import Session

from app.core.clock import as_utc
from app.modules.talent.career import potential as rules
from app.modules.talent.career.repository import CareerRepository
from app.modules.talent.ports import MovementDTO, SuccessionCoverageDTO


class SqlCareerFacts:
    def __init__(self, db: Session) -> None:
        self._repo = CareerRepository(db)

    def movements(self, *, since: date, until: date) -> list[MovementDTO]:
        """Internal moves decided from ``since`` to ``until``, both days included."""
        rows = self._repo.internal_hires(
            datetime.combine(since, time.min, tzinfo=UTC),
            datetime.combine(until, time.max, tzinfo=UTC),
        )
        if not rows:
            return []
        grouped: dict[str, list[tuple[int, str]]] = {}
        for key, position, title in self._repo.active_step_titles():
            grouped.setdefault(key, []).append((position, title))
        paths = [rules.PathSteps(k, v) for k, v in grouped.items()]
        out: list[MovementDTO] = []
        for decision, app, req, info in rows:
            assert app.employee_id is not None
            kind = rules.classify_move(
                "" if info is None else info.from_job_title, req.title, paths
            )
            out.append(
                MovementDTO(
                    employee_id=app.employee_id,
                    kind=kind,
                    on=as_utc(decision.decided_at).date(),
                    from_department_id=None if info is None else info.from_department_id,
                    to_department_id=req.department_id,
                    source_ref=f"application:{app.id}",
                )
            )
        return out

    def succession_coverage(self) -> list[SuccessionCoverageDTO]:
        """One row per critical position. A position without a plan has no successors."""
        plans = {p.position_id: p for p in self._repo.plans()}
        successors = self._repo.successors_by_plan([p.id for p in plans.values()])
        out: list[SuccessionCoverageDTO] = []
        for crit in self._repo.critical_positions():
            plan = plans.get(crit.position_id)
            people = [] if plan is None else successors.get(plan.id, [])
            out.append(
                SuccessionCoverageDTO(
                    position_id=crit.position_id,
                    department_id=crit.department_id,
                    risk_of_loss="not_assessed" if plan is None else plan.risk_of_loss,
                    successors_ready_now=sum(1 for s in people if s.readiness == rules.READY_NOW),
                    successors_total=len(people),
                )
            )
        return out
