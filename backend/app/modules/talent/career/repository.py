"""Module 2 career: repository (infrastructure). All SQL for the slice lives here.

Inserts that can race (one application per person and requisition, one open nomination
per person, one plan per position, one notice per stage change) run in a savepoint and
return ``False`` when the database refuses a duplicate, so the service can answer 409.

Recruiting tables are read, and an internal application row is added, exactly as
MODULE2_PLAN.md section 3.5 says. No recruiting row is ever updated here.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
    TaCriticalPosition,
    TaInternalApplication,
    TaInternalMove,
    TaInternalNotice,
    TaPotentialNomination,
    TaSuccessionPlan,
    TaSuccessor,
)
from app.modules.talent.models import TaSkill
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaHireDecision,
    TaRequisition,
    TaRequisitionSkill,
)

CHUNK = 500


def _chunks(items: list[int], size: int = CHUNK) -> Iterable[list[int]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class CareerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _insert(self, row: Any) -> bool:
        try:
            with self.db.begin_nested():
                self.db.add(row)
                self.db.flush()
            return True
        except IntegrityError:
            return False

    # --- skills ------------------------------------------------------------------------

    def skill_names(self) -> dict[str, str]:
        return dict(self.db.execute(select(TaSkill.key, TaSkill.name)).all())

    # --- paths and steps -----------------------------------------------------------------

    def paths(self, *, include_inactive: bool) -> list[TaCareerPath]:
        q = select(TaCareerPath).order_by(TaCareerPath.name, TaCareerPath.key)
        if not include_inactive:
            q = q.where(TaCareerPath.active.is_(True))
        return list(self.db.execute(q).scalars())

    def path(self, key: str, *, lock: bool = False) -> TaCareerPath | None:
        q = select(TaCareerPath).where(TaCareerPath.key == key)
        if lock:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def add_path(self, row: TaCareerPath) -> bool:
        return self._insert(row)

    def steps_by_path(self, keys: Collection[str]) -> dict[str, list[TaCareerStep]]:
        out: dict[str, list[TaCareerStep]] = {k: [] for k in keys}
        if not out:
            return out
        rows = self.db.execute(
            select(TaCareerStep)
            .where(TaCareerStep.path_key.in_(list(out)))
            .order_by(TaCareerStep.path_key, TaCareerStep.position)
        ).scalars()
        for s in rows:
            out[s.path_key].append(s)
        return out

    def step(self, step_id: int) -> TaCareerStep | None:
        return self.db.get(TaCareerStep, step_id)

    def steps(self, step_ids: Iterable[int]) -> dict[int, TaCareerStep]:
        ids = sorted(set(step_ids))
        out: dict[int, TaCareerStep] = {}
        for chunk in _chunks(ids):
            rows = self.db.execute(select(TaCareerStep).where(TaCareerStep.id.in_(chunk))).scalars()
            out.update({s.id: s for s in rows})
        return out

    def step_skills(self, step_ids: Iterable[int]) -> dict[int, list[TaCareerStepSkill]]:
        ids = sorted(set(step_ids))
        out: dict[int, list[TaCareerStepSkill]] = {i: [] for i in ids}
        for chunk in _chunks(ids):
            rows = self.db.execute(
                select(TaCareerStepSkill)
                .where(TaCareerStepSkill.step_id.in_(chunk))
                .order_by(TaCareerStepSkill.weight.desc(), TaCareerStepSkill.skill_key)
            ).scalars()
            for r in rows:
                out[r.step_id].append(r)
        return out

    def add_step(self, row: TaCareerStep) -> None:
        self.db.add(row)
        self.db.flush()

    def delete_step(self, step: TaCareerStep) -> None:
        self.db.execute(delete(TaCareerStepSkill).where(TaCareerStepSkill.step_id == step.id))
        self.db.delete(step)
        self.db.flush()

    def replace_step_skills(self, step_id: int, rows: list[TaCareerStepSkill]) -> None:
        self.db.execute(delete(TaCareerStepSkill).where(TaCareerStepSkill.step_id == step_id))
        self.db.add_all(rows)
        self.db.flush()

    def referenced_steps(self, step_ids: Collection[int]) -> set[int]:
        """Steps a target or a succession plan points at. They cannot be deleted."""
        if not step_ids:
            return set()
        ids = list(step_ids)
        used: set[int] = set(
            self.db.execute(
                select(TaCareerTarget.step_id).where(TaCareerTarget.step_id.in_(ids))
            ).scalars()
        )
        planned = self.db.execute(
            select(TaSuccessionPlan.target_step_id).where(TaSuccessionPlan.target_step_id.in_(ids))
        ).scalars()
        used.update(s for s in planned if s is not None)
        return used

    def active_step_titles(self) -> list[tuple[str, int, str]]:
        """(path key, position, title) of every step on an active path."""
        rows = self.db.execute(
            select(TaCareerStep.path_key, TaCareerStep.position, TaCareerStep.title)
            .join(TaCareerPath, TaCareerPath.key == TaCareerStep.path_key)
            .where(TaCareerPath.active.is_(True))
            .order_by(TaCareerStep.path_key, TaCareerStep.position)
        ).all()
        return [(k, p, t) for k, p, t in rows]

    # --- targets -------------------------------------------------------------------------

    def target(self, employee_id: int) -> TaCareerTarget | None:
        return self.db.get(TaCareerTarget, employee_id)

    def targets(self, employee_ids: Iterable[int]) -> dict[int, int]:
        out: dict[int, int] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self.db.execute(
                select(TaCareerTarget.employee_id, TaCareerTarget.step_id).where(
                    TaCareerTarget.employee_id.in_(chunk)
                )
            ).all()
            out.update({e: s for e, s in rows})
        return out

    def save_target(self, employee_id: int, step_id: int, now: datetime) -> TaCareerTarget:
        row = self.db.get(TaCareerTarget, employee_id)
        if row is None:
            row = TaCareerTarget(employee_id=employee_id, step_id=step_id, set_at=now)
            self.db.add(row)
        else:
            row.step_id = step_id
            row.set_at = now
        self.db.flush()
        return row

    def clear_target(self, employee_id: int) -> bool:
        row = self.db.get(TaCareerTarget, employee_id)
        if row is None:
            return False
        self.db.delete(row)
        self.db.flush()
        return True

    # --- internal openings and applications -----------------------------------------------

    def open_internal_requisitions(self) -> list[TaRequisition]:
        return list(
            self.db.execute(
                select(TaRequisition)
                .where(
                    TaRequisition.status == "open",
                    TaRequisition.visibility.in_(("internal", "both")),
                )
                .order_by(TaRequisition.opened_at.desc(), TaRequisition.id.desc())
            ).scalars()
        )

    def requisition(self, req_id: int, *, lock: bool = False) -> TaRequisition | None:
        q = select(TaRequisition).where(TaRequisition.id == req_id)
        if lock:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def requisitions(self, ids: Collection[int]) -> dict[int, TaRequisition]:
        if not ids:
            return {}
        rows = self.db.execute(select(TaRequisition).where(TaRequisition.id.in_(list(ids))))
        return {r.id: r for r in rows.scalars()}

    def requisition_skills(self, req_ids: Collection[int]) -> dict[int, list[TaRequisitionSkill]]:
        out: dict[int, list[TaRequisitionSkill]] = {i: [] for i in req_ids}
        if not out:
            return out
        rows = self.db.execute(
            select(TaRequisitionSkill)
            .where(TaRequisitionSkill.requisition_id.in_(list(out)))
            .order_by(TaRequisitionSkill.weight.desc(), TaRequisitionSkill.skill_key)
        ).scalars()
        for r in rows:
            out[r.requisition_id].append(r)
        return out

    def application_of(self, employee_id: int, req_id: int) -> TaApplication | None:
        return self.db.execute(
            select(TaApplication).where(
                TaApplication.employee_id == employee_id, TaApplication.requisition_id == req_id
            )
        ).scalar_one_or_none()

    def application_by_key(self, user_id: int, key: str) -> TaApplication | None:
        return self.db.execute(
            select(TaApplication).where(
                TaApplication.created_by_user_id == user_id, TaApplication.idempotency_key == key
            )
        ).scalar_one_or_none()

    def applications_of_employee(self, employee_id: int) -> list[TaApplication]:
        return list(
            self.db.execute(
                select(TaApplication)
                .where(TaApplication.employee_id == employee_id)
                .order_by(TaApplication.applied_at.desc(), TaApplication.id.desc())
            ).scalars()
        )

    def applied_requisitions(self, employee_id: int) -> dict[int, str]:
        """Requisition id -> stage, for the person's own applications."""
        rows = self.db.execute(
            select(TaApplication.requisition_id, TaApplication.stage).where(
                TaApplication.employee_id == employee_id
            )
        ).all()
        return dict(rows)

    def add_application(self, row: TaApplication) -> bool:
        return self._insert(row)

    def add_event(self, row: TaApplicationEvent) -> None:
        self.db.add(row)
        self.db.flush()

    def add_internal(self, row: TaInternalApplication) -> None:
        self.db.add(row)
        self.db.flush()

    def unhandled_events(self, limit: int) -> list[tuple[TaApplicationEvent, TaApplication]]:
        """Stage changes of internal applications the scan has not handled yet, oldest first."""
        rows = self.db.execute(
            select(TaApplicationEvent, TaApplication)
            .join(TaApplication, TaApplication.id == TaApplicationEvent.application_id)
            .outerjoin(
                TaInternalNotice, TaInternalNotice.application_event_id == TaApplicationEvent.id
            )
            .where(
                TaApplication.employee_id.is_not(None),
                TaApplicationEvent.from_stage.is_not(None),
                TaInternalNotice.application_event_id.is_(None),
            )
            .order_by(TaApplicationEvent.id)
            .limit(limit)
        ).all()
        return [(e, a) for e, a in rows]

    def claim_notice(self, event_id: int, now: datetime) -> bool:
        return self._insert(TaInternalNotice(application_event_id=event_id, handled_at=now))

    def internal_info(self, app_id: int) -> TaInternalApplication | None:
        return self.db.get(TaInternalApplication, app_id)

    def internal_hires(
        self, since: datetime, until: datetime
    ) -> list[tuple[TaHireDecision, TaApplication, TaRequisition, TaInternalApplication | None]]:
        rows = self.db.execute(
            select(TaHireDecision, TaApplication, TaRequisition, TaInternalApplication)
            .join(TaApplication, TaApplication.id == TaHireDecision.application_id)
            .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
            .outerjoin(
                TaInternalApplication, TaInternalApplication.application_id == TaApplication.id
            )
            .where(
                TaHireDecision.outcome == "hire",
                TaApplication.employee_id.is_not(None),
                TaHireDecision.decided_at >= since,
                TaHireDecision.decided_at <= until,
            )
            .order_by(TaHireDecision.decided_at, TaHireDecision.id)
        ).all()
        return [(d, a, r, i) for d, a, r, i in rows]

    def internal_hire(
        self, app_id: int
    ) -> tuple[TaHireDecision, TaApplication, TaRequisition, TaInternalApplication | None] | None:
        """The hire decision of one internal application, or None (no hire, or external)."""
        row = self.db.execute(
            select(TaHireDecision, TaApplication, TaRequisition, TaInternalApplication)
            .join(TaApplication, TaApplication.id == TaHireDecision.application_id)
            .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
            .outerjoin(
                TaInternalApplication, TaInternalApplication.application_id == TaApplication.id
            )
            .where(
                TaHireDecision.application_id == app_id,
                TaHireDecision.outcome == "hire",
                TaApplication.employee_id.is_not(None),
            )
        ).first()
        return None if row is None else (row[0], row[1], row[2], row[3])

    def recent_internal_hires(
        self, limit: int
    ) -> list[tuple[TaHireDecision, TaApplication, TaRequisition, TaInternalApplication | None]]:
        rows = self.db.execute(
            select(TaHireDecision, TaApplication, TaRequisition, TaInternalApplication)
            .join(TaApplication, TaApplication.id == TaHireDecision.application_id)
            .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
            .outerjoin(
                TaInternalApplication, TaInternalApplication.application_id == TaApplication.id
            )
            .where(TaHireDecision.outcome == "hire", TaApplication.employee_id.is_not(None))
            .order_by(TaHireDecision.decided_at.desc(), TaHireDecision.id.desc())
            .limit(limit)
        ).all()
        return [(d, a, r, i) for d, a, r, i in rows]

    def internal_moves(self, app_ids: Collection[int]) -> dict[int, TaInternalMove]:
        if not app_ids:
            return {}
        rows = self.db.execute(
            select(TaInternalMove).where(TaInternalMove.application_id.in_(list(app_ids)))
        ).scalars()
        return {m.application_id: m for m in rows}

    def claim_move(self, row: TaInternalMove) -> bool:
        """Insert the ledger row in the request's own transaction. False on a duplicate.

        No savepoint here: the Module 1 change that follows must roll back together with this
        row. (With pysqlite a savepoint opened before any other write becomes the outer
        transaction, and its release would commit the row on its own.) After ``False`` the
        session must be rolled back, so the caller raises.
        """
        try:
            self.db.add(row)
            self.db.flush()
            return True
        except IntegrityError:
            return False

    # --- potential nominations -------------------------------------------------------------

    def nomination(self, nomination_id: int, *, lock: bool = False) -> TaPotentialNomination | None:
        q = select(TaPotentialNomination).where(TaPotentialNomination.id == nomination_id)
        if lock:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def open_nomination(self, employee_id: int) -> TaPotentialNomination | None:
        return self.db.execute(
            select(TaPotentialNomination).where(
                TaPotentialNomination.employee_id == employee_id,
                TaPotentialNomination.status.in_(("nominated", "confirmed")),
            )
        ).scalar_one_or_none()

    def open_status(self, employee_ids: Iterable[int]) -> dict[int, str]:
        """Employee id -> 'nominated' or 'confirmed', for people with an open nomination."""
        out: dict[int, str] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self.db.execute(
                select(TaPotentialNomination.employee_id, TaPotentialNomination.status).where(
                    TaPotentialNomination.employee_id.in_(chunk),
                    TaPotentialNomination.status.in_(("nominated", "confirmed")),
                )
            ).all()
            out.update({e: s for e, s in rows})
        return out

    def add_nomination(self, row: TaPotentialNomination) -> bool:
        return self._insert(row)

    def nominations(
        self, *, employee_ids: Collection[int] | None, status: str | None, limit: int
    ) -> list[TaPotentialNomination]:
        q = select(TaPotentialNomination)
        if employee_ids is not None:
            if not employee_ids:
                return []
            q = q.where(TaPotentialNomination.employee_id.in_(list(employee_ids)))
        if status is not None:
            q = q.where(TaPotentialNomination.status == status)
        return list(
            self.db.execute(q.order_by(TaPotentialNomination.id.desc()).limit(limit)).scalars()
        )

    # --- critical positions and succession ----------------------------------------------------

    def critical_positions(self) -> list[TaCriticalPosition]:
        return list(
            self.db.execute(
                select(TaCriticalPosition).order_by(TaCriticalPosition.position_id)
            ).scalars()
        )

    def critical_position(self, position_id: int) -> TaCriticalPosition | None:
        return self.db.get(TaCriticalPosition, position_id)

    def save_critical(self, row: TaCriticalPosition) -> None:
        self.db.merge(row)
        self.db.flush()

    def delete_critical(self, row: TaCriticalPosition) -> None:
        self.db.delete(row)
        self.db.flush()

    def plans(self) -> list[TaSuccessionPlan]:
        return list(
            self.db.execute(select(TaSuccessionPlan).order_by(TaSuccessionPlan.id)).scalars()
        )

    def plan(self, plan_id: int, *, lock: bool = False) -> TaSuccessionPlan | None:
        q = select(TaSuccessionPlan).where(TaSuccessionPlan.id == plan_id)
        if lock:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def plan_of_position(self, position_id: int) -> TaSuccessionPlan | None:
        return self.db.execute(
            select(TaSuccessionPlan).where(TaSuccessionPlan.position_id == position_id)
        ).scalar_one_or_none()

    def add_plan(self, row: TaSuccessionPlan) -> bool:
        return self._insert(row)

    def successors_by_plan(
        self, plan_ids: Collection[int] | None = None
    ) -> dict[int, list[TaSuccessor]]:
        q = select(TaSuccessor).order_by(TaSuccessor.plan_id, TaSuccessor.rank)
        if plan_ids is not None:
            if not plan_ids:
                return {}
            q = q.where(TaSuccessor.plan_id.in_(list(plan_ids)))
        out: dict[int, list[TaSuccessor]] = {}
        for s in self.db.execute(q).scalars():
            out.setdefault(s.plan_id, []).append(s)
        return out

    def replace_successors(self, plan_id: int, rows: list[TaSuccessor]) -> None:
        self.db.execute(delete(TaSuccessor).where(TaSuccessor.plan_id == plan_id))
        self.db.flush()
        self.db.add_all(rows)
        self.db.flush()
