"""Workflow engine application service (PDF §4.2.2; FR-WORKFLOW-001…009).

Every transition goes through ``state_machine.next_state``; every decision through
``policy.can_act``. A transition, its history row, its audit event and its outbox
notification are written in one transaction, so they commit together or not at all.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory, DepartmentDTO, InsufficientLeave, LeaveLedger
from app.modules.experience.support import deny, record
from app.modules.experience.workflows import documents as docs
from app.modules.experience.workflows import policy
from app.modules.experience.workflows.forms import (
    FieldSpec,
    FormError,
    check_schema,
    validate_payload,
    working_days,
)
from app.modules.experience.workflows.models import (
    XpWorkflowDefinition,
    XpWorkflowDocument,
    XpWorkflowHistory,
    XpWorkflowInstance,
    XpWorkflowStep,
    XpWorkflowTask,
)
from app.modules.experience.workflows.repository import WorkflowRepository
from app.modules.experience.workflows.state_machine import (
    Action,
    InvalidTransition,
    State,
    next_state,
)
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal, Role, permissions_for
from app.platform.notifications.service import EventPublisher

CATEGORIES = frozenset({"leave", "document", "onboarding", "general"})
LEAVE_FIELDS = {"leave_type": "select", "start_date": "date", "end_date": "date"}
MAX_STEPS = 6


class InvalidRequest(AppError):
    status_code = 422
    code = "invalid_request"

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


class IdempotencyKeyReused(InvalidRequest):
    code = "idempotency_key_reused"


# --- Views returned to the API layer -------------------------------------------------


@dataclass(frozen=True)
class StepView:
    position: int
    name: str
    assignee: str
    assignee_label: str


@dataclass(frozen=True)
class TeamView:
    code: str
    name: str
    approvers: int  # accounts in the department that hold workflow:approve


@dataclass(frozen=True)
class DocumentFieldView:
    name: str
    label: str
    value: str


@dataclass(frozen=True)
class DocumentView:
    id: int
    filename: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime
    uploaded_by: str
    kind: str
    kind_label: str
    suggested_kind: str
    matched_keywords: list[str]
    fields: list[DocumentFieldView]
    suggested_fields: list[DocumentFieldView]
    review_status: str  # suggested | confirmed | corrected
    reviewed_by: str | None
    reviewed_at: datetime | None


@dataclass(frozen=True)
class DocumentContent:
    filename: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class DefinitionView:
    id: int
    key: str
    version: int
    name: str
    description: str
    category: str
    fields: list[dict[str, Any]]
    steps: list[StepView]
    fulfilment_group: str | None
    fulfilment_name: str | None
    is_active: bool


@dataclass(frozen=True)
class TaskView:
    id: int
    kind: str
    position: int
    name: str
    assignee_label: str
    status: str
    decided_by: str | None
    decided_at: datetime | None
    comment: str | None


@dataclass(frozen=True)
class HistoryView:
    from_state: str | None
    to_state: str
    action: str
    actor: str
    comment: str | None
    at: datetime


@dataclass(frozen=True)
class InstanceView:
    id: int
    definition_key: str
    definition_name: str
    category: str
    title: str
    state: str
    requester_name: str
    created_at: datetime
    updated_at: datetime
    current_task: str | None


@dataclass(frozen=True)
class InstanceDetail:
    instance: InstanceView
    payload: dict[str, Any]
    fields: list[dict[str, Any]]
    tasks: list[TaskView]
    history: list[HistoryView]
    my_task_id: int | None
    can_cancel: bool
    can_view_documents: bool = False
    can_add_documents: bool = False
    can_review_documents: bool = False


@dataclass(frozen=True)
class InboxItem:
    task_id: int
    task_name: str
    kind: str
    instance: InstanceView
    waiting_since: datetime


@dataclass
class DefinitionInput:
    name: str
    description: str
    category: str
    fields: list[dict[str, Any]]
    steps: list[dict[str, str]]
    fulfilment_group: str | None = None
    fulfilment_name: str | None = None
    key: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _group_label(group: str | None, teams: dict[str, DepartmentDTO]) -> str:
    code = policy.team_code(group)
    if code is not None:
        return f"{teams[code].name} team" if code in teams else "Department team"
    return {"hr": "People team", "hr_admin": "HR administrators", "manager": "Line manager"}.get(
        group or "", "Unassigned"
    )


def _assignee_label(
    t: XpWorkflowTask, names: dict[int, str], teams: dict[str, DepartmentDTO]
) -> str:
    if t.assignee_employee_id is not None:
        return names.get(t.assignee_employee_id, "Line manager")
    return _group_label(t.assignee_group, teams)


def _doc_fields(rows: list[dict[str, str]] | None) -> list[DocumentFieldView]:
    return [DocumentFieldView(r["name"], r["label"], r["value"]) for r in rows or []]


class WorkflowService:
    def __init__(
        self,
        repo: WorkflowRepository,
        directory: CoreHRDirectory,
        ledger: LeaveLedger,
        accounts: AccountDirectory,
        publisher: EventPublisher,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._dir = directory
        self._ledger = ledger
        self._accounts = accounts
        self._pub = publisher
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._teams_cache: dict[str, DepartmentDTO] | None = None

    # --- Department teams (FR-WORKFLOW-013) -------------------------------------------

    def _teams(self) -> dict[str, DepartmentDTO]:
        """Departments by code, read from Module 1 through the port."""
        if self._teams_cache is None:
            self._teams_cache = {d.code: d for d in self._dir.departments()}
        return self._teams_cache

    def _team_of(self, p: Principal) -> str | None:
        """The caller's department code, used only to match ``dept:<code>`` steps."""
        if p.employee_id is None or not p.has(Permission.WORKFLOW_APPROVE):
            return None
        emp = self._dir.get(p.employee_id)
        if emp is None:
            return None
        return next((c for c, d in self._teams().items() if d.id == emp.department_id), None)

    def _team_approvers(self, code: str) -> list[int]:
        """User ids of active accounts in the department that hold workflow:approve."""
        dept = self._teams().get(code)
        if dept is None:
            return []
        roles = [r for r in Role if Permission.WORKFLOW_APPROVE in permissions_for(r)]
        out = []
        for acc in self._accounts.with_roles(roles):
            if acc.employee_id is None:
                continue
            emp = self._dir.get(acc.employee_id)
            if emp is not None and emp.department_id == dept.id:
                out.append(acc.user_id)
        return out

    def teams(self) -> list[TeamView]:
        """Departments a builder step can be routed to, with how many approvers each has."""
        return [
            TeamView(code, d.name, len(self._team_approvers(code)))
            for code, d in sorted(self._teams().items(), key=lambda kv: kv[1].name)
        ]

    # --- Definitions --------------------------------------------------------------

    def _definition_view(
        self, d: XpWorkflowDefinition, steps: list[XpWorkflowStep]
    ) -> DefinitionView:
        teams = self._teams()
        return DefinitionView(
            id=d.id,
            key=d.key,
            version=d.version,
            name=d.name,
            description=d.description,
            category=d.category,
            fields=list(d.fields),
            steps=[
                StepView(s.position, s.name, s.assignee, _group_label(s.assignee, teams))
                for s in steps
            ],
            fulfilment_group=d.fulfilment_group,
            fulfilment_name=d.fulfilment_name,
            is_active=d.is_active,
        )

    def definitions(self) -> list[DefinitionView]:
        defs = self._repo.active_definitions()
        steps = self._repo.steps_for(d.id for d in defs)
        return [self._definition_view(d, steps.get(d.id, [])) for d in defs]

    def save_definition(self, p: Principal, data: DefinitionInput) -> DefinitionView:
        """Create a definition, or a new version of an existing key (workflow builder)."""
        if data.category not in CATEGORIES:
            raise InvalidRequest("Unknown request category.", field="category")
        try:
            specs = [FieldSpec.from_dict(f) for f in data.fields]
            check_schema(specs)
        except (KeyError, TypeError) as exc:
            raise InvalidRequest("Every field needs a name, label and type.") from exc
        except FormError as exc:
            raise InvalidRequest(exc.message, field=exc.field) from exc
        if data.category == "leave" and _bad_leave_schema(specs):
            raise InvalidRequest(
                "Leave requests need a required choice field leave_type and required date "
                "fields start_date and end_date.",
                field="fields",
            )
        if not 1 <= len(data.steps) <= MAX_STEPS:
            raise InvalidRequest(
                f"A request needs between 1 and {MAX_STEPS} approval steps.", field="steps"
            )
        team_codes = frozenset(self._teams())
        for s in data.steps:
            if (
                not policy.is_valid_step_assignee(str(s.get("assignee", "")), team_codes)
                or not str(s.get("name", "")).strip()
            ):
                raise InvalidRequest("Each step needs a name and a valid approver.", field="steps")
        if data.fulfilment_group is not None and (
            data.fulfilment_group not in policy.ASSIGNEE_GROUPS
            or not (data.fulfilment_name or "").strip()
        ):
            raise InvalidRequest("The follow-up task needs a name and a team.", field="fulfilment")

        key = data.key or _slug(data.name)
        if not key:
            raise InvalidRequest("The name must contain letters or digits.", field="name")
        version = self._repo.latest_version(key) + 1
        if version > 1:
            existing = self._repo.active_definition(key)
            if existing is not None and existing.category != data.category:
                raise InvalidRequest("A new version cannot change the category.", field="category")
        self._repo.deactivate(key)
        d = XpWorkflowDefinition(
            key=key,
            version=version,
            name=data.name.strip(),
            description=data.description.strip(),
            category=data.category,
            fields=[s.to_dict() for s in specs],
            fulfilment_group=data.fulfilment_group,
            fulfilment_name=(data.fulfilment_name or "").strip() or None,
            is_active=True,
            created_at=self._clock.now(),
            created_by_user_id=p.user_id,
        )
        self._repo.add(d)
        steps = []
        for i, s in enumerate(data.steps, start=1):
            step = XpWorkflowStep(
                definition_id=d.id, position=i, name=s["name"].strip(), assignee=s["assignee"]
            )
            self._repo.add(step)
            steps.append(step)
        record(
            self._audit,
            self._meta,
            p,
            "workflow.definition_saved",
            f"workflow_definition:{key}",
            {"version": version, "steps": len(steps)},
        )
        return self._definition_view(d, steps)

    def deactivate_definition(self, p: Principal, key: str) -> None:
        if self._repo.active_definition(key) is None:
            raise NotFound("No active request type with that key.")
        self._repo.deactivate(key)
        record(
            self._audit, self._meta, p, "workflow.definition_retired", f"workflow_definition:{key}"
        )

    # --- Submitting -----------------------------------------------------------------

    def submit(
        self,
        p: Principal,
        key: str,
        payload: dict[str, Any],
        idempotency_key: str | None,
    ) -> tuple[InstanceView, bool]:
        """Start a request. Returns (instance, created). A repeated idempotency key
        returns the original instance instead of creating a second one (FR-WORKFLOW-007),
        provided the body is the same; a reused key with a different body is a 422."""
        digest = _request_hash(key, payload)
        if idempotency_key:
            existing = self._repo.by_idempotency_key(p.user_id, idempotency_key)
            if existing is not None:
                return self._replay(existing, digest), False

        d = self._repo.active_definition(key)
        if d is None:
            raise NotFound("This request type does not exist or has been retired.")
        steps = self._repo.steps(d.id)
        specs = [FieldSpec.from_dict(f) for f in d.fields]
        if d.category == "leave" and _bad_leave_schema(specs):
            # Defensive: a definition stored outside the builder's checks.
            raise InvalidRequest(
                "This leave request type is misconfigured. Ask the People team to fix it."
            )
        try:
            cleaned = validate_payload(specs, payload)
        except FormError as exc:
            raise InvalidRequest(exc.message, field=exc.field) from exc
        if d.category == "leave":
            cleaned = self._check_leave(p, cleaned)
        # Fail before writing anything if the first step has nobody to act on it, or a later
        # department step has no approver other than the requester (FR-WORKFLOW-013).
        self._assign(p.user_id, p.employee_id, steps[0])
        for later in steps[1:]:
            if policy.team_code(later.assignee) is not None:
                self._assign(p.user_id, p.employee_id, later)

        now = self._clock.now()
        inst = XpWorkflowInstance(
            definition_id=d.id,
            requester_user_id=p.user_id,
            requester_employee_id=p.employee_id,
            title=_title(d, cleaned),
            state=State.DRAFT.value,
            current_step=0,
            payload=cleaned,
            idempotency_key=idempotency_key,
            request_hash=digest if idempotency_key else None,
            created_at=now,
            updated_at=now,
        )
        if not self._repo.insert_instance(inst):
            # A concurrent request with the same key won the race: return its instance.
            existing = self._repo.by_idempotency_key(p.user_id, idempotency_key or "")
            if existing is None:  # pragma: no cover - only if the winner rolled back
                raise Conflict("The request could not be saved. Try again.")
            return self._replay(existing, digest), False

        self._move(inst, Action.SUBMIT, p)
        self._move(inst, Action.ROUTE, None)
        task = self._open_step(inst, steps[0])
        record(
            self._audit,
            self._meta,
            p,
            "workflow.submitted",
            f"workflow:{inst.id}",
            {"definition": d.key, "version": d.version},
        )
        self._notify_assignees(
            inst,
            task,
            "workflow.task_assigned",
            f"New request to review: {inst.title}",
            f"{p.display_name} submitted a request that needs your decision.",
        )
        return self._instance_view(inst), True

    def _replay(self, existing: XpWorkflowInstance, digest: str) -> InstanceView:
        # Rows saved before hashes were stored (request_hash NULL) keep the old behaviour.
        if existing.request_hash is not None and existing.request_hash != digest:
            raise IdempotencyKeyReused(
                "This Idempotency-Key was already used for a different request.",
                field="idempotency_key",
            )
        return self._instance_view(existing)

    def _check_leave(self, p: Principal, cleaned: dict[str, Any]) -> dict[str, Any]:
        if p.employee_id is None:
            raise InvalidRequest("Only employees can request leave.")
        start = date.fromisoformat(cleaned["start_date"])
        end = date.fromisoformat(cleaned["end_date"])
        today = self._clock.now().date()
        if start < today:
            raise InvalidRequest("Leave cannot start in the past.", field="start_date")
        if end < start:
            raise InvalidRequest("The end date is before the start date.", field="end_date")
        if end.year != start.year:
            raise InvalidRequest(
                "Split leave that crosses the new year into two requests.", field="end_date"
            )
        days = working_days(start, end)
        if days == 0:
            raise InvalidRequest("The selected dates contain no working days.", field="end_date")
        balances = {b.leave_type: b for b in self._dir.leave_balances(p.employee_id, start.year)}
        balance = balances.get(cleaned["leave_type"])
        pending = self._repo.pending_leave_days(p.user_id, cleaned["leave_type"], start.year)
        remaining = (balance.remaining_days if balance else Decimal(0)) - pending
        if days > remaining:
            raise InvalidRequest(
                f"This needs {days} working days but you have {remaining} left "
                f"(including requests still waiting for approval).",
                field="end_date",
            )
        return {**cleaned, "days": days}

    # --- Reading ----------------------------------------------------------------------

    def my_requests(self, p: Principal) -> list[InstanceView]:
        return self._views(self._repo.instances_of(p.user_id))

    def all_requests(
        self, *, state: str | None, limit: int, offset: int
    ) -> tuple[list[InstanceView], int]:
        rows, total = self._repo.all_instances(state=state, limit=limit, offset=offset)
        return self._views(rows), total

    def inbox(self, p: Principal) -> list[InboxItem]:
        if not p.has(Permission.WORKFLOW_APPROVE):
            return []
        groups = [g for g, roles in policy.ASSIGNEE_GROUPS.items() if p.role in roles]
        team = self._team_of(p)
        if team is not None:
            groups.append(policy.team_assignee(team))
        rows = self._repo.open_tasks_for(p.employee_id, groups, exclude_user_id=p.user_id)
        views = {v.id: v for v in self._views([i for _, i in rows])}
        return [
            InboxItem(t.id, t.name, t.kind, views[i.id], t.created_at)
            for t, i in rows
            if i.id in views
        ]

    def summary(self, p: Principal) -> dict[str, int]:
        counts = self._repo.counts_for_requester(p.user_id)
        return {
            "open_requests": counts.get("pending_approval", 0) + counts.get("in_progress", 0),
            "awaiting_my_decision": len(self.inbox(p)),
        }

    def detail(self, p: Principal, instance_id: int) -> InstanceDetail:
        inst = self._repo.instance(instance_id)
        if inst is None:
            raise NotFound("Request not found.")
        tasks = self._repo.tasks(inst.id)
        refs = [policy.TaskRef(t.status, t.assignee_employee_id, t.assignee_group) for t in tasks]
        team = (
            self._dir.reports_of(p.employee_id)
            if p.employee_id is not None and p.has(Permission.EMPLOYEE_READ_TEAM)
            else frozenset()
        )
        my_team = self._team_of(p)
        if not policy.can_view(
            p,
            requester_user_id=inst.requester_user_id,
            requester_employee_id=inst.requester_employee_id,
            tasks=refs,
            team_ids=team,
            team=my_team,
        ):
            raise deny(self._audit, self._meta, p, f"workflow:{inst.id}", "not_participant")
        d = self._repo.definition(inst.definition_id)
        assert d is not None
        names = self._employee_names(t.assignee_employee_id for t in tasks)
        users = self._accounts.by_ids([t.decided_by_user_id for t in tasks if t.decided_by_user_id])
        teams = self._teams()
        my_task = next(
            (
                t.id
                for t, r in zip(tasks, refs, strict=True)
                if t.status == "pending"
                and policy.can_act(p, r, inst.requester_user_id, my_team)[0]
            ),
            None,
        )
        open_state = inst.state in (State.SUBMITTED.value, State.PENDING_APPROVAL.value)
        return InstanceDetail(
            instance=self._instance_view(inst),
            payload=dict(inst.payload),
            fields=list(d.fields),
            tasks=[
                TaskView(
                    t.id,
                    t.kind,
                    t.position,
                    t.name,
                    _assignee_label(t, names, teams),
                    t.status,
                    users[t.decided_by_user_id].display_name
                    if t.decided_by_user_id in users
                    else None,
                    t.decided_at,
                    t.comment,
                )
                for t in tasks
            ],
            history=[
                HistoryView(h.from_state, h.to_state, h.action, h.actor_label, h.comment, h.at)
                for h in self._repo.history(inst.id)
            ],
            my_task_id=my_task,
            can_cancel=open_state and policy.can_cancel(p, inst.requester_user_id),
            can_view_documents=policy.can_view_documents(
                p, requester_user_id=inst.requester_user_id, tasks=refs, team=my_team
            ),
            can_add_documents=policy.can_add_document(
                p, requester_user_id=inst.requester_user_id, state=inst.state
            )[0],
            can_review_documents=policy.can_review_documents(
                p, requester_user_id=inst.requester_user_id, tasks=refs, team=my_team
            ),
        )

    def actionable_task(self, p: Principal, inst: XpWorkflowInstance) -> int | None:
        """The open step of ``inst`` that ``p`` may decide now, if any. Read-only: the same
        ``policy.can_act`` check as ``decide``, used by the Module 1 leave adapter."""
        team = self._team_of(p)
        for t in self._repo.tasks(inst.id):
            ref = policy.TaskRef(t.status, t.assignee_employee_id, t.assignee_group)
            if t.status == "pending" and policy.can_act(p, ref, inst.requester_user_id, team)[0]:
                return t.id
        return None

    # --- Deciding -----------------------------------------------------------------------

    def decide(
        self, p: Principal, task_id: int, action: Action, comment: str | None
    ) -> InstanceView:
        if action not in (Action.APPROVE, Action.REJECT, Action.COMPLETE):
            raise InvalidRequest("Unsupported decision.")
        comment = (comment or "").strip() or None
        if action is Action.REJECT and not comment:
            raise InvalidRequest("Give a reason when you reject a request.", field="comment")
        probe = self._repo.task(task_id)
        if probe is None:
            raise NotFound("Task not found.")
        inst = self._repo.instance(probe.instance_id, for_update=True)
        assert inst is not None
        task = self._repo.task(task_id)
        assert task is not None
        self._repo.db.refresh(task)

        ref = policy.TaskRef(task.status, task.assignee_employee_id, task.assignee_group)
        allowed, reason = policy.can_act(p, ref, inst.requester_user_id, self._team_of(p))
        if not allowed:
            raise deny(self._audit, self._meta, p, f"workflow_task:{task.id}", reason)
        if task.status != "pending":
            raise Conflict("This step has already been decided.", code="already_decided")
        expected_kind = "fulfilment" if action is Action.COMPLETE else "approval"
        if task.kind != expected_kind:
            raise InvalidRequest("That decision does not apply to this step.")

        d = self._repo.definition(inst.definition_id)
        assert d is not None
        steps = self._repo.steps(d.id)
        more = action is Action.APPROVE and inst.current_step < len(steps)
        try:
            target = next_state(State(inst.state), action, more_steps=more)
        except InvalidTransition as exc:
            raise Conflict(str(exc), code="invalid_transition") from exc

        now = self._clock.now()
        task.status = {"approve": "approved", "reject": "rejected", "complete": "completed"}[
            action.value
        ]
        task.decided_by_user_id = p.user_id
        task.decided_at = now
        task.comment = comment

        if action is Action.APPROVE and target is State.APPROVED and d.category == "leave":
            self._book_leave(inst)

        self._move(inst, action, p, comment=comment, target=target)
        requester = [inst.requester_user_id]

        if target is State.PENDING_APPROVAL:  # next approval step
            nxt = self._open_step(inst, steps[inst.current_step])
            self._notify_assignees(
                inst,
                nxt,
                "workflow.task_assigned",
                f"New request to review: {inst.title}",
                f"Approved by {p.display_name}; it now needs your decision.",
            )
        elif target is State.APPROVED:
            if d.fulfilment_group:
                self._move(inst, Action.START, None)
                ft = self._open_fulfilment(inst, d)
                self._notify_assignees(
                    inst,
                    ft,
                    "workflow.task_assigned",
                    f"Follow-up needed: {inst.title}",
                    f"The request was approved; {d.fulfilment_name} is now with your team.",
                )
                self._pub.publish(
                    "workflow.approved",
                    recipients=requester,
                    title=f"Approved: {inst.title}",
                    body=f"{p.display_name} approved your request. The next step is "
                    f"{d.fulfilment_name}.",
                    link=f"/requests/{inst.id}",
                )
            else:
                self._pub.publish(
                    "workflow.approved",
                    recipients=requester,
                    title=f"Approved: {inst.title}",
                    body=f"{p.display_name} approved your request.",
                    link=f"/requests/{inst.id}",
                )
        elif target is State.REJECTED:
            self._pub.publish(
                "workflow.rejected",
                recipients=requester,
                title=f"Not approved: {inst.title}",
                body=f"{p.display_name} rejected your request: {comment}",
                link=f"/requests/{inst.id}",
            )
        elif target is State.COMPLETED:
            self._pub.publish(
                "workflow.completed",
                recipients=requester,
                title=f"Completed: {inst.title}",
                body=f"{p.display_name} marked your request as complete.",
                link=f"/requests/{inst.id}",
            )
        record(
            self._audit,
            self._meta,
            p,
            f"workflow.{action.value}",
            f"workflow:{inst.id}",
            {"task": task.id, "state": inst.state},
        )
        return self._instance_view(inst)

    def _book_leave(self, inst: XpWorkflowInstance) -> None:
        pl = inst.payload
        if inst.requester_employee_id is None:  # pragma: no cover - checked at submit
            raise Conflict("The requester has no employee record.")
        try:
            self._ledger.book(
                inst.requester_employee_id,
                pl["leave_type"],
                date.fromisoformat(pl["start_date"]).year,
                Decimal(pl["days"]),
                start_date=date.fromisoformat(pl["start_date"]),
                end_date=date.fromisoformat(pl["end_date"]),
            )
        except InsufficientLeave as exc:
            raise Conflict(
                "The employee no longer has enough leave balance for this request.",
                code="insufficient_balance",
            ) from exc

    def cancel(self, p: Principal, instance_id: int, reason: str | None) -> InstanceView:
        inst = self._repo.instance(instance_id, for_update=True)
        if inst is None:
            raise NotFound("Request not found.")
        if not policy.can_cancel(p, inst.requester_user_id):
            raise deny(self._audit, self._meta, p, f"workflow:{inst.id}", "not_requester_or_hr")
        try:
            target = next_state(State(inst.state), Action.CANCEL)
        except InvalidTransition as exc:
            raise Conflict(str(exc), code="invalid_transition") from exc
        pending = [t for t in self._repo.tasks(inst.id) if t.status == "pending"]
        for t in pending:
            t.status = "cancelled"
        self._move(inst, Action.CANCEL, p, comment=(reason or "").strip() or None, target=target)
        for t in pending:
            self._notify_assignees(
                inst,
                t,
                "workflow.cancelled",
                f"Withdrawn: {inst.title}",
                f"{p.display_name} cancelled this request; no decision is needed.",
            )
        if p.user_id != inst.requester_user_id:
            self._pub.publish(
                "workflow.cancelled",
                recipients=[inst.requester_user_id],
                title=f"Cancelled: {inst.title}",
                body=f"{p.display_name} cancelled your request.",
                link=f"/requests/{inst.id}",
            )
        record(self._audit, self._meta, p, "workflow.cancel", f"workflow:{inst.id}")
        return self._instance_view(inst)

    # --- Documents (FR-WORKFLOW-012) ------------------------------------------------------
    # Audit details carry the kind, size and result only: never the content, the file name
    # or the extracted values (T51).

    def _refs(self, inst: XpWorkflowInstance) -> list[policy.TaskRef]:
        return [
            policy.TaskRef(t.status, t.assignee_employee_id, t.assignee_group)
            for t in self._repo.tasks(inst.id)
        ]

    def _document_views(self, rows: list[XpWorkflowDocument]) -> list[DocumentView]:
        users = self._accounts.by_ids(
            {r.uploaded_by_user_id for r in rows}
            | {r.reviewed_by_user_id for r in rows if r.reviewed_by_user_id}
        )

        def name(uid: int | None) -> str | None:
            return users[uid].display_name if uid in users else None

        out = []
        for r in rows:
            kind = r.confirmed_kind or r.suggested_kind
            out.append(
                DocumentView(
                    id=r.id,
                    filename=r.filename,
                    content_type=r.content_type,
                    size_bytes=r.size_bytes,
                    uploaded_at=r.uploaded_at,
                    uploaded_by=name(r.uploaded_by_user_id) or "Former user",
                    kind=kind,
                    kind_label=docs.KINDS.get(kind, kind),
                    suggested_kind=r.suggested_kind,
                    matched_keywords=list(r.matched_keywords),
                    fields=_doc_fields(
                        r.confirmed_fields if r.confirmed_fields is not None else r.suggested_fields
                    ),
                    suggested_fields=_doc_fields(r.suggested_fields),
                    review_status=r.review_status,
                    reviewed_by=name(r.reviewed_by_user_id),
                    reviewed_at=r.reviewed_at,
                )
            )
        return out

    def _reject_document(
        self, p: Principal, inst: XpWorkflowInstance, result: str, size: int
    ) -> None:
        record(
            self._audit,
            self._meta,
            p,
            "workflow.document_rejected",
            f"workflow:{inst.id}",
            {"result": result, "size_bytes": size},
        )

    def add_document(
        self, p: Principal, instance_id: int, filename: str | None, data: bytes
    ) -> DocumentView:
        inst = self._repo.instance(instance_id, for_update=True)
        if inst is None:
            raise NotFound("Request not found.")
        allowed, reason = policy.can_add_document(
            p, requester_user_id=inst.requester_user_id, state=inst.state
        )
        if reason == "not_requester":
            raise deny(self._audit, self._meta, p, f"workflow:{inst.id}:documents", reason)
        if not allowed:
            raise Conflict(
                "Documents can be added only while the request is open.", code="request_closed"
            )
        try:
            checked = docs.check_upload(filename, data)
        except (docs.DocumentRejected, docs.DocumentTooLarge) as exc:
            self._reject_document(p, inst, exc.code, len(data))
            raise
        files, used = self._repo.document_usage(p.user_id)
        if (
            len(self._repo.documents(inst.id)) >= docs.MAX_DOCUMENTS_PER_REQUEST
            or files >= docs.MAX_DOCUMENTS_PER_USER
            or used + len(data) > docs.MAX_DOCUMENT_BYTES_PER_USER
        ):
            self._reject_document(p, inst, "quota_exceeded", len(data))
            raise docs.DocumentRejected(
                f"You can attach up to {docs.MAX_DOCUMENTS_PER_REQUEST} files to a request and "
                f"{docs.MAX_DOCUMENTS_PER_USER} files (10 MB) in total.",
                code="quota_exceeded",
            )
        analysis = docs.analyse(checked.text)
        suggested = [f.__dict__.copy() for f in analysis.fields]
        doc = XpWorkflowDocument(
            instance_id=inst.id,
            uploaded_by_user_id=p.user_id,
            filename=checked.filename,
            content_type=checked.content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            content=data,
            suggested_kind=analysis.kind,
            matched_keywords=list(analysis.matched),
            suggested_fields=suggested,
            review_status="suggested",
            uploaded_at=self._clock.now(),
        )
        self._repo.add(doc)
        record(
            self._audit,
            self._meta,
            p,
            "workflow.document_added",
            f"workflow:{inst.id}:document:{doc.id}",
            {
                "kind": analysis.kind,
                "content_type": checked.content_type,
                "size_bytes": len(data),
                **({"pages": checked.pages} if checked.pages is not None else {}),
                "result": "accepted",
            },
        )
        return self._document_views([doc])[0]

    def documents(self, p: Principal, instance_id: int) -> list[DocumentView]:
        inst = self._repo.instance(instance_id)
        if inst is None:
            raise NotFound("Request not found.")
        if not policy.can_view_documents(
            p,
            requester_user_id=inst.requester_user_id,
            tasks=self._refs(inst),
            team=self._team_of(p),
        ):
            raise deny(
                self._audit, self._meta, p, f"workflow:{inst.id}:documents", "not_participant"
            )
        return self._document_views(self._repo.documents(inst.id))

    def document_content(self, p: Principal, document_id: int) -> DocumentContent:
        doc = self._repo.document(document_id)
        inst = self._repo.instance(doc.instance_id) if doc is not None else None
        if doc is None or inst is None:
            raise NotFound("Document not found.")
        if not policy.can_view_documents(
            p,
            requester_user_id=inst.requester_user_id,
            tasks=self._refs(inst),
            team=self._team_of(p),
        ):
            raise deny(self._audit, self._meta, p, f"workflow_document:{doc.id}", "not_participant")
        if p.user_id != inst.requester_user_id:
            record(
                self._audit,
                self._meta,
                p,
                "workflow.document_downloaded",
                f"workflow:{inst.id}:document:{doc.id}",
                {"size_bytes": doc.size_bytes},
            )
        return DocumentContent(doc.filename, doc.content_type, doc.content)

    def review_document(
        self, p: Principal, document_id: int, kind: str, fields: list[dict[str, str]]
    ) -> DocumentView:
        """An approver confirms or corrects the suggested reading (human in the loop)."""
        doc = self._repo.document(document_id)
        inst = self._repo.instance(doc.instance_id, for_update=True) if doc is not None else None
        if doc is None or inst is None:
            raise NotFound("Document not found.")
        if not policy.can_review_documents(
            p,
            requester_user_id=inst.requester_user_id,
            tasks=self._refs(inst),
            team=self._team_of(p),
        ):
            raise deny(self._audit, self._meta, p, f"workflow_document:{doc.id}", "not_approver")
        if kind not in docs.KINDS:
            raise InvalidRequest("Unknown document kind.", field="kind")
        labels = {f["name"]: f["label"] for f in doc.suggested_fields}
        cleaned: list[dict[str, str]] = []
        for f in fields:
            name, value = f["name"].strip(), f["value"].strip()
            if not name or len(value) > docs.MAX_FIELD_VALUE:
                raise InvalidRequest("Each field needs a name and a short value.", field="fields")
            if value:
                label = labels.get(name) or name.replace("_", " ").capitalize()
                cleaned.append({"name": name, "label": label, "value": value})
        same = kind == doc.suggested_kind and {f["name"]: f["value"] for f in cleaned} == {
            f["name"]: f["value"] for f in doc.suggested_fields
        }
        doc.confirmed_kind = kind
        doc.confirmed_fields = cleaned
        doc.review_status = "confirmed" if same else "corrected"
        doc.reviewed_by_user_id = p.user_id
        doc.reviewed_at = self._clock.now()
        record(
            self._audit,
            self._meta,
            p,
            "workflow.document_reviewed",
            f"workflow:{inst.id}:document:{doc.id}",
            {"kind": kind, "result": doc.review_status},
        )
        return self._document_views([doc])[0]

    # --- Internals ------------------------------------------------------------------------

    def _move(
        self,
        inst: XpWorkflowInstance,
        action: Action,
        actor: Principal | None,
        *,
        comment: str | None = None,
        target: State | None = None,
    ) -> None:
        source = State(inst.state)
        target = target or next_state(source, action)
        now = self._clock.now()
        self._repo.add(
            XpWorkflowHistory(
                instance_id=inst.id,
                from_state=source.value,
                to_state=target.value,
                action=action.value,
                actor_user_id=actor.user_id if actor else None,
                actor_label=actor.display_name if actor else "PeopleOS",
                comment=comment,
                at=now,
            )
        )
        inst.state = target.value
        inst.updated_at = now

    def _open_step(self, inst: XpWorkflowInstance, step: XpWorkflowStep) -> XpWorkflowTask:
        employee_id, group = self._assign(inst.requester_user_id, inst.requester_employee_id, step)
        task = XpWorkflowTask(
            instance_id=inst.id,
            kind="approval",
            position=step.position,
            name=step.name,
            assignee_employee_id=employee_id,
            assignee_group=group,
            status="pending",
            created_at=self._clock.now(),
        )
        self._repo.add(task)
        inst.current_step = step.position
        return task

    def _assign(
        self, requester_user_id: int, requester_employee_id: int | None, step: XpWorkflowStep
    ) -> tuple[int | None, str | None]:
        """Resolve a step to (employee, group); raise if nobody but the requester could act."""
        employee_id: int | None = None
        group: str | None = None
        if step.assignee == "manager":
            emp = (
                self._dir.get(requester_employee_id) if requester_employee_id is not None else None
            )
            manager_id = emp.manager_id if emp else None
            if manager_id is not None and self._can_approve(manager_id, requester_user_id):
                employee_id = manager_id
            else:
                # No line manager who can act in PeopleOS (none on record, no active
                # account, or no approval permission): route to the People team.
                group = "hr"
        else:
            group = step.assignee
        if not self._recipient_ids(requester_user_id, employee_id, group):
            # Never leave a request waiting on nobody (e.g. the requester is the only
            # member of the step's group and may not approve their own request).
            raise Conflict(
                "Nobody else is able to approve this request. Contact the People team.",
                code="no_approver",
            )
        return employee_id, group

    def _can_approve(self, employee_id: int, requester_user_id: int) -> bool:
        acc = self._accounts.for_employees([employee_id]).get(employee_id)
        return (
            acc is not None
            and acc.user_id != requester_user_id
            and Permission.WORKFLOW_APPROVE in permissions_for(acc.role)
        )

    def _open_fulfilment(self, inst: XpWorkflowInstance, d: XpWorkflowDefinition) -> XpWorkflowTask:
        task = XpWorkflowTask(
            instance_id=inst.id,
            kind="fulfilment",
            position=inst.current_step + 1,
            name=d.fulfilment_name or "Follow-up",
            assignee_employee_id=None,
            assignee_group=d.fulfilment_group,
            status="pending",
            created_at=self._clock.now(),
        )
        self._repo.add(task)
        return task

    def _recipients(self, inst: XpWorkflowInstance, task: XpWorkflowTask) -> list[int]:
        return self._recipient_ids(
            inst.requester_user_id, task.assignee_employee_id, task.assignee_group
        )

    def _recipient_ids(
        self, requester_user_id: int, employee_id: int | None, group: str | None
    ) -> list[int]:
        if employee_id is not None:
            acc = self._accounts.for_employees([employee_id])
            ids = [a.user_id for a in acc.values()]
        elif (code := policy.team_code(group)) is not None:
            ids = self._team_approvers(code)
        else:
            roles = policy.ASSIGNEE_GROUPS.get(group or "", frozenset())
            ids = [a.user_id for a in self._accounts.with_roles(roles)]
        return [i for i in ids if i != requester_user_id]

    def _notify_assignees(
        self,
        inst: XpWorkflowInstance,
        task: XpWorkflowTask,
        event: str,
        title: str,
        body: str,
    ) -> None:
        recipients = self._recipients(inst, task)
        if recipients:
            self._pub.publish(
                event, recipients=recipients, title=title, body=body, link=f"/requests/{inst.id}"
            )

    def _employee_names(self, ids: Any) -> dict[int, str]:
        out: dict[int, str] = {}
        for i in {x for x in ids if x is not None}:
            e = self._dir.get(i)
            if e is not None:
                out[i] = f"{e.first_name} {e.last_name}"
        return out

    def _instance_view(self, inst: XpWorkflowInstance) -> InstanceView:
        return self._views([inst])[0]

    def _views(self, rows: list[XpWorkflowInstance]) -> list[InstanceView]:
        if not rows:
            return []
        defs = {i.definition_id: self._repo.definition(i.definition_id) for i in rows}
        names = {
            a.user_id: a.display_name
            for a in self._accounts.by_ids(i.requester_user_id for i in rows).values()
        }
        out = []
        for i in rows:
            d = defs[i.definition_id]
            assert d is not None
            current = None
            if i.state in (State.PENDING_APPROVAL.value, State.IN_PROGRESS.value):
                pending = [t for t in self._repo.tasks(i.id) if t.status == "pending"]
                current = pending[0].name if pending else None
            out.append(
                InstanceView(
                    id=i.id,
                    definition_key=d.key,
                    definition_name=d.name,
                    category=d.category,
                    title=i.title,
                    state=i.state,
                    requester_name=names.get(i.requester_user_id, "Former user"),
                    created_at=i.created_at,
                    updated_at=i.updated_at,
                    current_task=current,
                )
            )
        return out


def _request_hash(key: str, payload: dict[str, Any]) -> str:
    body = json.dumps(
        {"definition_key": key, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(body.encode()).hexdigest()


def _bad_leave_schema(specs: list[FieldSpec]) -> bool:
    """True unless every leave field exists, is required and has the expected type."""
    by_name = {s.name: s for s in specs}
    return any(
        (s := by_name.get(name)) is None or s.type != kind or not s.required
        for name, kind in LEAVE_FIELDS.items()
    )


def _slug(name: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "_" for c in name.strip())
    while "__" in out:
        out = out.replace("__", "_")
    return out.strip("_")[:40]


def _title(d: XpWorkflowDefinition, payload: dict[str, Any]) -> str:
    if d.category == "leave":
        days = payload.get("days", 0)
        start = date.fromisoformat(payload["start_date"])
        return (
            f"{str(payload['leave_type']).capitalize()} leave, {days} working "
            f"day{'s' if days != 1 else ''} from {start.day} {start:%b}"
        )[:160]
    for f in d.fields:
        if f["type"] == "text" and payload.get(f["name"]):
            return f"{d.name}: {payload[f['name']]}"[:160]
    return d.name[:160]
