"""Module 1 organisation and positions: application service (no FastAPI imports).

Applies the permission already checked by the API layer plus the resource rules of
``domain``: headcount scope, no self-change, tree and reporting-line integrity. Every write
leaves an audit event that holds ids and field names only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.exceptions import Conflict, NotFound, PermissionDenied
from app.modules.core_hr import events
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.org import domain
from app.modules.core_hr.org.models import HrPosition
from app.modules.core_hr.org.repository import OrgRepository
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal

_ANY_DAY = date.max  # "everyone not terminated" when checking capacity


class OrgAccessDenied(PermissionDenied):
    """Raised after an ``access.denied`` audit row was written. The API layer commits before
    the 403 goes out, so the evidence survives the request's rollback."""


class JobChangeRecorder(Protocol):
    """Writes a job-history row. Implemented by HRIS (``hr_job_history``); optional here.

    ``change_type`` is ``transfer`` or ``manager_change`` (MODULE1_PLAN.md section 3.1).
    """

    def record(
        self,
        *,
        employee_id: int,
        change_type: str,
        effective_date: date,
        department_id: int,
        manager_id: int | None,
        position_id: int | None,
        actor_user_id: int,
    ) -> None: ...


@dataclass(frozen=True)
class DepartmentView:
    id: int
    code: str
    name: str
    parent_id: int | None
    depth: int
    head_employee_id: int | None
    head_name: str | None
    member_count: int


@dataclass(frozen=True)
class PersonView:
    """Basic fields only: no e-mail, phone, birth date, pay or location."""

    id: int
    first_name: str
    last_name: str
    job_title: str
    department_id: int
    department_name: str


@dataclass(frozen=True)
class ChartView:
    person: PersonView
    chain: list[PersonView]  # nearest manager first
    reports: list[PersonView]


@dataclass(frozen=True)
class PositionView:
    id: int
    code: str
    title: str
    department_id: int
    department_name: str
    pay_grade: str
    budgeted_fte: Decimal
    filled_fte: Decimal
    open_fte: Decimal
    reports_to_position_id: int | None
    status: str


@dataclass(frozen=True)
class HeadcountLine:
    department_id: int
    department_code: str
    department_name: str
    depth: int
    budgeted_fte: Decimal
    filled_fte: Decimal
    open_fte: Decimal
    variance_fte: Decimal


@dataclass(frozen=True)
class HeadcountView:
    as_of: date
    rows: list[HeadcountLine]
    totals: domain.HeadcountRow | None


@dataclass(frozen=True)
class AssignmentView:
    employee_id: int
    position_id: int | None
    department_id: int
    department_changed: bool
    over_budget_override: bool


@dataclass(frozen=True)
class ManagerView:
    employee_id: int
    manager_id: int | None


_UNSET: Any = object()


class OrgService:
    def __init__(
        self,
        repo: OrgRepository,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        recorder: JobChangeRecorder | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._recorder = recorder

    # --- audit and denial ----------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _deny(self, p: Principal, target: str, reason: str) -> OrgAccessDenied:
        self._audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details={"reason": reason},
        )
        return OrgAccessDenied("You do not have access to this resource.")

    def _record(
        self, p: Principal, event: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        self._audit.record(
            event,
            AuditOutcome.SUCCESS,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details=details or {},
        )

    # --- departments ---------------------------------------------------------------------

    def _department_views(self) -> list[DepartmentView]:
        rows = domain.build_tree(self._repo.department_nodes(), self._repo.member_counts())
        head_ids = [r.node.head_employee_id for r in rows if r.node.head_employee_id is not None]
        heads = self._repo.employees(head_ids)
        out = []
        for r in rows:
            h = heads.get(r.node.head_employee_id) if r.node.head_employee_id else None
            out.append(
                DepartmentView(
                    r.node.id,
                    r.node.code,
                    r.node.name,
                    r.node.parent_id,
                    r.depth,
                    r.node.head_employee_id,
                    f"{h.first_name} {h.last_name}" if h else None,
                    r.member_count,
                )
            )
        return out

    def tree(self, p: Principal) -> list[DepartmentView]:
        return self._department_views()

    def _department_view(self, department_id: int) -> DepartmentView:
        return next(v for v in self._department_views() if v.id == department_id)

    def _require_active_head(self, employee_id: int) -> None:
        head = self._repo.employee(employee_id)
        if head is None:
            raise domain.OrgInvalid(
                "Department head not found.", code="head_not_found", field="head_employee_id"
            )
        if head.status == "terminated":
            raise domain.OrgInvalid(
                "The department head must be an active employee.",
                code="head_inactive",
                field="head_employee_id",
            )

    def create_department(
        self, p: Principal, *, code: str, name: str, parent_id: int | None, head: int | None
    ) -> DepartmentView:
        if self._repo.department_by_code(code) is not None:
            raise Conflict("This department code is already in use.", code="code_taken")
        domain.check_department_parent(None, parent_id, self._repo.department_parents())
        if head is not None:
            self._require_active_head(head)
        new_id = self._repo.add_department(code, name, parent_id, head)
        self._record(
            p,
            events.DEPARTMENT_CREATED,
            f"department:{new_id}",
            {"code": code, "parent_id": parent_id},
        )
        return self._department_view(new_id)

    def update_department(
        self,
        p: Principal,
        department_id: int,
        *,
        name: str | None = None,
        parent_id: int | None = _UNSET,
        head_employee_id: int | None = _UNSET,
    ) -> DepartmentView:
        dept = self._repo.department(department_id)
        if dept is None:
            raise NotFound("Department not found.")
        changed: list[str] = []
        if name is not None and name != dept.name:
            dept.name = name
            changed.append("name")
        if parent_id is not _UNSET and parent_id != dept.parent_id:
            domain.check_department_parent(
                department_id, parent_id, self._repo.department_parents()
            )
            dept.parent_id = parent_id
            changed.append("parent_id")
        if head_employee_id is not _UNSET and head_employee_id != dept.head_employee_id:
            if head_employee_id is not None:
                self._require_active_head(head_employee_id)
            dept.head_employee_id = head_employee_id
            changed.append("head_employee_id")
        if changed:
            self._repo.flush()
            self._record(
                p, events.DEPARTMENT_UPDATED, f"department:{department_id}", {"fields": changed}
            )
        return self._department_view(department_id)

    # --- chart ---------------------------------------------------------------------------

    def chart(self, p: Principal, employee_id: int) -> ChartView:
        emp = self._repo.employee(employee_id)
        if emp is None or emp.status == "terminated":
            raise NotFound("Employee not found.")
        chain_ids = domain.manager_chain(employee_id, self._repo.manager_map())
        reports = self._repo.direct_reports(employee_id)
        people = self._repo.employees(chain_ids)
        names = self._repo.department_names()

        def view(e: HrEmployee) -> PersonView:
            return PersonView(
                e.id, e.first_name, e.last_name, e.job_title, e.department_id,
                names.get(e.department_id, ""),
            )  # fmt: skip

        return ChartView(
            view(emp),
            [view(people[i]) for i in chain_ids if i in people],
            [view(r) for r in reports],
        )

    # --- positions -----------------------------------------------------------------------

    def _position_views(self, rows: list[HrPosition]) -> list[PositionView]:
        filled = self._repo.filled_fte(self._today())
        names = self._repo.department_names()
        out = []
        for r in rows:
            f = filled.get(r.id, Decimal(0))
            out.append(
                PositionView(
                    r.id,
                    r.code,
                    r.title,
                    r.department_id,
                    names.get(r.department_id, ""),
                    r.pay_grade,
                    r.budgeted_fte,
                    f,
                    max(r.budgeted_fte - f, Decimal(0)),
                    r.reports_to_position_id,
                    r.status,
                )
            )
        return out

    def positions(
        self, p: Principal, *, department_id: int | None, status: str | None
    ) -> list[PositionView]:
        return self._position_views(
            self._repo.positions(department_id=department_id, status=status)
        )

    def create_position(
        self,
        p: Principal,
        *,
        code: str,
        title: str,
        department_id: int,
        pay_grade: str,
        budgeted_fte: Decimal,
        reports_to_position_id: int | None,
    ) -> PositionView:
        if self._repo.department(department_id) is None:
            raise domain.OrgInvalid(
                "Department not found.", code="department_not_found", field="department_id"
            )
        if self._repo.position_by_code(code) is not None:
            raise Conflict("This position code is already in use.", code="code_taken")
        domain.check_position_reports_to(
            None, reports_to_position_id, self._repo.position_reports_to()
        )
        row = self._repo.add_position(
            code=code,
            title=title,
            department_id=department_id,
            pay_grade=pay_grade,
            budgeted_fte=budgeted_fte,
            reports_to_position_id=reports_to_position_id,
            created_at=self._clock.now(),
        )
        self._record(
            p,
            events.POSITION_CREATED,
            f"position:{row.id}",
            {"code": code, "department_id": department_id},
        )
        return self._position_views([row])[0]

    def update_position(
        self,
        p: Principal,
        position_id: int,
        *,
        title: str | None = None,
        pay_grade: str | None = None,
        budgeted_fte: Decimal | None = None,
        status: str | None = None,
        reports_to_position_id: int | None = _UNSET,
    ) -> PositionView:
        pos = self._repo.position(position_id, lock=True)
        if pos is None:
            raise NotFound("Position not found.")
        changed: list[str] = []
        if title is not None and title != pos.title:
            pos.title = title
            changed.append("title")
        if pay_grade is not None and pay_grade != pos.pay_grade:
            pos.pay_grade = pay_grade
            changed.append("pay_grade")
        if budgeted_fte is not None and budgeted_fte != pos.budgeted_fte:
            pos.budgeted_fte = budgeted_fte
            changed.append("budgeted_fte")
        if reports_to_position_id is not _UNSET and (
            reports_to_position_id != pos.reports_to_position_id
        ):
            domain.check_position_reports_to(
                position_id, reports_to_position_id, self._repo.position_reports_to()
            )
            pos.reports_to_position_id = reports_to_position_id
            changed.append("reports_to_position_id")
        if status is not None and status != pos.status:
            domain.check_can_close(status, self._repo.occupant_count(position_id))
            pos.status = status
            changed.append("status")
        if changed:
            self._repo.flush()
            self._record(p, events.POSITION_UPDATED, f"position:{position_id}", {"fields": changed})
        return self._position_views([pos])[0]

    # --- assignments ---------------------------------------------------------------------

    def _active_employee(self, employee_id: int) -> HrEmployee:
        emp = self._repo.employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        if emp.status == "terminated":
            raise Conflict("This employee has left the company.", code="terminated")
        return emp

    def assign_position(
        self,
        p: Principal,
        employee_id: int,
        position_id: int | None,
        *,
        allow_over_budget: bool = False,
    ) -> AssignmentView:
        emp = self._active_employee(employee_id)
        if not domain.may_change_own_org_data(p, employee_id):
            raise self._deny(p, f"employee:{employee_id}:position", domain.REASON_SELF_CHANGE)
        if position_id is None:
            if emp.position_id is not None:
                emp.position_id = None
                self._repo.flush()
                self._record(
                    p,
                    events.POSITION_ASSIGNED,
                    f"employee:{employee_id}",
                    {"position_id": None, "department_changed": False},
                )
            return AssignmentView(employee_id, None, emp.department_id, False, False)

        pos = self._repo.position(position_id, lock=True)
        if pos is None:
            raise NotFound("Position not found.")
        if emp.position_id == pos.id:
            return AssignmentView(employee_id, pos.id, emp.department_id, False, False)
        moves = pos.department_id != emp.department_id
        dept = self._repo.department(emp.department_id)
        if moves and dept is not None and dept.head_employee_id == emp.id:
            raise Conflict(
                "This person heads their department. Appoint a new head first.",
                code="department_head_move",
            )
        filled = self._repo.filled_fte(_ANY_DAY, pos.id).get(pos.id, Decimal(0))
        override = domain.check_can_assign(
            status=pos.status,
            budgeted_fte=pos.budgeted_fte,
            filled_fte=filled,
            employee_fte=domain.fte_of(emp.employment_type),
            allow_over_budget=allow_over_budget,
        )
        emp.position_id = pos.id
        if moves:
            emp.department_id = pos.department_id
        self._repo.flush()
        self._record(
            p,
            events.POSITION_ASSIGNED,
            f"employee:{employee_id}",
            {
                "position_id": pos.id,
                "department_changed": moves,
                "over_budget_override": override,
            },
        )
        if moves and self._recorder is not None:
            self._recorder.record(
                employee_id=emp.id,
                change_type="transfer",
                effective_date=self._today(),
                department_id=emp.department_id,
                manager_id=emp.manager_id,
                position_id=pos.id,
                actor_user_id=p.user_id,
            )
        return AssignmentView(employee_id, pos.id, emp.department_id, moves, override)

    def change_manager(self, p: Principal, employee_id: int, manager_id: int | None) -> ManagerView:
        emp = self._active_employee(employee_id)
        if not domain.may_change_own_org_data(p, employee_id):
            raise self._deny(p, f"employee:{employee_id}:manager", domain.REASON_SELF_CHANGE)
        if manager_id == emp.manager_id:
            return ManagerView(employee_id, emp.manager_id)
        if manager_id is not None:
            boss = self._repo.employee(manager_id)
            if boss is None:
                raise domain.OrgInvalid(
                    "Manager not found.", code="manager_not_found", field="manager_id"
                )
            if boss.status == "terminated":
                raise domain.OrgInvalid(
                    "The manager must be an active employee.",
                    code="manager_inactive",
                    field="manager_id",
                )
        domain.check_reporting_line(employee_id, manager_id, self._repo.manager_map())
        previous = emp.manager_id
        emp.manager_id = manager_id
        self._repo.flush()
        self._record(
            p,
            events.REPORTING_LINE_CHANGED,
            f"employee:{employee_id}",
            {"previous_manager_id": previous, "manager_id": manager_id},
        )
        if self._recorder is not None:
            self._recorder.record(
                employee_id=emp.id,
                change_type="manager_change",
                effective_date=self._today(),
                department_id=emp.department_id,
                manager_id=manager_id,
                position_id=emp.position_id,
                actor_user_id=p.user_id,
            )
        return ManagerView(employee_id, manager_id)

    # --- headcount -----------------------------------------------------------------------

    def headcount(
        self, p: Principal, *, as_of: date | None, department_id: int | None
    ) -> HeadcountView:
        headed = (
            self._repo.headed_department_ids(p.employee_id)
            if p.employee_id is not None
            else frozenset[int]()
        )
        scope = domain.headcount_scope(p, headed, department_id)
        if scope is not None and not scope:
            raise self._deny(p, "headcount", domain.REASON_NOT_DEPARTMENT_HEAD)
        if scope is None and department_id is not None:
            if self._repo.department(department_id) is None:
                raise NotFound("Department not found.")
            scope = frozenset({department_id})
        day = as_of or self._today()
        views = {v.id: v for v in self._department_views()}
        wanted = [d for d in views if scope is None or d in scope]
        rows = domain.headcount_summary(
            wanted, self._repo.position_facts(), self._repo.filled_fte(day)
        )
        by_dept = {r.department_id: r for r in rows}
        lines = [
            HeadcountLine(
                d,
                views[d].code,
                views[d].name,
                views[d].depth,
                by_dept[d].budgeted_fte,
                by_dept[d].filled_fte,
                by_dept[d].open_fte,
                by_dept[d].variance_fte,
            )
            for d in wanted
        ]
        budget = sum((ln.budgeted_fte for ln in lines), Decimal(0))
        filled = sum((ln.filled_fte for ln in lines), Decimal(0))
        totals = domain.HeadcountRow(
            0, budget, filled, max(budget - filled, Decimal(0)), filled - budget
        )
        return HeadcountView(day, lines, totals)
