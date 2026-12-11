"""Module 2 onboarding and offboarding: application service (no FastAPI imports).

Rules live in ``checklist.py`` (templates, tasks, status moves, closing) and ``policy.py``
(who may act). SQL lives in ``repository.py``. This layer joins them, runs each action in one
transaction and writes the audit events. A denial writes ``access.denied`` first and raises
``AuditedDenial`` (403) or ``AuditedMiss`` (404); the API layer commits it before the error
goes out.

Approval is one step inside Module 2 (lead decision 28 Nov 2026): HR sends a case, a second HR
user approves or rejects it. Approval activates the case, creates the tasks, and for a leaver
calls ``EmployeeLifecycle.terminate`` in the same transaction. A joiner's employee record is
created through ``EmployeeLifecycle.hire`` at approval.

Ending the job closes the leaver's PeopleOS sign-in (Module 1 calls the identity
``AccountAdmin`` port) and revokes their sessions. The case then shows an access row
"PeopleOS sign-in" revoked automatically. Every other access row is a record only.

A joiner's sign-in: on an approved onboarding case HR creates it (``issue_sign_in``). The
account starts inactive with no password; HR gets a one-time activation link to hand over
(there is no e-mail delivery) and the person sets their own password with it.

Audit events carry ids and small codes only. A name, a note or a reason never goes into the log.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import (
    CoreHRDirectory,
    DepartmentDTO,
    EmployeeDTO,
    EmployeeLifecycle,
    HireCommand,
)
from app.modules.talent import support
from app.modules.talent.lifecycle import checklist as rules
from app.modules.talent.lifecycle import policy
from app.modules.talent.lifecycle.models import (
    TaAccessGrant,
    TaAccessSystem,
    TaChecklistTemplate,
    TaChecklistTemplateItem,
    TaLifecycleCase,
    TaLifecycleDocument,
    TaLifecycleTask,
)
from app.modules.talent.lifecycle.repository import CaseScope, LifecycleRepository
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import (
    AccountActor,
    AccountAdmin,
    AccountDirectory,
    SignInStatus,
    activation_path,
)
from app.platform.identity.permissions import Principal, Role
from app.platform.notifications.service import EventPublisher

EVENT_ASSIGNED = "lifecycle.tasks_assigned"
EVENT_SUBMITTED = "lifecycle.case_submitted"
EVENT_DECIDED = "lifecycle.case_decided"
EVENT_OVERDUE = "lifecycle.task_overdue"
EVENT_ONBOARDING_DONE = "onboarding.completed"
EVENT_OFFBOARDING_DONE = "offboarding.completed"
HR_ROLES = (Role.HR_SPECIALIST, Role.HR_ADMIN)
CONFLICT_RULE_CODES = frozenset({"task_closed", "no_change"})
HR_LABEL = "HR team"


class InvalidLifecycle(AppError):
    status_code = 422
    code = "invalid_lifecycle"

    def __init__(self, message: str, *, code: str | None = None, field: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


class AuditedMiss(NotFound):
    """404 raised after an ``access.denied`` row was written. The API commits it first."""


def rule_error(exc: rules.ChecklistRuleError) -> AppError:
    if exc.code in CONFLICT_RULE_CODES:
        return Conflict(exc.message, code=exc.code)
    return InvalidLifecycle(exc.message, code=exc.code, field=exc.field)


# --- Inputs and views -----------------------------------------------------------------


@dataclass(frozen=True)
class LifecycleItemInput:
    title: str
    category: str
    owner_kind: str
    owner_department_id: int | None
    offset_days: int
    system_key: str | None
    document_type: str | None

    def spec(self) -> rules.ItemSpec:
        return rules.ItemSpec(
            self.title.strip(),
            self.category,
            self.owner_kind,
            self.owner_department_id if self.owner_kind == "department" else None,
            self.offset_days,
            self.system_key if self.category in ("access_grant", "access_revoke") else None,
            self.document_type if self.category == "document" else None,
        )


@dataclass(frozen=True)
class LifecycleTemplateItemView:
    title: str
    category: str
    owner_kind: str
    owner_department_id: int | None
    owner_label: str
    offset_days: int
    system_key: str | None
    system_name: str | None
    document_type: str | None


@dataclass(frozen=True)
class LifecycleTemplateView:
    id: int
    family_id: int
    kind: str
    name: str
    department_id: int | None
    department_name: str | None
    active: bool
    version: int
    created_at: datetime
    items: list[LifecycleTemplateItemView]


@dataclass(frozen=True)
class LifecycleTaskView:
    id: int
    title: str
    category: str
    assignee_employee_id: int | None
    assignee_name: str
    due_date: date
    status: str
    note: str | None
    system_key: str | None
    system_name: str | None
    overdue: bool
    done_at: datetime | None
    can_update: bool


@dataclass(frozen=True)
class LifecycleDocumentView:
    id: int
    document_type: str
    status: str
    due_date: date
    note: str | None
    checked_at: datetime | None
    can_update: bool


@dataclass(frozen=True)
class LifecycleAccessView:
    id: int
    employee_id: int
    system_key: str
    system_name: str
    status: str
    case_id: int | None
    granted_at: datetime | None
    revoked_at: datetime | None
    # True for the PeopleOS sign-in row: closed by the system, not by a task.
    automatic: bool = False


@dataclass(frozen=True)
class LifecyclePlannedItemView:
    title: str
    category: str
    owner_label: str
    due_date: date
    document_type: str | None


@dataclass(frozen=True)
class LifecycleCaseSummary:
    id: int
    kind: str
    status: str
    employee_id: int | None
    person_name: str
    job_title: str | None
    department_name: str
    effective_date: date
    progress_done: int
    progress_total: int
    progress_text: str
    template_name: str | None
    created_at: datetime


@dataclass(frozen=True)
class LifecycleCasePage:
    items: list[LifecycleCaseSummary]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class LifecycleCaseView:
    summary: LifecycleCaseSummary
    view_level: str
    manager_name: str | None
    exit_reason: str | None
    rejection_reason: str | None
    created_by_name: str | None
    submitted_by_name: str | None
    decided_by_name: str | None
    decided_at: datetime | None
    activated_at: datetime | None
    closed_at: datetime | None
    termination_applied: bool
    template_version: int | None
    tasks: list[LifecycleTaskView]
    documents: list[LifecycleDocumentView]
    access: list[LifecycleAccessView]
    planned: list[LifecyclePlannedItemView]
    blocker_code: str | None
    blocker_message: str | None
    can_submit: bool
    can_approve: bool
    can_cancel: bool
    can_complete: bool
    can_assign: bool
    # HR only (full view of a case with a person): the PeopleOS sign-in of that person.
    sign_in: LifecycleSignInView | None = None


@dataclass(frozen=True)
class LifecycleSignInView:
    """``status``: none | invited | active | revoked. ``can_issue`` is true on an onboarding
    case when HR may create the sign-in or replace its activation link."""

    status: str
    link_expires_at: datetime | None
    link_expired: bool
    can_issue: bool


@dataclass(frozen=True)
class LifecycleSignInLink:
    """The one-time activation link, returned once to HR and never stored in readable form."""

    status: str
    account_created: bool
    activation_token: str
    activation_path: str
    expires_at: datetime


@dataclass(frozen=True)
class LifecycleMyTaskView:
    task: LifecycleTaskView
    case_id: int
    case_kind: str
    person_name: str
    for_hr_group: bool


@dataclass(frozen=True)
class LifecycleNamed:
    id: int
    name: str


@dataclass(frozen=True)
class LifecycleSystemOption:
    key: str
    name: str
    owner_department_id: int | None


@dataclass(frozen=True)
class LifecycleOptionsView:
    departments: list[LifecycleNamed]
    systems: list[LifecycleSystemOption]
    document_types: list[str]
    exit_reasons: list[str]


@dataclass(frozen=True)
class LifecycleOverdueResult:
    tasks: int
    notified_people: int


@dataclass
class _Context:
    people: dict[int, EmployeeDTO | None] = field(default_factory=dict)
    departments: list[DepartmentDTO] | None = None
    systems: dict[str, TaAccessSystem] | None = None
    accounts: dict[int, str] = field(default_factory=dict)


def person_name(e: EmployeeDTO | None) -> str:
    return f"{e.first_name} {e.last_name}" if e else "Unknown person"


class LifecycleService:
    def __init__(
        self,
        repo: LifecycleRepository,
        people: CoreHRDirectory,
        employment: EmployeeLifecycle,
        accounts: AccountDirectory,
        publisher: EventPublisher,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        *,
        sign_in: AccountAdmin | None = None,
    ) -> None:
        self._repo = repo
        self._sign_in = sign_in
        self._people = people
        self._employment = employment
        self._accounts = accounts
        self._pub = publisher
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._ctx = _Context()

    # --- lookups --------------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _employee(self, employee_id: int | None) -> EmployeeDTO | None:
        if employee_id is None:
            return None
        if employee_id not in self._ctx.people:
            self._ctx.people[employee_id] = self._people.get(employee_id)
        return self._ctx.people[employee_id]

    def _name(self, employee_id: int | None) -> str | None:
        return person_name(self._employee(employee_id)) if employee_id is not None else None

    def _departments(self) -> list[DepartmentDTO]:
        if self._ctx.departments is None:
            self._ctx.departments = self._people.departments()
        return self._ctx.departments

    def _dept_name(self, department_id: int | None) -> str | None:
        return next((d.name for d in self._departments() if d.id == department_id), None)

    def _head_of(self, department_id: int | None) -> int | None:
        if department_id is None:
            return None
        return next(
            (d.head_employee_id for d in self._departments() if d.id == department_id), None
        )

    def _systems(self) -> dict[str, TaAccessSystem]:
        if self._ctx.systems is None:
            self._ctx.systems = {s.key: s for s in self._repo.systems()}
        return self._ctx.systems

    def _system_name(self, key: str | None) -> str | None:
        if key is None:
            return None
        s = self._systems().get(key)
        return s.name if s else key

    def _user_name(self, user_id: int | None) -> str | None:
        if user_id is None:
            return None
        if user_id not in self._ctx.accounts:
            found = self._accounts.by_ids([user_id]).get(user_id)
            self._ctx.accounts[user_id] = found.display_name if found else "System"
        return self._ctx.accounts[user_id]

    def _is_active(self, e: EmployeeDTO) -> bool:
        """The directory still returns leavers by id, but search skips them."""
        rows, _ = self._people.search(
            query=f"{e.first_name} {e.last_name}",
            department_id=e.department_id,
            limit=200,
            offset=0,
        )
        return any(r.id == e.id for r in rows)

    def _team(self, p: Principal) -> frozenset[int]:
        if policy.is_hr(p) or p.employee_id is None:
            return frozenset()
        return self._people.reports_of(p.employee_id)

    def _deny(self, p: Principal, target: str, reason: str) -> support.AuditedDenial:
        return support.deny(self._audit, self._meta, p, target, reason)

    def _miss(self, p: Principal, target: str, reason: str) -> AuditedMiss:
        support.deny(self._audit, self._meta, p, target, reason)
        return AuditedMiss("Not found.")

    def _record(
        self, p: Principal | None, event: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        support.record(self._audit, self._meta, p, event, target, details)

    def _hr_user_ids(self, *, exclude: int | None = None) -> list[int]:
        return [a.user_id for a in self._accounts.with_roles(HR_ROLES) if a.user_id != exclude]

    def _notify(
        self, user_ids: Sequence[int], event: str, title: str, body: str, link: str
    ) -> None:
        if user_ids:
            self._pub.publish(event, recipients=list(user_ids), title=title, body=body, link=link)

    def _case_person(self, case: TaLifecycleCase) -> str:
        if case.employee_id is not None:
            e = self._employee(case.employee_id)
            if e is not None:
                return person_name(e)
        return case.person_name or "New starter"

    # --- templates ------------------------------------------------------------------

    def _owner_label(self, owner_kind: str, department_id: int | None) -> str:
        if owner_kind == "manager":
            return "Line manager"
        if owner_kind == "self":
            return "The person"
        if owner_kind == "department":
            return self._dept_name(department_id) or "Department"
        return HR_LABEL

    def _template_view(
        self, t: TaChecklistTemplate, items: Sequence[TaChecklistTemplateItem]
    ) -> LifecycleTemplateView:
        return LifecycleTemplateView(
            id=t.id,
            family_id=t.family_id,
            kind=t.kind,
            name=t.name,
            department_id=t.department_id,
            department_name=self._dept_name(t.department_id),
            active=t.active,
            version=t.version,
            created_at=t.created_at,
            items=[
                LifecycleTemplateItemView(
                    title=i.title,
                    category=i.category,
                    owner_kind=i.owner_kind,
                    owner_department_id=i.owner_department_id,
                    owner_label=self._owner_label(i.owner_kind, i.owner_department_id),
                    offset_days=i.offset_days,
                    system_key=i.system_key,
                    system_name=self._system_name(i.system_key),
                    document_type=i.document_type,
                )
                for i in items
            ],
        )

    def options(self) -> LifecycleOptionsView:
        return LifecycleOptionsView(
            departments=[LifecycleNamed(d.id, d.name) for d in self._departments()],
            systems=[
                LifecycleSystemOption(s.key, s.name, s.owner_department_id)
                for s in self._systems().values()
                if s.key != rules.SIGN_IN_SYSTEM
            ],
            document_types=list(rules.DOCUMENT_TYPES),
            exit_reasons=list(rules.EXIT_REASONS),
        )

    def list_templates(self, include_inactive: bool) -> list[LifecycleTemplateView]:
        rows = self._repo.templates(include_inactive=include_inactive)
        items = self._repo.items_of(r.id for r in rows)
        return [self._template_view(t, items.get(t.id, [])) for t in rows]

    def _check_template_input(
        self, kind: str, name: str, department_id: int | None, items: Sequence[LifecycleItemInput]
    ) -> list[rules.ItemSpec]:
        text = name.strip()
        if not 2 <= len(text) <= 80:
            raise InvalidLifecycle("A name has 2 to 80 characters.", field="name")
        if department_id is not None and self._dept_name(department_id) is None:
            raise InvalidLifecycle("Unknown department.", field="department_id")
        specs = [i.spec() for i in items]
        try:
            rules.validate_items(kind, specs)
        except rules.ChecklistRuleError as exc:
            raise rule_error(exc) from exc
        for n, s in enumerate(specs):
            if s.system_key is not None and (
                s.system_key not in self._systems() or s.system_key == rules.SIGN_IN_SYSTEM
            ):
                raise InvalidLifecycle(
                    "Unknown access system.", code="unknown_system", field=f"items[{n}]"
                )
            if s.owner_department_id is not None and self._dept_name(s.owner_department_id) is None:
                raise InvalidLifecycle(
                    "Unknown department.", code="owner_department", field=f"items[{n}]"
                )
        return specs

    def _insert_items(
        self, template_id: int, specs: Sequence[rules.ItemSpec]
    ) -> list[TaChecklistTemplateItem]:
        rows = [
            TaChecklistTemplateItem(
                template_id=template_id,
                position=n,
                title=s.title,
                category=s.category,
                owner_kind=s.owner_kind,
                owner_department_id=s.owner_department_id,
                offset_days=s.offset_days,
                system_key=s.system_key,
                document_type=s.document_type,
            )
            for n, s in enumerate(specs)
        ]
        self._repo.add_all(rows)
        return rows

    def create_template(
        self,
        p: Principal,
        kind: str,
        name: str,
        department_id: int | None,
        items: Sequence[LifecycleItemInput],
    ) -> LifecycleTemplateView:
        specs = self._check_template_input(kind, name, department_id, items)
        if self._repo.active_template_for(kind, department_id) is not None:
            raise Conflict(
                "An active template already exists for this kind and department. Edit it instead.",
                code="template_exists",
            )
        row = TaChecklistTemplate(
            family_id=0,
            kind=kind,
            name=name.strip(),
            department_id=department_id,
            active=True,
            version=1,
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
        )
        self._repo.add(row)
        row.family_id = row.id
        saved = self._insert_items(row.id, specs)
        self._record(
            p,
            "lifecycle.template_saved",
            f"lifecycle_template:{row.id}",
            {"kind": kind, "version": 1, "items": len(saved)},
        )
        return self._template_view(row, saved)

    def update_template(
        self, p: Principal, template_id: int, name: str, items: Sequence[LifecycleItemInput]
    ) -> LifecycleTemplateView:
        old = self._repo.template(template_id)
        if old is None:
            raise NotFound("Template not found.")
        if not old.active:
            raise Conflict(
                "This version was replaced. Open the current one.", code="template_superseded"
            )
        specs = self._check_template_input(old.kind, name, old.department_id, items)
        old.active = False
        self._repo.flush()
        row = TaChecklistTemplate(
            family_id=old.family_id,
            kind=old.kind,
            name=name.strip(),
            department_id=old.department_id,
            active=True,
            version=old.version + 1,
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
        )
        self._repo.add(row)
        saved = self._insert_items(row.id, specs)
        self._record(
            p,
            "lifecycle.template_saved",
            f"lifecycle_template:{row.id}",
            {"kind": row.kind, "version": row.version, "items": len(saved)},
        )
        return self._template_view(row, saved)

    # --- views ----------------------------------------------------------------------

    def _summary(
        self, c: TaLifecycleCase, counts: tuple[int, int], template_name: str | None
    ) -> LifecycleCaseSummary:
        done, total = counts
        emp = self._employee(c.employee_id)
        return LifecycleCaseSummary(
            id=c.id,
            kind=c.kind,
            status=c.status,
            employee_id=c.employee_id,
            person_name=self._case_person(c),
            job_title=emp.job_title if emp else c.job_title,
            department_name=self._dept_name(c.department_id) or "Unknown department",
            effective_date=c.effective_date,
            progress_done=done,
            progress_total=total,
            progress_text=rules.progress_text(done, total),
            template_name=template_name,
            created_at=c.created_at,
        )

    def _template_names(self, cases: Sequence[TaLifecycleCase]) -> dict[int, str]:
        out: dict[int, str] = {}
        for tid in {c.template_id for c in cases if c.template_id is not None}:
            t = self._repo.template(tid)
            if t is not None:
                out[tid] = t.name
        return out

    def _assignee_name(self, t: TaLifecycleTask) -> str:
        if t.assignee_role == "hr":
            return HR_LABEL
        return self._name(t.assignee_employee_id) or "Unknown person"

    def _task_view(
        self, p: Principal, t: TaLifecycleTask, today: date, case_status: str
    ) -> LifecycleTaskView:
        can = (
            case_status == "active"
            and policy.deny_task_update(p, t.assignee_employee_id, t.assignee_role) is None
        )
        return LifecycleTaskView(
            id=t.id,
            title=t.title,
            category=t.category,
            assignee_employee_id=t.assignee_employee_id,
            assignee_name=self._assignee_name(t),
            due_date=t.due_date,
            status=t.status,
            note=t.note,
            system_key=t.system_key,
            system_name=self._system_name(t.system_key),
            overdue=rules.is_overdue(t.status, t.due_date, today),
            done_at=t.done_at,
            can_update=can and t.status not in rules.CLOSED_TASK_STATUSES,
        )

    def _access_view(self, g: TaAccessGrant) -> LifecycleAccessView:
        return LifecycleAccessView(
            id=g.id,
            employee_id=g.employee_id,
            system_key=g.system_key,
            system_name=self._system_name(g.system_key) or g.system_key,
            status=g.status,
            case_id=g.case_id,
            granted_at=g.granted_at,
            revoked_at=g.revoked_at,
            automatic=g.system_key == rules.SIGN_IN_SYSTEM,
        )

    def _planned(self, c: TaLifecycleCase) -> list[LifecyclePlannedItemView]:
        if c.template_id is None or c.status not in ("draft", "pending_approval"):
            return []
        items = self._repo.items_of([c.template_id]).get(c.template_id, [])
        return [
            LifecyclePlannedItemView(
                title=i.title if i.category != "document" else f"Document: {i.document_type}",
                category=i.category,
                owner_label=self._owner_label(i.owner_kind, i.owner_department_id),
                due_date=rules.due_date(c.effective_date, i.offset_days),
                document_type=i.document_type,
            )
            for i in items
        ]

    def _case_view(self, p: Principal, c: TaLifecycleCase, level: str) -> LifecycleCaseView:
        today = self._today()
        tasks = self._repo.tasks_of(c.id)
        counts = self._repo.counts([c.id])[c.id]
        full = level == policy.FULL
        shown = (
            tasks
            if full
            else [t for t in tasks if policy.holds(p, t.assignee_employee_id, t.assignee_role)]
        )
        docs = self._repo.documents_of(c.id) if full else []
        grants = self._repo.grants_of_case(c.id) if full else []
        names = self._template_names([c])
        summary = self._summary(
            c,
            (counts.tasks_done + counts.docs_done, counts.tasks_total + counts.docs_total),
            names.get(c.template_id) if c.template_id else None,
        )
        hr = policy.is_hr(p)
        active_systems = (
            [g.system_key for g in self._repo.active_grants(c.employee_id)] if c.employee_id else []
        )
        blocker = None
        if c.status == "active":
            blocker = rules.close_blockers(
                c.kind,
                open_tasks=sum(1 for t in tasks if t.status not in rules.CLOSED_TASK_STATUSES),
                unresolved_documents=counts.docs_total - counts.docs_done,
                active_systems=active_systems,
                effective=c.effective_date,
                today=today,
            )
        can_decide = (
            hr
            and c.status == "pending_approval"
            and policy.deny_approval(p, c.created_by_user_id) is None
        )
        return LifecycleCaseView(
            summary=summary,
            view_level=level,
            manager_name=self._name(c.manager_employee_id) if full else None,
            exit_reason=c.exit_reason,
            rejection_reason=c.rejection_reason if full else None,
            created_by_name=self._user_name(c.created_by_user_id) if hr else None,
            submitted_by_name=self._user_name(c.submitted_by_user_id) if hr else None,
            decided_by_name=self._user_name(c.decided_by_user_id) if hr else None,
            decided_at=c.decided_at,
            activated_at=c.activated_at,
            closed_at=c.closed_at,
            termination_applied=c.termination_applied,
            template_version=c.template_version,
            tasks=[self._task_view(p, t, today, c.status) for t in shown],
            documents=[
                LifecycleDocumentView(
                    d.id,
                    d.document_type,
                    d.status,
                    d.due_date,
                    d.note,
                    d.checked_at,
                    hr and c.status == "active",
                )
                for d in docs
            ],
            access=[self._access_view(g) for g in grants],
            planned=self._planned(c) if full else [],
            blocker_code=blocker[0] if blocker else None,
            blocker_message=blocker[1] if blocker else None,
            can_submit=hr and c.status == "draft",
            can_approve=bool(can_decide),
            can_cancel=hr and c.status in rules.OPEN_CASE_STATUSES and not c.termination_applied,
            can_complete=hr and c.status == "active" and blocker is None,
            can_assign=hr and c.status == "active",
            sign_in=self._sign_in_view(p, c) if hr and full else None,
        )

    # --- PeopleOS sign-in of a joiner (PDF §2.2.2 access management) --------------------

    def _sign_in_view(self, p: Principal, c: TaLifecycleCase) -> LifecycleSignInView | None:
        if self._sign_in is None or c.employee_id is None:
            return None
        state = self._sign_in.sign_in_state(c.employee_id)
        return LifecycleSignInView(
            status=state.status.value,
            link_expires_at=state.link_expires_at,
            link_expired=state.link_expired,
            can_issue=self._sign_in_blocker(p, c, state.status) is None,
        )

    @staticmethod
    def _sign_in_blocker(p: Principal, c: TaLifecycleCase, status: SignInStatus) -> str | None:
        if c.kind != "onboarding" or c.status not in ("active", "completed"):
            return "invalid_state"
        if status is SignInStatus.ACTIVE:
            return "already_active"
        if status is SignInStatus.REVOKED:
            return "sign_in_closed"
        if policy.is_self(p, c.employee_id):
            return "self"
        return None

    def issue_sign_in(self, p: Principal, case_id: int) -> LifecycleSignInLink:
        """Create the joiner's PeopleOS sign-in (inactive, no password) or replace its link.

        HR gets a one-time activation link (72 hours) to hand to the person, who sets their own
        password with it. The sign-in e-mail is the work e-mail; the role is ``employee``.
        A closed sign-in is reopened by an HR admin from the employee file instead.
        """
        c = self._case_or_404(case_id)
        if self._sign_in is None or c.employee_id is None:
            raise Conflict("This case has no person to sign in yet.", code="invalid_state")
        state = self._sign_in.sign_in_state(c.employee_id)
        blocker = self._sign_in_blocker(p, c, state.status)
        if blocker == "self":
            raise self._deny(p, f"lifecycle_case:{c.id}", "self_sign_in")
        if blocker == "invalid_state":
            raise Conflict(
                "A sign-in is made from an approved onboarding case.", code="invalid_state"
            )
        if blocker == "already_active":
            raise Conflict("This person can already sign in.", code="already_active")
        if blocker == "sign_in_closed":
            raise Conflict(
                "This sign-in was closed. An HR admin reopens it from the employee file.",
                code="sign_in_closed",
            )
        person = self._employee(c.employee_id)
        if person is None or not self._is_active(person):
            raise Conflict("This person is not employed.", code="employee_not_active")
        actor = AccountActor(p.user_id, p.email)
        if state.user_id is None:
            link = self._sign_in.invite(
                c.employee_id,
                email=person.work_email,
                display_name=f"{person.first_name} {person.last_name}",
                actor=actor,
                meta=self._meta,
            )
        else:
            link = self._sign_in.issue_activation(state.user_id, actor=actor, meta=self._meta)
        self._record(
            p,
            "lifecycle.sign_in_link_issued",
            f"lifecycle_case:{c.id}",
            {"account_created": link.account_created},
        )
        return LifecycleSignInLink(
            status=SignInStatus.INVITED.value,
            account_created=link.account_created,
            activation_token=link.token,
            activation_path=activation_path(link.token),
            expires_at=link.expires_at,
        )

    def _level(self, p: Principal, c: TaLifecycleCase, team: frozenset[int]) -> str | None:
        holds = (
            p.employee_id is not None
            and not policy.is_hr(p)
            and self._repo.holds_task(c.id, p.employee_id)
        )
        return policy.view_level(
            p,
            status=c.status,
            employee_id=c.employee_id,
            case_manager_id=c.manager_employee_id,
            team=team,
            holds_task=holds,
        )

    # --- reading cases --------------------------------------------------------------

    def list_cases(
        self, p: Principal, kind: str | None, status: str | None, limit: int, offset: int
    ) -> LifecycleCasePage:
        scope: CaseScope | None = None
        if not policy.is_hr(p):
            if p.employee_id is None:
                return LifecycleCasePage([], 0, limit, offset)
            scope = CaseScope(p.employee_id, self._team(p))
        rows, total = self._repo.cases(
            kind=kind, status=status, scope=scope, limit=limit, offset=offset
        )
        counts = self._repo.counts([c.id for c in rows])
        names = self._template_names(rows)
        items = []
        for c in rows:
            k = counts[c.id]
            items.append(
                self._summary(
                    c,
                    (k.tasks_done + k.docs_done, k.tasks_total + k.docs_total),
                    names.get(c.template_id) if c.template_id else None,
                )
            )
        return LifecycleCasePage(items, total, limit, offset)

    def get_case(self, p: Principal, case_id: int) -> LifecycleCaseView:
        c = self._repo.case(case_id)
        if c is None:
            raise NotFound("Case not found.")
        level = self._level(p, c, self._team(p))
        if level is None:
            raise self._miss(p, f"lifecycle_case:{case_id}", "out_of_scope")
        return self._case_view(p, c, level)

    def _case_or_404(self, case_id: int, *, for_update: bool = True) -> TaLifecycleCase:
        c = self._repo.case(case_id, for_update=for_update)
        if c is None:
            raise NotFound("Case not found.")
        return c

    def _view_for_hr(self, p: Principal, c: TaLifecycleCase) -> LifecycleCaseView:
        return self._case_view(p, c, policy.FULL)

    # --- opening a case by hand -----------------------------------------------------

    def create_case(
        self,
        p: Principal,
        kind: str,
        employee_id: int,
        effective_date: date,
        exit_reason: str | None,
        idempotency_key: str | None,
    ) -> tuple[LifecycleCaseView, bool]:
        """Returns the case and whether it was created now (False on an Idempotency-Key repeat)."""
        if idempotency_key:
            existing = self._repo.case_by_key(p.user_id, idempotency_key)
            if existing is not None:
                if existing.employee_id != employee_id or existing.kind != kind:
                    raise Conflict(
                        "This Idempotency-Key was already used for a different case.",
                        code="idempotency_key_reused",
                    )
                return self._view_for_hr(p, existing), False
        if kind not in rules.KINDS:
            raise InvalidLifecycle("Unknown case kind.", field="kind")
        emp = self._employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        if not self._is_active(emp):
            raise Conflict("This person has already left the company.", code="employee_left")
        if kind == "offboarding":
            if effective_date < self._today():
                raise InvalidLifecycle(
                    "The last working day cannot be in the past.", field="effective_date"
                )
            if exit_reason not in rules.EXIT_REASONS:
                raise InvalidLifecycle("Pick a leaving reason.", field="exit_reason")
        elif exit_reason is not None:
            raise InvalidLifecycle(
                "A leaving reason belongs to offboarding only.", field="exit_reason"
            )
        if self._repo.open_case(employee_id, kind) is not None:
            raise Conflict("This person already has an open case of this kind.", code="case_exists")
        template = self._pick_template(kind, emp.department_id)
        row = TaLifecycleCase(
            kind=kind,
            employee_id=employee_id,
            application_id=None,
            person_name=None,
            job_title=emp.job_title,
            department_id=emp.department_id,
            manager_employee_id=emp.manager_id,
            effective_date=effective_date,
            exit_reason=exit_reason,
            template_id=template.id if template else None,
            template_version=template.version if template else None,
            status="draft",
            created_by_user_id=p.user_id,
            idempotency_key=idempotency_key,
            created_at=self._clock.now(),
        )
        if not self._repo.add_case(row):
            raise Conflict("This person already has an open case of this kind.", code="case_exists")
        self._record(
            p,
            "lifecycle.case_created",
            f"lifecycle_case:{row.id}",
            {"kind": kind, "source": "manual"},
        )
        return self._view_for_hr(p, row), True

    def _pick_template(self, kind: str, department_id: int | None) -> TaChecklistTemplate | None:
        found = self._repo.active_templates(kind)
        chosen = rules.pick_template([(t.id, t.department_id) for t in found], department_id)
        return next((t for t in found if t.id == chosen), None)

    # --- approval -------------------------------------------------------------------

    def submit(self, p: Principal, case_id: int) -> LifecycleCaseView:
        c = self._case_or_404(case_id)
        if c.status != "draft":
            raise Conflict("Only a draft case can be sent for approval.", code="invalid_state")
        if c.template_id is None:
            template = self._pick_template(c.kind, c.department_id)
            if template is None:
                raise Conflict("No active checklist template fits this case.", code="no_template")
            c.template_id, c.template_version = template.id, template.version
        c.status = "pending_approval"
        c.submitted_by_user_id = p.user_id
        self._repo.flush()
        self._record(p, "lifecycle.case_submitted", f"lifecycle_case:{c.id}", {"kind": c.kind})
        self._notify(
            self._hr_user_ids(exclude=p.user_id),
            EVENT_SUBMITTED,
            "A case needs your approval",
            f"An {c.kind} case is waiting for a second HR approval.",
            f"/lifecycle/{c.id}",
        )
        return self._view_for_hr(p, c)

    def approve(self, p: Principal, case_id: int) -> LifecycleCaseView:
        c = self._case_or_404(case_id)
        if c.status != "pending_approval":
            raise Conflict(
                "Only a case waiting for approval can be approved.", code="invalid_state"
            )
        reason = policy.deny_approval(p, c.created_by_user_id) or self._deny_own_exit(p, c)
        if reason is not None:
            raise self._deny(p, f"lifecycle_case:{c.id}", reason)
        self._activate(p, c)
        return self._view_for_hr(p, c)

    def reject(self, p: Principal, case_id: int, reason: str) -> LifecycleCaseView:
        c = self._case_or_404(case_id)
        if c.status != "pending_approval":
            raise Conflict(
                "Only a case waiting for approval can be rejected.", code="invalid_state"
            )
        denial = policy.deny_approval(p, c.created_by_user_id)
        if denial is not None:
            raise self._deny(p, f"lifecycle_case:{c.id}", denial)
        text = reason.strip()
        if not 3 <= len(text) <= rules.MAX_NOTE:
            raise InvalidLifecycle("Give a reason of 3 to 500 characters.", field="reason")
        c.status = "rejected"
        c.rejection_reason = text
        c.decided_by_user_id = p.user_id
        c.decided_at = self._clock.now()
        self._repo.flush()
        self._record(p, "lifecycle.case_rejected", f"lifecycle_case:{c.id}", {"kind": c.kind})
        self._notify_requesters(c, "Case rejected", f"An {c.kind} case was rejected.")
        return self._view_for_hr(p, c)

    def _notify_requesters(self, c: TaLifecycleCase, title: str, body: str) -> None:
        ids = {c.created_by_user_id, c.submitted_by_user_id} - {c.decided_by_user_id}
        self._notify(
            [i for i in ids if i is not None], EVENT_DECIDED, title, body, f"/lifecycle/{c.id}"
        )

    def _hire_employee(self, p: Principal, c: TaLifecycleCase) -> int:
        first, last = rules.split_name(c.person_name or "New starter")
        for attempt in range(5):
            cmd = HireCommand(
                first_name=first,
                last_name=last,
                work_email=rules.work_email(first, last, attempt),
                job_title=c.job_title or "New starter",
                department_id=c.department_id,
                manager_id=c.manager_employee_id,
                position_id=c.position_id,
                location=rules.DEFAULT_LOCATION,
                employment_type="full_time",
                contract_type="permanent",
                start_date=c.effective_date,
                end_date=None,
            )
            try:
                return self._employment.hire(cmd, actor_user_id=p.user_id).id
            except Conflict as exc:
                if exc.code != "email_taken":
                    raise
        raise Conflict("No free work e-mail address could be made.", code="email_taken")

    def _activate(self, p: Principal, c: TaLifecycleCase) -> None:
        assert c.template_id is not None
        if c.kind == "onboarding" and c.employee_id is None:
            c.employee_id = self._hire_employee(p, c)
            self._ctx.people.pop(c.employee_id, None)
        assert c.employee_id is not None
        items = self._repo.items_of([c.template_id]).get(c.template_id, [])
        specs = [
            rules.ItemSpec(
                i.title,
                i.category,
                i.owner_kind,
                i.owner_department_id,
                i.offset_days,
                i.system_key,
                i.document_type,
            )
            for i in items
        ]
        systems = self._systems()
        active = self._repo.active_grants(c.employee_id) if c.kind == "offboarding" else []
        plan = rules.plan_case(
            c.kind,
            specs,
            c.effective_date,
            person_id=c.employee_id,
            manager_id=c.manager_employee_id,
            head_of=self._head_of,
            active_systems=[g.system_key for g in active],
            system_names={k: s.name for k, s in systems.items()},
            system_owner=lambda key: systems[key].owner_department_id if key in systems else None,
        )
        now = self._clock.now()
        tasks = [
            TaLifecycleTask(
                case_id=c.id,
                title=t.title,
                category=t.category,
                assignee_employee_id=t.assignee.employee_id,
                assignee_role=t.assignee.role,
                due_date=t.due_date,
                status="open",
                system_key=t.system_key,
            )
            for t in plan.tasks
        ]
        self._repo.add_all(tasks)
        self._repo.add_all(
            [
                TaLifecycleDocument(
                    case_id=c.id,
                    document_type=d.document_type,
                    status="missing",
                    due_date=d.due_date,
                )
                for d in plan.documents
            ]
        )
        self._link_access(c, tasks, active)
        if c.kind == "offboarding" and c.effective_date <= self._today():
            self._terminate(p, c)
        c.status = "active"
        c.activated_at = now
        c.decided_by_user_id = p.user_id
        c.decided_at = now
        self._repo.flush()
        self._record(
            p,
            "lifecycle.case_activated",
            f"lifecycle_case:{c.id}",
            {"kind": c.kind, "tasks": len(tasks), "documents": len(plan.documents)},
        )
        self._notify_assignees(c, tasks)
        self._notify_requesters(c, "Case approved", f"An {c.kind} case was approved.")

    def _link_access(
        self, c: TaLifecycleCase, tasks: Sequence[TaLifecycleTask], active: Sequence[TaAccessGrant]
    ) -> None:
        assert c.employee_id is not None
        known = {g.system_key: g for g in active}
        new: list[TaAccessGrant] = []
        for t in tasks:
            if t.system_key is None:
                continue
            if t.category == "access_grant":
                new.append(
                    TaAccessGrant(
                        employee_id=c.employee_id,
                        system_key=t.system_key,
                        case_id=c.id,
                        status="requested",
                        granted_task_id=t.id,
                    )
                )
            elif t.category == "access_revoke":
                grant = known.get(t.system_key)
                if grant is None:
                    # The template lists a system no record shows.
                    # Track it, so closing waits for proof.
                    new.append(
                        TaAccessGrant(
                            employee_id=c.employee_id,
                            system_key=t.system_key,
                            case_id=c.id,
                            status="active",
                            revoked_task_id=t.id,
                        )
                    )
                else:
                    grant.revoked_task_id = t.id
        self._repo.add_all(new)

    @staticmethod
    def _deny_own_exit(p: Principal, c: TaLifecycleCase) -> str | None:
        """Nobody ends their own job or closes their own sign-in. Checked before any write, so
        the ``access.denied`` row can be committed with nothing else."""
        if c.kind == "offboarding" and policy.is_self(p, c.employee_id):
            return "self_offboarding"
        return None

    def _terminate(self, p: Principal, c: TaLifecycleCase) -> None:
        assert c.employee_id is not None and c.exit_reason is not None
        self._employment.terminate(
            c.employee_id, c.effective_date, c.exit_reason, actor_user_id=p.user_id
        )
        c.termination_applied = True
        self._record_sign_in_closed(c)

    def _record_sign_in_closed(self, c: TaLifecycleCase) -> None:
        """Module 1 closed the sign-in while ending the job; show it as an access row."""
        assert c.employee_id is not None
        if self._sign_in is None:
            return
        account = self._sign_in.account_of_employee(c.employee_id)
        if account is None or account.is_active:
            return  # no PeopleOS sign-in for this person
        self._repo.ensure_system(rules.SIGN_IN_SYSTEM, rules.SIGN_IN_SYSTEM_NAME)
        self._ctx.systems = None
        self._repo.add_all(
            [
                TaAccessGrant(
                    employee_id=c.employee_id,
                    system_key=rules.SIGN_IN_SYSTEM,
                    case_id=c.id,
                    status="revoked",
                    revoked_at=self._clock.now(),
                )
            ]
        )

    def _notify_assignees(self, c: TaLifecycleCase, tasks: Sequence[TaLifecycleTask]) -> None:
        employees = {t.assignee_employee_id for t in tasks if t.assignee_employee_id is not None}
        recipients = [a.user_id for a in self._accounts.for_employees(employees).values()]
        if any(t.assignee_role == "hr" for t in tasks):
            recipients += self._hr_user_ids()
        self._notify(
            sorted(set(recipients)),
            EVENT_ASSIGNED,
            "You have new tasks",
            f"Tasks were assigned to you in an {c.kind} case.",
            "/lifecycle/tasks",
        )

    def cancel(self, p: Principal, case_id: int) -> LifecycleCaseView:
        c = self._case_or_404(case_id)
        if c.status not in rules.OPEN_CASE_STATUSES:
            raise Conflict("This case is already closed.", code="invalid_state")
        if c.termination_applied:
            raise Conflict("The person has already been terminated.", code="already_terminated")
        c.status = "cancelled"
        c.closed_at = self._clock.now()
        self._repo.flush()
        self._record(p, "lifecycle.case_cancelled", f"lifecycle_case:{c.id}", {"kind": c.kind})
        return self._view_for_hr(p, c)

    def complete(self, p: Principal, case_id: int) -> LifecycleCaseView:
        c = self._case_or_404(case_id)
        if c.status != "active":
            raise Conflict("Only an active case can be closed.", code="invalid_state")
        assert c.employee_id is not None
        if not c.termination_applied and (reason := self._deny_own_exit(p, c)) is not None:
            raise self._deny(p, f"lifecycle_case:{c.id}", reason)
        counts = self._repo.counts([c.id])[c.id]
        active = self._repo.active_grants(c.employee_id)
        blocker = rules.close_blockers(
            c.kind,
            open_tasks=counts.tasks_total - counts.tasks_done,
            unresolved_documents=counts.docs_total - counts.docs_done,
            active_systems=[g.system_key for g in active],
            effective=c.effective_date,
            today=self._today(),
        )
        if blocker is not None:
            code, message = blocker
            if code == "access_still_active":
                names = ", ".join(
                    sorted(self._system_name(g.system_key) or g.system_key for g in active)
                )
                message = f"Access is still active for: {names}."
            raise Conflict(message, code=code)
        if c.kind == "offboarding" and not c.termination_applied:
            self._terminate(p, c)
        c.status = "completed"
        c.closed_at = self._clock.now()
        self._repo.flush()
        self._record(p, "lifecycle.case_completed", f"lifecycle_case:{c.id}", {"kind": c.kind})
        self._pub.publish(
            EVENT_ONBOARDING_DONE if c.kind == "onboarding" else EVENT_OFFBOARDING_DONE,
            recipients=[],
            title=f"{c.kind.capitalize()} completed",
            body="A joiner or leaver case was closed.",
            link=f"/lifecycle/{c.id}",
            data={
                "case_id": c.id,
                "employee_id": c.employee_id,
                "date": c.effective_date.isoformat(),
            },
        )
        return self._view_for_hr(p, c)

    # --- tasks ----------------------------------------------------------------------

    def _task_and_case(self, task_id: int) -> tuple[TaLifecycleTask, TaLifecycleCase]:
        t = self._repo.task(task_id, for_update=True)
        if t is None:
            raise NotFound("Task not found.")
        c = self._repo.case(t.case_id)
        assert c is not None
        return t, c

    def set_task_status(
        self, p: Principal, task_id: int, status: str, note: str
    ) -> LifecycleTaskView:
        t, c = self._task_and_case(task_id)
        reason = policy.deny_task_update(p, t.assignee_employee_id, t.assignee_role)
        if reason is not None:
            raise self._deny(p, f"lifecycle_task:{t.id}", reason)
        if c.status != "active":
            raise Conflict(
                "Tasks can change only while the case is active.", code="case_not_active"
            )
        try:
            rules.check_task_move(
                t.status, status, is_hr=policy.is_hr(p), category=t.category, note=note
            )
        except rules.ChecklistRuleError as exc:
            raise rule_error(exc) from exc
        before = t.status
        now = self._clock.now()
        t.status = status
        t.note = note.strip() or None
        t.done_by_user_id = p.user_id
        t.done_at = now if status == "done" else None
        self._repo.flush()
        if status == "done" and t.category in ("access_grant", "access_revoke"):
            self._settle_access(p, t, now)
        self._record(
            p,
            "lifecycle.task_updated",
            f"lifecycle_task:{t.id}",
            {"case_id": c.id, "from": before, "to": status},
        )
        return self._task_view(p, t, self._today(), c.status)

    def _settle_access(self, p: Principal, t: TaLifecycleTask, now: datetime) -> None:
        grant = self._repo.grant_for_task(t.id)
        if grant is None:
            return
        if t.category == "access_grant":
            grant.status, grant.granted_at = "active", now
            event = "access.granted"
        else:
            grant.status, grant.revoked_at = "revoked", now
            event = "access.revoked"
        self._repo.flush()
        self._record(p, event, f"access:{grant.id}", {"system": grant.system_key, "task_id": t.id})

    def assign_task(self, p: Principal, task_id: int, employee_id: int | None) -> LifecycleTaskView:
        t, c = self._task_and_case(task_id)
        if c.status != "active":
            raise Conflict(
                "Tasks can change only while the case is active.", code="case_not_active"
            )
        if t.status in rules.CLOSED_TASK_STATUSES:
            raise Conflict("This task is closed.", code="task_closed")
        if employee_id is None:
            t.assignee_employee_id, t.assignee_role = None, "hr"
        else:
            emp = self._employee(employee_id)
            if emp is None or not self._is_active(emp):
                raise InvalidLifecycle("Pick an active employee.", field="assignee_employee_id")
            t.assignee_employee_id, t.assignee_role = employee_id, None
        self._repo.flush()
        self._record(
            p,
            "lifecycle.task_assigned",
            f"lifecycle_task:{t.id}",
            {"case_id": c.id, "to_hr": employee_id is None},
        )
        if employee_id is not None:
            accounts = self._accounts.for_employees([employee_id])
            self._notify(
                [a.user_id for a in accounts.values()],
                EVENT_ASSIGNED,
                "You have a new task",
                f"A task was assigned to you in an {c.kind} case.",
                "/lifecycle/tasks",
            )
        return self._task_view(p, t, self._today(), c.status)

    def my_tasks(self, p: Principal, include_closed: bool) -> list[LifecycleMyTaskView]:
        hr = policy.is_hr(p)
        pairs = self._repo.my_tasks(
            employee_id=p.employee_id, hr_group=hr, include_closed=include_closed
        )
        today = self._today()
        return [
            LifecycleMyTaskView(
                task=self._task_view(p, t, today, c.status),
                case_id=c.id,
                case_kind=c.kind,
                person_name=self._case_person(c),
                for_hr_group=t.assignee_role == "hr",
            )
            for t, c in pairs
        ]

    # --- documents and access -------------------------------------------------------

    def set_document_status(
        self, p: Principal, document_id: int, status: str, note: str
    ) -> LifecycleDocumentView:
        d = self._repo.document(document_id, for_update=True)
        if d is None:
            raise NotFound("Document not found.")
        c = self._repo.case(d.case_id)
        assert c is not None
        if c.status != "active":
            raise Conflict(
                "Documents can change only while the case is active.", code="case_not_active"
            )
        if status not in rules.DOCUMENT_STATUSES:
            raise InvalidLifecycle("Unknown document status.", field="status")
        text = note.strip()
        if len(text) > 300:
            raise InvalidLifecycle("A note has at most 300 characters.", field="note")
        if status == "waived" and not text:
            raise InvalidLifecycle(
                "Say why the document is waived.", code="note_required", field="note"
            )
        if status == d.status:
            raise Conflict("The document already has this status.", code="no_change")
        before = d.status
        d.status = status
        d.note = text or None
        d.checked_by_user_id = p.user_id
        d.checked_at = self._clock.now() if status != "missing" else None
        self._repo.flush()
        self._record(
            p,
            "lifecycle.document_checked",
            f"lifecycle_document:{d.id}",
            {"case_id": c.id, "from": before, "to": status},
        )
        return LifecycleDocumentView(
            d.id, d.document_type, d.status, d.due_date, d.note, d.checked_at, True
        )

    def access_of(self, p: Principal, employee_id: int) -> list[LifecycleAccessView]:
        if self._employee(employee_id) is None:
            raise NotFound("Employee not found.")
        reason = policy.deny_access_list(p, employee_id, self._team(p))
        if reason is not None:
            raise self._deny(p, f"employee:{employee_id}:access", reason)
        return [self._access_view(g) for g in self._repo.grants_of_employee(employee_id)]

    # --- overdue --------------------------------------------------------------------

    def notify_overdue(self, p: Principal) -> LifecycleOverdueResult:
        """One reminder per late task, then the task is marked so it is not sent again."""
        today = self._today()
        pairs = self._repo.overdue_tasks(today)
        by_person: dict[int, int] = {}
        hr_count = 0
        for t, _c in pairs:
            if t.assignee_role == "hr":
                hr_count += 1
            elif t.assignee_employee_id is not None:
                by_person[t.assignee_employee_id] = by_person.get(t.assignee_employee_id, 0) + 1
        accounts = self._accounts.for_employees(by_person)
        notified = 0
        for emp_id, n in by_person.items():
            account = accounts.get(emp_id)
            if account is None:
                continue
            self._notify(
                [account.user_id],
                EVENT_OVERDUE,
                "Tasks are overdue",
                f"{n} joiner or leaver task(s) are past their due date.",
                "/lifecycle/tasks",
            )
            notified += 1
        if hr_count:
            hr_ids = self._hr_user_ids()
            self._notify(
                hr_ids,
                EVENT_OVERDUE,
                "HR tasks are overdue",
                f"{hr_count} HR task(s) are past their due date.",
                "/lifecycle/tasks",
            )
            notified += len(hr_ids)
        now = self._clock.now()
        for t, _c in pairs:
            t.overdue_notified_at = now
        self._repo.flush()
        if pairs:
            self._record(p, "lifecycle.overdue_notified", "lifecycle_task:*", {"tasks": len(pairs)})
        return LifecycleOverdueResult(len(pairs), notified)
