"""All SQL of the workflow engine."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.experience.workflows.models import (
    XpWorkflowDefinition,
    XpWorkflowDocument,
    XpWorkflowHistory,
    XpWorkflowInstance,
    XpWorkflowStep,
    XpWorkflowTask,
)


class WorkflowRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # Definitions ---------------------------------------------------------------
    def active_definitions(self) -> list[XpWorkflowDefinition]:
        return list(
            self.db.execute(
                select(XpWorkflowDefinition)
                .where(XpWorkflowDefinition.is_active.is_(True))
                .order_by(XpWorkflowDefinition.name)
            ).scalars()
        )

    def active_definition(self, key: str) -> XpWorkflowDefinition | None:
        return self.db.execute(
            select(XpWorkflowDefinition).where(
                XpWorkflowDefinition.key == key, XpWorkflowDefinition.is_active.is_(True)
            )
        ).scalar_one_or_none()

    def definition(self, definition_id: int) -> XpWorkflowDefinition | None:
        return self.db.get(XpWorkflowDefinition, definition_id)

    def latest_version(self, key: str) -> int:
        v = self.db.execute(
            select(func.max(XpWorkflowDefinition.version)).where(XpWorkflowDefinition.key == key)
        ).scalar_one()
        return int(v or 0)

    def deactivate(self, key: str) -> None:
        self.db.execute(
            update(XpWorkflowDefinition)
            .where(XpWorkflowDefinition.key == key)
            .values(is_active=False)
        )

    def steps(self, definition_id: int) -> list[XpWorkflowStep]:
        return list(
            self.db.execute(
                select(XpWorkflowStep)
                .where(XpWorkflowStep.definition_id == definition_id)
                .order_by(XpWorkflowStep.position)
            ).scalars()
        )

    def steps_for(self, definition_ids: Iterable[int]) -> dict[int, list[XpWorkflowStep]]:
        out: dict[int, list[XpWorkflowStep]] = {}
        ids = set(definition_ids)
        if not ids:
            return out
        for s in self.db.execute(
            select(XpWorkflowStep)
            .where(XpWorkflowStep.definition_id.in_(ids))
            .order_by(XpWorkflowStep.position)
        ).scalars():
            out.setdefault(s.definition_id, []).append(s)
        return out

    def add(self, obj: object) -> None:
        self.db.add(obj)
        self.db.flush()

    # Instances -----------------------------------------------------------------
    def by_idempotency_key(self, user_id: int, key: str) -> XpWorkflowInstance | None:
        return self.db.execute(
            select(XpWorkflowInstance).where(
                XpWorkflowInstance.requester_user_id == user_id,
                XpWorkflowInstance.idempotency_key == key,
            )
        ).scalar_one_or_none()

    def insert_instance(self, inst: XpWorkflowInstance) -> bool:
        """Insert in a savepoint; False if the idempotency key was taken concurrently."""
        try:
            with self.db.begin_nested():
                self.db.add(inst)
                self.db.flush()
            return True
        except IntegrityError:
            return False

    def instance(self, instance_id: int, *, for_update: bool = False) -> XpWorkflowInstance | None:
        q = select(XpWorkflowInstance).where(XpWorkflowInstance.id == instance_id)
        if for_update:
            # Serialises decisions on one request: a concurrent second approval waits,
            # then sees the task already decided and gets 409 (FR-WORKFLOW-003).
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def instances_of(self, user_id: int, *, limit: int = 100) -> list[XpWorkflowInstance]:
        return list(
            self.db.execute(
                select(XpWorkflowInstance)
                .where(XpWorkflowInstance.requester_user_id == user_id)
                .order_by(XpWorkflowInstance.id.desc())
                .limit(limit)
            ).scalars()
        )

    def all_instances(self, *, state: str | None, limit: int, offset: int) -> tuple[list, int]:
        q = select(XpWorkflowInstance)
        if state:
            q = q.where(XpWorkflowInstance.state == state)
        total = self.db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = self.db.execute(
            q.order_by(XpWorkflowInstance.id.desc()).limit(limit).offset(offset)
        ).scalars()
        return list(rows), int(total)

    def pending_leave_days(self, user_id: int, leave_type: str, year: int) -> int:
        rows = self.db.execute(
            select(XpWorkflowInstance.payload)
            .join(
                XpWorkflowDefinition,
                XpWorkflowDefinition.id == XpWorkflowInstance.definition_id,
            )
            .where(
                XpWorkflowInstance.requester_user_id == user_id,
                XpWorkflowDefinition.category == "leave",
                XpWorkflowInstance.state.in_(("submitted", "pending_approval")),
            )
        ).scalars()
        return sum(
            int(p.get("days", 0))
            for p in rows
            if p.get("leave_type") == leave_type and str(p.get("start_date", ""))[:4] == str(year)
        )

    # Tasks & history -------------------------------------------------------------
    def tasks(self, instance_id: int) -> list[XpWorkflowTask]:
        return list(
            self.db.execute(
                select(XpWorkflowTask)
                .where(XpWorkflowTask.instance_id == instance_id)
                .order_by(XpWorkflowTask.id)
            ).scalars()
        )

    def task(self, task_id: int) -> XpWorkflowTask | None:
        return self.db.get(XpWorkflowTask, task_id)

    def open_tasks_for(
        self, employee_id: int | None, groups: Iterable[str], exclude_user_id: int
    ) -> list[tuple[XpWorkflowTask, XpWorkflowInstance]]:
        conds = []
        if employee_id is not None:
            conds.append(XpWorkflowTask.assignee_employee_id == employee_id)
        group_list = list(groups)
        if group_list:
            conds.append(XpWorkflowTask.assignee_group.in_(group_list))
        if not conds:
            return []
        rows = self.db.execute(
            select(XpWorkflowTask, XpWorkflowInstance)
            .join(XpWorkflowInstance, XpWorkflowInstance.id == XpWorkflowTask.instance_id)
            .where(
                XpWorkflowTask.status == "pending",
                or_(*conds),
                XpWorkflowInstance.requester_user_id != exclude_user_id,
            )
            .order_by(XpWorkflowTask.created_at, XpWorkflowTask.id)
        ).all()
        return [(t, i) for t, i in rows]

    def history(self, instance_id: int) -> list[XpWorkflowHistory]:
        return list(
            self.db.execute(
                select(XpWorkflowHistory)
                .where(XpWorkflowHistory.instance_id == instance_id)
                .order_by(XpWorkflowHistory.id)
            ).scalars()
        )

    # Documents --------------------------------------------------------------------
    def documents(self, instance_id: int) -> list[XpWorkflowDocument]:
        return list(
            self.db.execute(
                select(XpWorkflowDocument)
                .where(XpWorkflowDocument.instance_id == instance_id)
                .order_by(XpWorkflowDocument.id)
            ).scalars()
        )

    def document(self, document_id: int) -> XpWorkflowDocument | None:
        return self.db.get(XpWorkflowDocument, document_id)

    def document_usage(self, user_id: int) -> tuple[int, int]:
        """(files, bytes) a user has uploaded across all requests."""
        files, used = self.db.execute(
            select(func.count(), func.coalesce(func.sum(XpWorkflowDocument.size_bytes), 0)).where(
                XpWorkflowDocument.uploaded_by_user_id == user_id
            )
        ).one()
        return int(files), int(used)

    def counts_for_requester(self, user_id: int) -> dict[str, int]:
        rows = self.db.execute(
            select(XpWorkflowInstance.state, func.count())
            .where(XpWorkflowInstance.requester_user_id == user_id)
            .group_by(XpWorkflowInstance.state)
        ).all()
        return {s: int(c) for s, c in rows}
