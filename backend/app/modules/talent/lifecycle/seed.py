"""Module 2 onboarding and offboarding: fictional demo data.

Called once by ``seed_talent`` with its own generator (``Random(4132)``), so the existing seed
values (``Random(411)``) never move. Other modules are read through ``ports`` only.

What it writes:
- Six demo access systems, owned by IT, People, Finance, Operations and Engineering.
- Three checklist templates: onboarding for everyone, onboarding for Engineering (extra access
  and equipment), and offboarding for everyone.
- Completed onboarding cases for the newest hires (the last twelve months when the organisation
  has hires that recent, otherwise the newest ones), with every task done and every document
  verified.
- Joiner cases that wait for review (two drafts and one pending approval, fictional names).
- Leaver cases: some active with partly finished tasks and live access, plus one pending
  approval, one draft, one cancelled and one rejected. Exit dates lie ahead, so nobody is
  terminated and the employee records stay as Module 1 seeded them.

Demo accounts are never the person in a case. Their roles stay free for the tests and demos.
Draw order is fixed: hires by recency, then joiners, then leavers by id order.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.core_hr.ports import CoreHRDirectory, DepartmentDTO, EmployeeDTO
from app.modules.talent.lifecycle import checklist as rules
from app.modules.talent.lifecycle.models import (
    TaAccessGrant,
    TaAccessSystem,
    TaChecklistTemplate,
    TaChecklistTemplateItem,
    TaLifecycleCase,
    TaLifecycleDocument,
    TaLifecycleTask,
)
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role

if TYPE_CHECKING:
    from app.container import Ports

PAGE = 500
MIN_PAST_ONBOARDINGS = 12
MAX_PAST_ONBOARDINGS = 250

# (key, name, owner department code)
SYSTEMS = (
    ("email", "Company e-mail", "ITS"),
    ("vpn", "VPN", "ITS"),
    ("hris", "HR system", "PPL"),
    ("code_repo", "Code repository", "ENG"),
    ("finance_tool", "Finance tool", "FIN"),
    ("building_badge", "Building badge", "OPS"),
)

# (title, category, owner kind, owner department code, offset days, system key, document type)
Line = tuple[str, str, str, str | None, int, str | None, str | None]

ONBOARDING: tuple[Line, ...] = (
    ("Signed employment contract", "document", "hr", None, -7, None, "signed_contract"),
    ("ID copy", "document", "hr", None, -7, None, "id_copy"),
    ("Bank details", "document", "hr", None, -3, None, "bank_details"),
    ("Tax form", "document", "hr", None, -3, None, "tax_form"),
    ("Confidentiality agreement", "document", "hr", None, 0, None, "confidentiality_agreement"),
    ("Prepare laptop and workstation", "task", "department", "ITS", -3, None, None),
    ("Create the company e-mail account", "access_grant", "department", "ITS", -2, "email", None),
    ("Give VPN access", "access_grant", "department", "ITS", -1, "vpn", None),
    ("Add the person to the HR system", "access_grant", "hr", None, 0, "hris", None),
    ("Issue the building badge", "access_grant", "department", "OPS", -1, "building_badge", None),
    ("Set up the payroll record", "task", "department", "FIN", -2, None, None),
    ("Welcome meeting and first-week plan", "task", "manager", None, 0, None, None),
    ("Introduce the team and a buddy", "task", "manager", None, 1, None, None),
    ("HR welcome session", "task", "hr", None, 1, None, None),
    ("Read the handbook and finish safety training", "task", "self", None, 5, None, None),
    ("30-day check-in", "task", "manager", None, 30, None, None),
)
ONBOARDING_ENG: tuple[Line, ...] = (
    *ONBOARDING,
    (
        "Give access to the code repository",
        "access_grant",
        "department",
        "ENG",
        -1,
        "code_repo",
        None,
    ),
    ("Pair on a first small change", "task", "manager", None, 3, None, None),
)
OFFBOARDING: tuple[Line, ...] = (
    ("Equipment return form", "document", "hr", None, 0, None, "equipment_return_form"),
    ("Exit interview form", "document", "hr", None, -2, None, "exit_interview_form"),
    ("Hold the exit interview", "task", "hr", None, -2, None, None),
    ("Agree the handover plan", "task", "manager", None, -5, None, None),
    ("Collect laptop and equipment", "task", "department", "ITS", 0, None, None),
    ("Calculate the final pay", "task", "department", "FIN", 0, None, None),
    ("Return the building badge", "access_revoke", "department", "OPS", 0, "building_badge", None),
    ("Close the company e-mail account", "access_revoke", "department", "ITS", 0, "email", None),
    ("Remove VPN access", "access_revoke", "department", "ITS", 0, "vpn", None),
    ("Remove access to the HR system", "access_revoke", "hr", None, 0, "hris", None),
    ("Update the team documentation", "task", "manager", None, 3, None, None),
)

JOINER_NAMES = (
    ("Elif Karaca", "Product designer"),
    ("Tomas Weber", "Backend engineer"),
    ("Nina Okafor", "Customer support specialist"),
    ("Marta Silva", "Financial analyst"),
    ("Jonas Lindqvist", "Operations coordinator"),
)
EXIT_REASON_WEIGHTS = {
    "resignation": 60,
    "end_of_contract": 15,
    "retirement": 10,
    "redundancy": 10,
    "dismissal": 5,
}
EVIDENCE = (
    "Done and checked in the admin console.",
    "Completed. Ticket closed with a screenshot.",
    "Done. Confirmed by the system owner.",
)


@dataclass
class _Staff:
    hr_users: list[int]
    approvers: list[int]


def _at(day: date, hour: int = 9) -> datetime:
    return datetime.combine(day, time(hour, 0), tzinfo=UTC)


def _all_employees(directory: CoreHRDirectory) -> list[EmployeeDTO]:
    out: list[EmployeeDTO] = []
    offset = 0
    while True:
        page, _ = directory.search(query=None, department_id=None, limit=PAGE, offset=offset)
        out.extend(page)
        if len(page) < PAGE:
            return out
        offset += PAGE


def _make_templates(
    db: Session, dept: dict[str, DepartmentDTO], now: datetime, creator: int
) -> dict[str, TaChecklistTemplate]:
    def spec(line: Line) -> rules.ItemSpec:
        title, category, owner, code, offset, system, doc = line
        d = dept.get(code) if code else None
        # A missing department falls back to the HR group, so the seed works on any small org.
        kind = (
            "department"
            if owner == "department" and d is not None
            else ("hr" if owner == "department" else owner)
        )
        return rules.ItemSpec(
            title, category, kind, d.id if d and kind == "department" else None, offset, system, doc
        )

    plans = (
        ("onboarding", "Onboarding: everyone", None, ONBOARDING),
        (
            "onboarding",
            "Onboarding: Engineering",
            dept["ENG"].id if "ENG" in dept else None,
            ONBOARDING_ENG,
        ),
        ("offboarding", "Offboarding: everyone", None, OFFBOARDING),
    )
    out: dict[str, TaChecklistTemplate] = {}
    for kind, name, dept_id, lines in plans:
        if dept_id is None and "Engineering" in name:
            continue
        row = TaChecklistTemplate(
            family_id=0,
            kind=kind,
            name=name,
            department_id=dept_id,
            active=True,
            version=1,
            created_by_user_id=creator or None,
            created_at=now - timedelta(days=400),
        )
        db.add(row)
        db.flush()
        row.family_id = row.id
        specs = [spec(line) for line in lines]
        db.add_all(
            [
                TaChecklistTemplateItem(
                    template_id=row.id,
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
        )
        out[name] = row
    db.flush()
    return out


class _Builder:
    """Writes one case with its tasks, documents and access rows."""

    def __init__(
        self,
        db: Session,
        dept_by_id: dict[int, DepartmentDTO],
        system_owner: dict[str, int | None],
        system_names: dict[str, str],
        staff: _Staff,
        rng: random.Random,
        today: date,
    ) -> None:
        self._db = db
        self._dept = dept_by_id
        self._owner = system_owner
        self._names = system_names
        self._staff = staff
        self._rng = rng
        self._today = today

    def _head(self, dept_id: int | None) -> int | None:
        d = self._dept.get(dept_id) if dept_id is not None else None
        return d.head_employee_id if d else None

    def case(
        self,
        template: TaChecklistTemplate,
        items: list[TaChecklistTemplateItem],
        *,
        employee: EmployeeDTO | None,
        person_name: str | None,
        job_title: str,
        department_id: int,
        manager_id: int | None,
        effective: date,
        status: str,
        exit_reason: str | None,
        created: date,
        progress: float,
    ) -> TaLifecycleCase:
        rng = self._rng
        creator = rng.choice(self._staff.hr_users)
        approver = rng.choice(self._staff.approvers)
        decided = status in ("active", "completed", "rejected")
        submitted = status != "draft"
        case = TaLifecycleCase(
            kind=template.kind,
            employee_id=employee.id if employee else None,
            application_id=None,
            person_name=person_name,
            job_title=job_title,
            department_id=department_id,
            manager_employee_id=manager_id,
            effective_date=effective,
            exit_reason=exit_reason,
            template_id=template.id,
            template_version=template.version,
            status=status,
            created_by_user_id=creator,
            submitted_by_user_id=creator if submitted else None,
            decided_by_user_id=approver if decided else None,
            decided_at=_at(created + timedelta(days=1)) if decided else None,
            rejection_reason="Please confirm the last working day with the manager."
            if status == "rejected"
            else None,
            termination_applied=False,
            created_at=_at(created),
            activated_at=_at(created + timedelta(days=1))
            if status in ("active", "completed")
            else None,
            closed_at=(
                _at(effective + timedelta(days=rng.randint(0, 6)))
                if status == "completed"
                else _at(created + timedelta(days=3))
                if status == "cancelled"
                else None
            ),
        )
        self._db.add(case)
        self._db.flush()
        if status not in ("active", "completed"):
            return case
        self._tasks(case, items, progress)
        return case

    def _tasks(
        self, case: TaLifecycleCase, items: list[TaChecklistTemplateItem], progress: float
    ) -> None:
        rng = self._rng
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
        plan = rules.plan_case(
            case.kind,
            specs,
            case.effective_date,
            person_id=case.employee_id,
            manager_id=case.manager_employee_id,
            head_of=self._head,
            system_names=self._names,
            system_owner=lambda key: self._owner.get(key),
        )
        ordered = sorted(plan.tasks, key=lambda t: t.due_date)
        done_count = round(len(ordered) * progress)
        finished = {id(t) for t in ordered[:done_count]}
        rows: list[tuple[TaLifecycleTask, rules.TaskDraft]] = []
        for draft in plan.tasks:
            done = id(draft) in finished
            row = TaLifecycleTask(
                case_id=case.id,
                title=draft.title,
                category=draft.category,
                assignee_employee_id=draft.assignee.employee_id,
                assignee_role=draft.assignee.role,
                due_date=draft.due_date,
                status="done" if done else "open",
                note=rng.choice(EVIDENCE) if done and draft.category != "task" else None,
                system_key=draft.system_key,
                done_by_user_id=rng.choice(self._staff.hr_users) if done else None,
                done_at=_at(
                    min(draft.due_date, self._today) - timedelta(days=rng.randint(0, 2)), 14
                )
                if done
                else None,
            )
            rows.append((row, draft))
        self._db.add_all([r for r, _ in rows])
        self._db.flush()
        documents = [
            TaLifecycleDocument(
                case_id=case.id,
                document_type=d.document_type,
                status="verified"
                if case.status == "completed" or rng.random() < progress
                else "missing",
                due_date=d.due_date,
                checked_by_user_id=rng.choice(self._staff.hr_users),
                checked_at=_at(min(d.due_date, self._today), 11),
            )
            for d in plan.documents
        ]
        for doc in documents:
            if doc.status == "missing":
                doc.checked_by_user_id, doc.checked_at = None, None
        self._db.add_all(documents)
        if case.employee_id is None:
            return
        grants = []
        for row, _ in rows:
            if row.system_key is None:
                continue
            is_done = row.status == "done"
            if row.category == "access_grant":
                grants.append(
                    TaAccessGrant(
                        employee_id=case.employee_id,
                        system_key=row.system_key,
                        case_id=case.id,
                        status="active" if is_done else "requested",
                        granted_task_id=row.id,
                        granted_at=row.done_at if is_done else None,
                    )
                )
            else:
                grants.append(
                    TaAccessGrant(
                        employee_id=case.employee_id,
                        system_key=row.system_key,
                        case_id=case.id,
                        status="revoked" if is_done else "active",
                        revoked_task_id=row.id,
                        revoked_at=row.done_at if is_done else None,
                    )
                )
        self._db.add_all(grants)
        self._db.flush()


def seed_lifecycle(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    directory = ports.core_hr(db)
    departments = directory.departments()
    employees = _all_employees(directory)
    if not departments or not employees:
        return
    accounts = AccountDirectory(db)
    hr_users = [a.user_id for a in accounts.with_roles([Role.HR_SPECIALIST])]
    approvers = [a.user_id for a in accounts.with_roles([Role.HR_ADMIN])]
    staff = _Staff(hr_users or approvers or [0], approvers or hr_users or [0])
    demo_people = {e for e in (a.employee_id for a in accounts.all_workforce()) if e is not None}
    now = datetime.now(UTC)
    today = now.date()

    by_code = {d.code: d for d in departments}
    systems = [
        TaAccessSystem(
            key=key,
            name=name,
            owner_department_id=by_code[code].id if code in by_code else None,
        )
        for key, name, code in SYSTEMS
    ]
    db.add_all(systems)
    templates = _make_templates(db, by_code, now, staff.hr_users[0])
    items = {
        t.id: list(
            db.execute(
                select(TaChecklistTemplateItem)
                .where(TaChecklistTemplateItem.template_id == t.id)
                .order_by(TaChecklistTemplateItem.position)
            ).scalars()
        )
        for t in templates.values()
    }
    general_on = templates["Onboarding: everyone"]
    eng_on = templates.get("Onboarding: Engineering")
    off = templates["Offboarding: everyone"]
    builder = _Builder(
        db,
        {d.id: d for d in departments},
        {s.key: s.owner_department_id for s in systems},
        {s.key: s.name for s in systems},
        staff,
        rng,
        today,
    )

    eligible = [e for e in employees if e.id not in demo_people]
    # Completed onboarding for the newest hires. The window is twelve months when it has enough
    # people; the demo organisation was built long ago, so it often falls back to the newest few.
    newest = sorted(eligible, key=lambda e: (e.hire_date, e.id), reverse=True)
    wanted = max(MIN_PAST_ONBOARDINGS, min(MAX_PAST_ONBOARDINGS, len(employees) // 10))
    recent = [e for e in newest if e.hire_date >= today - timedelta(days=365)]
    past = recent[:wanted] if len(recent) >= MIN_PAST_ONBOARDINGS else newest[:wanted]
    for e in past:
        template = eng_on if eng_on and e.department_id == eng_on.department_id else general_on
        builder.case(
            template,
            items[template.id],
            employee=e,
            person_name=None,
            job_title=e.job_title,
            department_id=e.department_id,
            manager_id=e.manager_id,
            effective=e.hire_date,
            status="completed",
            exit_reason=None,
            created=e.hire_date - timedelta(days=rng.randint(10, 21)),
            progress=1.0,
        )

    # Joiners waiting for review: fictional names, no employee record yet.
    heads = [d for d in departments if d.head_employee_id]
    for n, (name, title) in enumerate(JOINER_NAMES[:3]):
        dept = heads[n % len(heads)] if heads else departments[0]
        template = eng_on if eng_on and dept.id == eng_on.department_id else general_on
        builder.case(
            template,
            items[template.id],
            employee=None,
            person_name=name,
            job_title=title,
            department_id=dept.id,
            manager_id=dept.head_employee_id,
            effective=today + timedelta(days=rng.randint(14, 35)),
            status="pending_approval" if n == 2 else "draft",
            exit_reason=None,
            created=today - timedelta(days=rng.randint(1, 6)),
            progress=0.0,
        )

    # Leavers. Pick people in id order from a shuffled copy, so the draw is stable.
    pool = sorted(eligible, key=lambda e: e.id)
    rng.shuffle(pool)
    active = max(3, min(25, len(employees) // 80))
    states = ["active"] * active + ["pending_approval", "draft", "cancelled", "rejected"]
    for state in states:
        if not pool:
            break
        e = pool.pop()
        reasons = list(EXIT_REASON_WEIGHTS)
        reason = rng.choices(reasons, [EXIT_REASON_WEIGHTS[r] for r in reasons])[0]
        builder.case(
            off,
            items[off.id],
            employee=e,
            person_name=None,
            job_title=e.job_title,
            department_id=e.department_id,
            manager_id=e.manager_id,
            effective=today + timedelta(days=rng.randint(3, 14 if state == "active" else 40)),
            status=state,
            exit_reason=reason,
            created=today - timedelta(days=rng.randint(2, 12)),
            progress=rng.uniform(0.3, 0.75),
        )
    db.flush()
