"""Module 2 onboarding and offboarding: SQL access (infrastructure). No rules, no authorization.

One read-only helper (``hire_context``) looks at the recruiting tables, which belong to the
same Module 2. Nothing here writes to them.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.talent.lifecycle.models import (
    TaAccessGrant,
    TaAccessRequest,
    TaAccessSystem,
    TaChecklistTemplate,
    TaChecklistTemplateItem,
    TaLifecycleCase,
    TaLifecycleDocument,
    TaLifecycleFile,
    TaLifecycleTask,
)
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaCandidate,
    TaHireDecision,
    TaRequisition,
)

CHUNK = 500


def _chunks(ids: Iterable[int]) -> list[list[int]]:
    items = sorted(set(ids))
    return [items[i : i + CHUNK] for i in range(0, len(items), CHUNK)]


@dataclass(frozen=True)
class HireContext:
    """What the onboarding case needs from a hired application."""

    application_id: int
    candidate_name: str | None  # None for an internal applicant
    internal_employee_id: int | None
    department_id: int
    hiring_manager_id: int
    job_title: str
    position_id: int | None
    decided_by_user_id: int | None
    outcome: str | None


@dataclass(frozen=True)
class CaseScope:
    """Which cases a non-HR caller may list."""

    employee_id: int
    team: frozenset[int]


@dataclass(frozen=True)
class CaseCounts:
    tasks_done: int
    tasks_total: int
    docs_done: int
    docs_total: int


class LifecycleRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, row: object) -> None:
        self._db.add(row)
        self._db.flush()

    def add_case(self, row: TaLifecycleCase) -> bool:
        """Insert a case. False when a unique rule refused it (same application, or the person
        already has an open case of this kind). The savepoint keeps the request usable."""
        try:
            with self._db.begin_nested():
                self._db.add(row)
                self._db.flush()
        except IntegrityError:
            return False
        return True

    def add_all(self, rows: Sequence[object]) -> None:
        self._db.add_all(rows)
        self._db.flush()

    def flush(self) -> None:
        self._db.flush()

    # --- recruiting (read only) -----------------------------------------------------

    def hire_context(self, application_id: int) -> HireContext | None:
        row = self._db.execute(
            select(TaApplication, TaCandidate, TaRequisition, TaHireDecision)
            .select_from(TaApplication)
            .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
            .outerjoin(TaCandidate, TaCandidate.id == TaApplication.candidate_id)
            .outerjoin(TaHireDecision, TaHireDecision.application_id == TaApplication.id)
            .where(TaApplication.id == application_id)
        ).first()
        if row is None:
            return None
        app, candidate, req, decision = row
        return HireContext(
            application_id=app.id,
            candidate_name=candidate.display_name if candidate else None,
            internal_employee_id=app.employee_id,
            department_id=req.department_id,
            hiring_manager_id=req.hiring_manager_employee_id,
            job_title=req.title,
            position_id=req.position_id,
            decided_by_user_id=decision.decided_by_user_id if decision else None,
            outcome=decision.outcome if decision else None,
        )

    # --- templates ------------------------------------------------------------------

    def template(self, template_id: int) -> TaChecklistTemplate | None:
        return self._db.get(TaChecklistTemplate, template_id)

    def templates(self, *, include_inactive: bool) -> list[TaChecklistTemplate]:
        q = select(TaChecklistTemplate).order_by(
            TaChecklistTemplate.kind, TaChecklistTemplate.name, TaChecklistTemplate.id.desc()
        )
        if not include_inactive:
            q = q.where(TaChecklistTemplate.active.is_(True))
        return list(self._db.execute(q).scalars())

    def active_templates(self, kind: str) -> list[TaChecklistTemplate]:
        return list(
            self._db.execute(
                select(TaChecklistTemplate)
                .where(TaChecklistTemplate.kind == kind, TaChecklistTemplate.active.is_(True))
                .order_by(TaChecklistTemplate.id)
            ).scalars()
        )

    def active_template_for(
        self, kind: str, department_id: int | None
    ) -> TaChecklistTemplate | None:
        q = select(TaChecklistTemplate).where(
            TaChecklistTemplate.kind == kind, TaChecklistTemplate.active.is_(True)
        )
        if department_id is None:
            q = q.where(TaChecklistTemplate.department_id.is_(None))
        else:
            q = q.where(TaChecklistTemplate.department_id == department_id)
        return self._db.execute(q.limit(1)).scalars().first()

    def items_of(self, template_ids: Iterable[int]) -> dict[int, list[TaChecklistTemplateItem]]:
        out: dict[int, list[TaChecklistTemplateItem]] = {}
        for chunk in _chunks(template_ids):
            rows = self._db.execute(
                select(TaChecklistTemplateItem)
                .where(TaChecklistTemplateItem.template_id.in_(chunk))
                .order_by(TaChecklistTemplateItem.template_id, TaChecklistTemplateItem.position)
            ).scalars()
            for r in rows:
                out.setdefault(r.template_id, []).append(r)
        return out

    # --- access systems -------------------------------------------------------------

    def ensure_system(self, key: str, name: str) -> None:
        """Create a system row on first use (the PeopleOS sign-in row is not seeded)."""
        if self._db.get(TaAccessSystem, key) is None:
            self._db.add(TaAccessSystem(key=key, name=name, owner_department_id=None))
            self._db.flush()

    def systems(self) -> list[TaAccessSystem]:
        return list(
            self._db.execute(select(TaAccessSystem).order_by(TaAccessSystem.name)).scalars()
        )

    # --- cases ----------------------------------------------------------------------

    def case(self, case_id: int, *, for_update: bool = False) -> TaLifecycleCase | None:
        if for_update:
            return self._db.execute(
                select(TaLifecycleCase).where(TaLifecycleCase.id == case_id).with_for_update()
            ).scalar_one_or_none()
        return self._db.get(TaLifecycleCase, case_id)

    def case_for_application(self, application_id: int) -> TaLifecycleCase | None:
        return self._db.execute(
            select(TaLifecycleCase).where(TaLifecycleCase.application_id == application_id)
        ).scalar_one_or_none()

    def case_by_key(self, user_id: int, key: str) -> TaLifecycleCase | None:
        return self._db.execute(
            select(TaLifecycleCase).where(
                TaLifecycleCase.created_by_user_id == user_id,
                TaLifecycleCase.idempotency_key == key,
            )
        ).scalar_one_or_none()

    def open_case(self, employee_id: int, kind: str) -> TaLifecycleCase | None:
        return self._db.execute(
            select(TaLifecycleCase).where(
                TaLifecycleCase.employee_id == employee_id,
                TaLifecycleCase.kind == kind,
                TaLifecycleCase.status.in_(("draft", "pending_approval", "active")),
            )
        ).scalar_one_or_none()

    def cases(
        self,
        *,
        kind: str | None,
        status: str | None,
        scope: CaseScope | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TaLifecycleCase], int]:
        q = select(TaLifecycleCase)
        if kind:
            q = q.where(TaLifecycleCase.kind == kind)
        if status:
            q = q.where(TaLifecycleCase.status == status)
        if scope is not None:
            me = scope.employee_id
            visible = ("active", "completed")
            holds = select(TaLifecycleTask.case_id).where(
                TaLifecycleTask.assignee_employee_id == me
            )
            team_terms = [TaLifecycleCase.employee_id.in_(c) for c in _chunks(scope.team)]
            q = q.where(
                or_(
                    TaLifecycleCase.manager_employee_id == me,
                    *team_terms,
                    and_(TaLifecycleCase.employee_id == me, TaLifecycleCase.status.in_(visible)),
                    and_(TaLifecycleCase.id.in_(holds), TaLifecycleCase.status.in_(visible)),
                )
            )
        total = self._db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = self._db.execute(
            q.order_by(TaLifecycleCase.created_at.desc(), TaLifecycleCase.id.desc())
            .limit(limit)
            .offset(offset)
        ).scalars()
        return list(rows), int(total)

    def holds_task(self, case_id: int, employee_id: int) -> bool:
        return (
            self._db.execute(
                select(TaLifecycleTask.id)
                .where(
                    TaLifecycleTask.case_id == case_id,
                    TaLifecycleTask.assignee_employee_id == employee_id,
                )
                .limit(1)
            ).first()
            is not None
        )

    def counts(self, case_ids: Collection[int]) -> dict[int, CaseCounts]:
        tasks: dict[int, tuple[int, int]] = {}
        docs: dict[int, tuple[int, int]] = {}
        for chunk in _chunks(case_ids):
            for case_id, status, n in self._db.execute(
                select(TaLifecycleTask.case_id, TaLifecycleTask.status, func.count())
                .where(TaLifecycleTask.case_id.in_(chunk))
                .group_by(TaLifecycleTask.case_id, TaLifecycleTask.status)
            ):
                done, total = tasks.get(case_id, (0, 0))
                tasks[case_id] = (done + (n if status in ("done", "skipped") else 0), total + n)
            for case_id, status, n in self._db.execute(
                select(TaLifecycleDocument.case_id, TaLifecycleDocument.status, func.count())
                .where(TaLifecycleDocument.case_id.in_(chunk))
                .group_by(TaLifecycleDocument.case_id, TaLifecycleDocument.status)
            ):
                done, total = docs.get(case_id, (0, 0))
                docs[case_id] = (done + (n if status in ("verified", "waived") else 0), total + n)
        out = {}
        for case_id in set(case_ids):
            td, tt = tasks.get(case_id, (0, 0))
            dd, dt = docs.get(case_id, (0, 0))
            out[case_id] = CaseCounts(td, tt, dd, dt)
        return out

    # --- tasks ----------------------------------------------------------------------

    def task(self, task_id: int, *, for_update: bool = False) -> TaLifecycleTask | None:
        if for_update:
            return self._db.execute(
                select(TaLifecycleTask).where(TaLifecycleTask.id == task_id).with_for_update()
            ).scalar_one_or_none()
        return self._db.get(TaLifecycleTask, task_id)

    def tasks_of(self, case_id: int) -> list[TaLifecycleTask]:
        return list(
            self._db.execute(
                select(TaLifecycleTask)
                .where(TaLifecycleTask.case_id == case_id)
                .order_by(TaLifecycleTask.due_date, TaLifecycleTask.id)
            ).scalars()
        )

    def my_tasks(
        self, *, employee_id: int | None, hr_group: bool, include_closed: bool
    ) -> list[tuple[TaLifecycleTask, TaLifecycleCase]]:
        terms = []
        if employee_id is not None:
            terms.append(TaLifecycleTask.assignee_employee_id == employee_id)
        if hr_group:
            terms.append(TaLifecycleTask.assignee_role == "hr")
        if not terms:
            return []
        q = (
            select(TaLifecycleTask, TaLifecycleCase)
            .join(TaLifecycleCase, TaLifecycleCase.id == TaLifecycleTask.case_id)
            .where(or_(*terms), TaLifecycleCase.status == "active")
            .order_by(TaLifecycleTask.due_date, TaLifecycleTask.id)
        )
        if not include_closed:
            q = q.where(TaLifecycleTask.status.in_(("open", "blocked")))
        return [(t, c) for t, c in self._db.execute(q.limit(500)).all()]

    def overdue_tasks(self, today: date) -> list[tuple[TaLifecycleTask, TaLifecycleCase]]:
        q = (
            select(TaLifecycleTask, TaLifecycleCase)
            .join(TaLifecycleCase, TaLifecycleCase.id == TaLifecycleTask.case_id)
            .where(
                TaLifecycleCase.status == "active",
                TaLifecycleTask.status.in_(("open", "blocked")),
                TaLifecycleTask.due_date < today,
                TaLifecycleTask.overdue_notified_at.is_(None),
            )
            .order_by(TaLifecycleTask.id)
        )
        return [(t, c) for t, c in self._db.execute(q.limit(1000)).all()]

    # --- documents ------------------------------------------------------------------

    def document(self, document_id: int, *, for_update: bool = False) -> TaLifecycleDocument | None:
        if for_update:
            return self._db.execute(
                select(TaLifecycleDocument)
                .where(TaLifecycleDocument.id == document_id)
                .with_for_update()
            ).scalar_one_or_none()
        return self._db.get(TaLifecycleDocument, document_id)

    def documents_of(self, case_id: int) -> list[TaLifecycleDocument]:
        return list(
            self._db.execute(
                select(TaLifecycleDocument)
                .where(TaLifecycleDocument.case_id == case_id)
                .order_by(TaLifecycleDocument.id)
            ).scalars()
        )

    # --- access grants --------------------------------------------------------------

    def grants_of_case(self, case_id: int) -> list[TaAccessGrant]:
        return list(
            self._db.execute(
                select(TaAccessGrant)
                .where(TaAccessGrant.case_id == case_id)
                .order_by(TaAccessGrant.id)
            ).scalars()
        )

    def grants_of_employee(self, employee_id: int) -> list[TaAccessGrant]:
        return list(
            self._db.execute(
                select(TaAccessGrant)
                .where(TaAccessGrant.employee_id == employee_id)
                .order_by(TaAccessGrant.id)
            ).scalars()
        )

    def active_grants(self, employee_id: int) -> list[TaAccessGrant]:
        return [g for g in self.grants_of_employee(employee_id) if g.status == "active"]

    def grant_for_task(self, task_id: int) -> TaAccessGrant | None:
        return (
            self._db.execute(
                select(TaAccessGrant).where(
                    or_(
                        TaAccessGrant.granted_task_id == task_id,
                        TaAccessGrant.revoked_task_id == task_id,
                    )
                )
            )
            .scalars()
            .first()
        )

    # --- access requests (outbox of the access provisioner) ---------------------------

    def access_request(
        self, request_id: int, *, for_update: bool = False
    ) -> TaAccessRequest | None:
        if for_update:
            return self._db.execute(
                select(TaAccessRequest).where(TaAccessRequest.id == request_id).with_for_update()
            ).scalar_one_or_none()
        return self._db.get(TaAccessRequest, request_id)

    def access_requests_of_tasks(self, task_ids: Collection[int]) -> dict[int, TaAccessRequest]:
        """The newest request per task."""
        out: dict[int, TaAccessRequest] = {}
        for chunk in _chunks(task_ids):
            rows = self._db.execute(
                select(TaAccessRequest)
                .where(TaAccessRequest.task_id.in_(chunk))
                .order_by(TaAccessRequest.id)
            ).scalars()
            for r in rows:
                if r.task_id is not None:
                    out[r.task_id] = r
        return out

    def due_access_request(
        self,
        now: datetime,
        max_attempts: int,
        *,
        case_id: int | None = None,
        exclude: Collection[int] = (),
    ) -> TaAccessRequest | None:
        """Claim one webhook request that is due. Other workers skip a locked row."""
        q = select(TaAccessRequest).where(
            TaAccessRequest.mode == "webhook",
            TaAccessRequest.status.in_(("requested", "failed")),
            TaAccessRequest.next_attempt_at.is_not(None),
            TaAccessRequest.next_attempt_at <= now,
            TaAccessRequest.attempts < max_attempts,
        )
        if case_id is not None:
            q = q.where(TaAccessRequest.case_id == case_id)
        if exclude:
            q = q.where(TaAccessRequest.id.not_in(list(exclude)))
        q = q.order_by(TaAccessRequest.next_attempt_at, TaAccessRequest.id).limit(1)
        if self._db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        return self._db.execute(q).scalar_one_or_none()

    def grant(self, grant_id: int) -> TaAccessGrant | None:
        return self._db.get(TaAccessGrant, grant_id)

    # --- files ------------------------------------------------------------------------

    def file(self, file_id: int) -> TaLifecycleFile | None:
        return self._db.get(TaLifecycleFile, file_id)

    def files_of_case(self, case_id: int) -> list[TaLifecycleFile]:
        return list(
            self._db.execute(
                select(TaLifecycleFile)
                .where(TaLifecycleFile.case_id == case_id)
                .order_by(TaLifecycleFile.id)
            ).scalars()
        )

    def _files_by(self, ids: Iterable[int], *, by_task: bool) -> dict[int, list[TaLifecycleFile]]:
        column = TaLifecycleFile.task_id if by_task else TaLifecycleFile.document_id
        out: dict[int, list[TaLifecycleFile]] = {}
        for chunk in _chunks(ids):
            rows = self._db.execute(
                select(TaLifecycleFile).where(column.in_(chunk)).order_by(TaLifecycleFile.id)
            ).scalars()
            for f in rows:
                key = f.task_id if by_task else f.document_id
                if key is not None:
                    out.setdefault(key, []).append(f)
        return out

    def files_of_tasks(self, task_ids: Iterable[int]) -> dict[int, list[TaLifecycleFile]]:
        return self._files_by(task_ids, by_task=True)

    def files_of_documents(self, document_ids: Iterable[int]) -> dict[int, list[TaLifecycleFile]]:
        return self._files_by(document_ids, by_task=False)

    def file_count(self, *, task_id: int | None = None, document_id: int | None = None) -> int:
        q = select(func.count()).select_from(TaLifecycleFile)
        if task_id is not None:
            q = q.where(TaLifecycleFile.task_id == task_id)
        if document_id is not None:
            q = q.where(TaLifecycleFile.document_id == document_id)
        return int(self._db.execute(q).scalar_one())

    def delete(self, row: object) -> None:
        self._db.delete(row)
        self._db.flush()

    def delete_files_of_case(self, case_id: int) -> int:
        rows = self.files_of_case(case_id)
        for r in rows:
            self._db.delete(r)
        self._db.flush()
        return len(rows)

    def expired_files(self, closed_before: datetime, limit: int) -> list[TaLifecycleFile]:
        """Files of completed cases that closed before ``closed_before`` (retention)."""
        return list(
            self._db.execute(
                select(TaLifecycleFile)
                .join(TaLifecycleCase, TaLifecycleCase.id == TaLifecycleFile.case_id)
                .where(
                    TaLifecycleCase.status == "completed",
                    TaLifecycleCase.closed_at.is_not(None),
                    TaLifecycleCase.closed_at < closed_before,
                )
                .order_by(TaLifecycleFile.id)
                .limit(limit)
            ).scalars()
        )
