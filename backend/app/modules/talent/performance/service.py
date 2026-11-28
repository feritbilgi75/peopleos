"""Module 2 performance and goals: application service (no FastAPI imports).

Rules live in ``goals.py``, ``cycle.py`` and ``feedback.py``; who may act lives in
``policy.py``; SQL lives in ``repository.py``. This layer joins them, runs each action in
one transaction and writes the audit events. A denial writes ``access.denied`` first and
raises ``AuditedDenial``; the API layer commits it before the 403 goes out.

Audit events carry ids and small codes only. A rating, a comment or a note never goes into
the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound, PermissionDenied
from app.modules.core_hr.ports import CoreHRDirectory, DepartmentDTO, EmployeeDTO, OrgDirectory
from app.modules.talent import support
from app.modules.talent.performance import cycle as cycle_rules
from app.modules.talent.performance import goals as goal_rules
from app.modules.talent.performance import policy
from app.modules.talent.performance.models import (
    TaGoal,
    TaGoalCheckin,
    TaReview,
    TaReviewCycle,
)
from app.modules.talent.performance.repository import PerformanceRepository, node_of
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Principal
from app.platform.notifications.service import EventPublisher


class InvalidPerformance(AppError):
    status_code = 422
    code = "invalid_performance"

    def __init__(self, message: str, *, code: str | None = None, field: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


def invalid(exc: goal_rules.GoalRuleError | cycle_rules.CycleRuleError) -> InvalidPerformance:
    return InvalidPerformance(exc.message, code=exc.code, field=exc.field)


# --- Views returned to the API layer -------------------------------------------------


@dataclass(frozen=True)
class CycleView:
    id: int
    name: str
    period_start: date
    period_end: date
    status: str
    self_due: date
    manager_due: date
    released_at: datetime | None
    next_status: str | None
    open_actions: list[str]


@dataclass(frozen=True)
class GoalView:
    id: int
    cycle_id: int
    owner_kind: str
    owner_employee_id: int | None
    owner_department_id: int | None
    owner_name: str
    parent_goal_id: int | None
    kind: str
    title: str
    description: str | None
    unit: str | None
    baseline: float | None
    target: float | None
    current: float | None
    weight: float
    status: str
    due_on: date | None
    progress_pct: float | None
    depth: int
    hidden_children: int
    can_edit: bool
    can_checkin: bool


@dataclass(frozen=True)
class GoalTreeView:
    cycle: CycleView
    employee_id: int | None
    nodes: list[GoalView]


@dataclass(frozen=True)
class CheckinView:
    id: int
    value: float
    note: str | None
    at: datetime


@dataclass(frozen=True)
class GoalDetailView:
    goal: GoalView
    checkins: list[CheckinView]


@dataclass(frozen=True)
class CompetencyView:
    key: str
    label: str


@dataclass(frozen=True)
class ScaleView:
    value: int
    label: str


@dataclass(frozen=True)
class ReviewView:
    kind: str
    status: str
    ratings: dict[str, int]
    overall: int | None
    comments: str | None
    reviewer_name: str | None
    submitted_at: datetime | None
    calibrated_overall: int | None
    calibration_note: str | None


@dataclass(frozen=True)
class ResultView:
    overall: int
    label: str
    calibrated: bool


@dataclass(frozen=True)
class MyReviewView:
    cycle: CycleView
    competencies: list[CompetencyView]
    scale: list[ScaleView]
    self_review: ReviewView | None
    manager_review: ReviewView | None
    result: ResultView | None
    goal_progress_pct: float | None
    can_edit: bool


@dataclass(frozen=True)
class EmployeeReviewView:
    cycle: CycleView
    employee_id: int
    employee_name: str
    job_title: str
    competencies: list[CompetencyView]
    scale: list[ScaleView]
    self_review: ReviewView | None
    manager_review: ReviewView | None
    result: ResultView | None
    goal_progress_pct: float | None
    can_write_manager_review: bool
    can_calibrate: bool


@dataclass(frozen=True)
class TeamReviewRow:
    employee_id: int
    employee_name: str
    job_title: str
    goal_progress_pct: float | None
    self_status: str  # not_submitted | submitted
    manager_status: str  # not_started | draft | submitted
    can_review: bool


@dataclass(frozen=True)
class TeamReviewsView:
    cycle: CycleView
    rows: list[TeamReviewRow]


@dataclass(frozen=True)
class OverviewRow:
    employee_id: int
    employee_name: str
    job_title: str
    department_name: str
    self_status: str
    manager_status: str
    manager_overall: int | None
    calibrated_overall: int | None
    final_overall: int | None
    can_calibrate: bool


@dataclass(frozen=True)
class OverviewPage:
    cycle: CycleView
    items: list[OverviewRow]
    total: int
    limit: int
    offset: int


@dataclass
class _Context:
    """Per-request caches, so one request never asks the same question twice."""

    chains: dict[int, list[int]] = field(default_factory=dict)
    people: dict[int, EmployeeDTO | None] = field(default_factory=dict)
    departments: list[DepartmentDTO] | None = None


COMPETENCIES = [CompetencyView(k, v) for k, v in cycle_rules.COMPETENCY_LABELS.items()]
SCALE = [ScaleView(v, label) for v, label in cycle_rules.RATING_LABELS.items()]


def person_name(e: EmployeeDTO | None) -> str:
    return f"{e.first_name} {e.last_name}" if e else "Unknown person"


class PerformanceBase:
    """Shared lookups for the performance services."""

    def __init__(
        self,
        repo: PerformanceRepository,
        people: CoreHRDirectory,
        org: OrgDirectory,
        accounts: AccountDirectory,
        publisher: EventPublisher,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._people = people
        self._org = org
        self._accounts = accounts
        self._pub = publisher
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._ctx = _Context()

    # --- lookups --------------------------------------------------------------------

    def _employee(self, employee_id: int) -> EmployeeDTO | None:
        if employee_id not in self._ctx.people:
            self._ctx.people[employee_id] = self._people.get(employee_id)
        return self._ctx.people[employee_id]

    def _name(self, employee_id: int | None) -> str:
        return person_name(self._employee(employee_id)) if employee_id is not None else ""

    def _chain(self, employee_id: int) -> list[int]:
        if employee_id not in self._ctx.chains:
            self._ctx.chains[employee_id] = self._org.manager_chain(employee_id)
        return self._ctx.chains[employee_id]

    def _departments(self) -> list[DepartmentDTO]:
        if self._ctx.departments is None:
            self._ctx.departments = self._people.departments()
        return self._ctx.departments

    def _department(self, department_id: int | None) -> DepartmentDTO | None:
        return next((d for d in self._departments() if d.id == department_id), None)

    def _me(self, p: Principal) -> int:
        if p.employee_id is None:
            raise PermissionDenied("This account has no employee record.")
        return p.employee_id

    def _cycle(self, p: Principal, cycle_id: int) -> TaReviewCycle:
        """A cycle. Draft cycles are visible to HR only, so employees get 404 for them."""
        c = self._repo.cycle(cycle_id)
        if c is None or (c.status == "draft" and not policy.is_hr(p)):
            raise NotFound("Review cycle not found.")
        return c

    def _employee_or_404(self, employee_id: int) -> EmployeeDTO:
        e = self._employee(employee_id)
        if e is None:
            raise NotFound("Employee not found.")
        return e

    def _cycle_view(self, c: TaReviewCycle) -> CycleView:
        actions = sorted(cycle_rules.PHASES.get(c.status, frozenset()))
        return CycleView(
            c.id,
            c.name,
            c.period_start,
            c.period_end,
            c.status,
            c.self_due,
            c.manager_due,
            c.released_at,
            cycle_rules.next_status(c.status),
            actions,
        )

    def _deny(self, p: Principal, target: str, reason: str) -> support.AuditedDenial:
        return support.deny(self._audit, self._meta, p, target, reason)

    def _record(
        self, p: Principal | None, event: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        support.record(self._audit, self._meta, p, event, target, details)

    def _notify(
        self, employee_ids: list[int], event: str, title: str, body: str, link: str
    ) -> None:
        accounts = self._accounts.for_employees(employee_ids)
        recipients = [a.user_id for a in accounts.values()]
        if recipients:
            self._pub.publish(event, recipients=recipients, title=title, body=body, link=link)


class PerformanceService(PerformanceBase):
    """Cycles, goals and reviews. 360 feedback and notes are in ``feedback_service.py``."""

    # --- cycles ---------------------------------------------------------------------

    def list_cycles(self, p: Principal) -> list[CycleView]:
        return [self._cycle_view(c) for c in self._repo.cycles(include_draft=policy.is_hr(p))]

    def get_cycle(self, p: Principal, cycle_id: int) -> CycleView:
        return self._cycle_view(self._cycle(p, cycle_id))

    def create_cycle(
        self, p: Principal, name: str, start: date, end: date, self_due: date, manager_due: date
    ) -> CycleView:
        name = name.strip()
        if len(name) < 3 or len(name) > 80:
            raise InvalidPerformance("Name the cycle in 3 to 80 characters.", field="name")
        try:
            cycle_rules.check_dates(start, end, self_due, manager_due)
        except cycle_rules.CycleRuleError as exc:
            raise invalid(exc) from exc
        c = TaReviewCycle(
            name=name,
            period_start=start,
            period_end=end,
            status="draft",
            self_due=self_due,
            manager_due=manager_due,
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
        )
        self._repo.add(c)
        self._record(p, "performance.cycle_created", f"cycle:{c.id}")
        return self._cycle_view(c)

    def set_status(self, p: Principal, cycle_id: int, status: str) -> CycleView:
        c = self._cycle(p, cycle_id)
        try:
            cycle_rules.check_transition(c.status, status)
        except cycle_rules.CycleRuleError as exc:
            if exc.code == "unknown_status":
                raise invalid(exc) from exc
            raise Conflict(exc.message, code=exc.code) from exc
        before = c.status
        c.status = status
        if status == "goal_setting":
            self._broadcast(
                "performance.cycle_opened",
                f"Review cycle opened: {c.name}",
                "Set your goals for this period.",
                "/performance",
            )
        elif status == "self_review":
            self._broadcast(
                "performance.review_due",
                f"Self review is open: {c.name}",
                f"Please finish it by {c.self_due.isoformat()}.",
                f"/performance/reviews/{c.id}",
            )
        elif status == "released":
            self._release(p, c)
        self._record(
            p, "performance.cycle_status_changed", f"cycle:{c.id}", {"from": before, "to": status}
        )
        return self._cycle_view(c)

    def _broadcast(self, event: str, title: str, body: str, link: str) -> None:
        recipients = [a.user_id for a in self._accounts.all_workforce()]
        if recipients:
            self._pub.publish(event, recipients=recipients, title=title, body=body, link=link)

    def _release(self, p: Principal, c: TaReviewCycle) -> None:
        """Freeze every submitted manager review: its final rating is written once."""
        now = self._clock.now()
        released: list[TaReview] = []
        for r in self._repo.cycle_reviews(c.id):
            r.released_at = now
            if r.kind == "manager" and r.status == "submitted" and r.overall is not None:
                r.final_overall = cycle_rules.final_rating(r.overall, r.calibrated_overall)
                released.append(r)
        c.released_at = now
        accounts = self._accounts.for_employees([r.employee_id for r in released])
        for r in released:
            account = accounts.get(r.employee_id)
            self._pub.publish(
                "review.completed",
                recipients=[account.user_id] if account else [],
                title=f"Your review is ready: {c.name}",
                body="Your manager's review and your rating are now available.",
                link=f"/performance/reviews/{c.id}",
                data={"employee_id": r.employee_id, "cycle_id": c.id, "overall": r.final_overall},
            )
        self._record(p, "review.released", f"cycle:{c.id}", {"count": len(released)})

    # --- goals ----------------------------------------------------------------------

    def _goal_or_404(self, goal_id: int) -> TaGoal:
        g = self._repo.goal(goal_id)
        if g is None:
            raise NotFound("Goal not found.")
        return g

    def _require_goals_open(self, c: TaReviewCycle) -> None:
        if cycle_rules.allows(c.status, "goals"):
            return
        if c.status == "draft":
            raise Conflict("The cycle has not been opened yet.", code="cycle_not_open")
        raise Conflict("Goals are locked: the cycle has closed.", code="cycle_closed")

    def _head_of(self, g_owner_kind: str, department_id: int | None) -> int | None:
        if g_owner_kind != "department":
            return None
        d = self._department(department_id)
        return d.head_employee_id if d else None

    def _owner_chain(self, owner_kind: str, owner_employee_id: int | None) -> list[int]:
        return (
            self._chain(owner_employee_id) if owner_kind == "person" and owner_employee_id else []
        )

    def _owner_name(self, g: TaGoal) -> str:
        if g.owner_kind == "company":
            return "Company"
        if g.owner_kind == "department":
            d = self._department(g.owner_department_id)
            return d.name if d else "Department"
        return self._name(g.owner_employee_id)

    def _goal_view(
        self,
        p: Principal,
        g: TaGoal,
        cycle: TaReviewCycle,
        progress: float | None,
        depth: int,
        hidden: int,
    ) -> GoalView:
        chain = self._owner_chain(g.owner_kind, g.owner_employee_id)
        head = self._head_of(g.owner_kind, g.owner_department_id)
        open_ = cycle_rules.allows(cycle.status, "goals")
        can_edit = (
            open_
            and policy.deny_goal_edit(p, g.owner_kind, g.owner_employee_id, head, chain) is None
        )
        can_checkin = (
            open_
            and g.kind in goal_rules.MEASURED
            and g.status != "dropped"
            and policy.deny_checkin(p, g.owner_kind, g.owner_employee_id, head, chain) is None
        )
        return GoalView(
            id=g.id,
            cycle_id=g.cycle_id,
            owner_kind=g.owner_kind,
            owner_employee_id=g.owner_employee_id,
            owner_department_id=g.owner_department_id,
            owner_name=self._owner_name(g),
            parent_goal_id=g.parent_goal_id,
            kind=g.kind,
            title=g.title,
            description=g.description,
            unit=g.unit,
            baseline=g.baseline,
            target=g.target,
            current=g.current,
            weight=g.weight,
            status=g.status,
            due_on=g.due_on,
            progress_pct=progress,
            depth=depth,
            hidden_children=hidden,
            can_edit=can_edit,
            can_checkin=can_checkin,
        )

    def tree(self, p: Principal, cycle_id: int, employee_id: int | None) -> GoalTreeView:
        """Company and department goals plus one person's goals (default: the caller's).

        Progress is rolled up over every goal, so a number is right even when some
        children are hidden. Hidden children are only counted.
        """
        c = self._cycle(p, cycle_id)
        target = employee_id if employee_id is not None else p.employee_id
        if (
            target is not None
            and not policy.is_self(p, target)
            and not policy.can_see_person(p, target, self._chain(target))
        ):
            raise self._deny(p, f"goals:employee:{target}", "goal_scope")
        goals = self._repo.cycle_goals(cycle_id)
        progress = goal_rules.rollup([node_of(g) for g in goals])
        shown = {
            g.id
            for g in goals
            if g.owner_kind != "person" or (target is not None and g.owner_employee_id == target)
        }
        kids: dict[int, list[TaGoal]] = {}
        for g in goals:
            if g.parent_goal_id is not None:
                kids.setdefault(g.parent_goal_id, []).append(g)
        roots = [
            g
            for g in goals
            if g.id in shown and (g.parent_goal_id is None or g.parent_goal_id not in shown)
        ]
        out: list[GoalView] = []

        def walk(g: TaGoal, depth: int) -> None:
            children = kids.get(g.id, [])
            visible = [k for k in children if k.id in shown]
            out.append(
                self._goal_view(p, g, c, progress[g.id], depth, len(children) - len(visible))
            )
            for k in visible:
                walk(k, depth + 1)

        for r in roots:
            walk(r, 1)
        return GoalTreeView(self._cycle_view(c), target, out)

    def goal_detail(self, p: Principal, goal_id: int) -> GoalDetailView:
        g = self._goal_or_404(goal_id)
        chain = self._owner_chain(g.owner_kind, g.owner_employee_id)
        if not policy.goal_visible(p, g.owner_kind, g.owner_employee_id, chain):
            raise self._deny(p, f"goal:{g.id}", "goal_not_visible")
        c = self._repo.cycle(g.cycle_id)
        assert c is not None
        goals = self._repo.cycle_goals(g.cycle_id)
        progress = goal_rules.rollup([node_of(x) for x in goals])
        parents = {x.id: x.parent_goal_id for x in goals}
        view = self._goal_view(p, g, c, progress[g.id], goal_rules.depth_of(g.id, parents), 0)
        checkins = [CheckinView(k.id, k.value, k.note, k.at) for k in self._repo.checkins(g.id)]
        return GoalDetailView(view, checkins)

    def create_goal(
        self,
        p: Principal,
        *,
        cycle_id: int,
        kind: str,
        owner_kind: str,
        owner_employee_id: int | None,
        owner_department_id: int | None,
        parent_goal_id: int | None,
        title: str,
        description: str | None,
        unit: str | None,
        baseline: float | None,
        target: float | None,
        weight: float,
        due_on: date | None,
    ) -> GoalView:
        c = self._cycle(p, cycle_id)
        title = title.strip()
        if len(title) < 3 or len(title) > 120:
            raise InvalidPerformance("Write a title of 3 to 120 characters.", field="title")
        if kind not in goal_rules.KINDS or owner_kind not in goal_rules.OWNER_KINDS:
            raise InvalidPerformance("Unknown goal kind or owner.", field="kind")
        if weight <= 0:
            raise InvalidPerformance("The weight must be above zero.", field="weight")
        if owner_kind == "person":
            owner_employee_id = owner_employee_id or p.employee_id
            owner_department_id = None
            if owner_employee_id is None:
                raise InvalidPerformance("Choose who owns the goal.", field="owner_employee_id")
            self._employee_or_404(owner_employee_id)
        elif owner_kind == "department":
            owner_employee_id = None
            if self._department(owner_department_id) is None:
                raise InvalidPerformance("Choose a department.", field="owner_department_id")
        else:
            owner_employee_id = owner_department_id = None
        # Who may set this goal is checked before the cycle phase, so a denial never depends on it.
        reason = policy.deny_goal_create(
            p,
            owner_kind,
            owner_employee_id,
            self._head_of(owner_kind, owner_department_id),
            self._owner_chain(owner_kind, owner_employee_id),
        )
        if reason is not None:
            raise self._deny(p, f"cycle:{c.id}:goals", reason)
        self._require_goals_open(c)
        try:
            if kind in goal_rules.MEASURED:
                goal_rules.check_measure(baseline, target)
            else:
                unit = baseline = target = None
            parent = self._check_parent(
                c, kind, owner_kind, owner_employee_id, owner_department_id, parent_goal_id
            )
        except goal_rules.GoalRuleError as exc:
            raise invalid(exc) from exc
        now = self._clock.now()
        g = TaGoal(
            cycle_id=c.id,
            owner_kind=owner_kind,
            owner_employee_id=owner_employee_id,
            owner_department_id=owner_department_id,
            parent_goal_id=parent.id if parent else None,
            kind=kind,
            title=title,
            description=(description or "").strip() or None,
            unit=(unit or "").strip() or None,
            baseline=baseline,
            target=target,
            current=baseline,
            weight=weight,
            status="active",
            due_on=due_on,
            created_by_user_id=p.user_id,
            created_at=now,
            updated_at=now,
        )
        self._repo.add(g)
        self._record(p, "goal.created", f"goal:{g.id}", {"kind": kind, "owner_kind": owner_kind})
        return self._one_view(p, g, c)

    def _check_parent(
        self,
        c: TaReviewCycle,
        kind: str,
        owner_kind: str,
        owner_employee_id: int | None,
        owner_department_id: int | None,
        parent_goal_id: int | None,
        goal_id: int | None = None,
    ) -> TaGoal | None:
        """Load and check the parent. Raises ``GoalRuleError``; the caller turns it into 422/409."""
        parent: TaGoal | None = None
        if parent_goal_id is not None:
            parent = self._repo.goal(parent_goal_id)
            if parent is None or parent.cycle_id != c.id:
                raise goal_rules.GoalRuleError(
                    "parent_cycle", "The parent goal must be in the same cycle.", "parent_goal_id"
                )
        goals = self._repo.cycle_goals(c.id)
        parents = {g.id: g.parent_goal_id for g in goals}
        if (
            goal_id is not None
            and parent is not None
            and goal_rules.would_cycle(goal_id, parent.id, parents)
        ):
            raise _GoalCycle("A goal cannot sit under itself or one of its own children.")
        goal_rules.check_parent(
            kind=kind,
            owner_kind=owner_kind,
            owner_employee_id=owner_employee_id,
            owner_department_id=owner_department_id,
            parent=node_of(parent) if parent else None,
            parent_department_id=parent.owner_department_id if parent else None,
        )
        if parent is not None:
            if owner_kind == "person" and parent.owner_kind == "department":
                dept = self._employee_or_404(owner_employee_id or 0).department_id
                if dept != parent.owner_department_id:
                    raise goal_rules.GoalRuleError(
                        "parent_department",
                        "Personal goals sit under the goals of your own department.",
                        "parent_goal_id",
                    )
            height = goal_rules.subtree_height(goal_id, parents) if goal_id is not None else 1
            goal_rules.check_depth(goal_rules.depth_of(parent.id, parents), height)
        return parent

    def _one_view(self, p: Principal, g: TaGoal, c: TaReviewCycle) -> GoalView:
        goals = self._repo.cycle_goals(c.id)
        progress = goal_rules.rollup([node_of(x) for x in goals])
        parents = {x.id: x.parent_goal_id for x in goals}
        return self._goal_view(p, g, c, progress[g.id], goal_rules.depth_of(g.id, parents), 0)

    def update_goal(self, p: Principal, goal_id: int, changes: dict[str, Any]) -> GoalView:
        """Apply the fields in ``changes`` (only keys the caller sent)."""
        g = self._goal_or_404(goal_id)
        c = self._repo.cycle(g.cycle_id)
        assert c is not None
        chain = self._owner_chain(g.owner_kind, g.owner_employee_id)
        head = self._head_of(g.owner_kind, g.owner_department_id)
        reason = policy.deny_goal_edit(p, g.owner_kind, g.owner_employee_id, head, chain)
        if reason is not None:
            raise self._deny(p, f"goal:{g.id}", reason)
        self._require_goals_open(c)
        if "title" in changes:
            title = str(changes["title"]).strip()
            if len(title) < 3 or len(title) > 120:
                raise InvalidPerformance("Write a title of 3 to 120 characters.", field="title")
            g.title = title
        if "description" in changes:
            g.description = (changes["description"] or "").strip() or None
        if "weight" in changes:
            if changes["weight"] is None or changes["weight"] <= 0:
                raise InvalidPerformance("The weight must be above zero.", field="weight")
            g.weight = float(changes["weight"])
        if "due_on" in changes:
            g.due_on = changes["due_on"]
        if "status" in changes:
            if changes["status"] not in goal_rules.STATUSES:
                raise InvalidPerformance("Unknown goal status.", field="status")
            g.status = changes["status"]
        if g.kind in goal_rules.MEASURED:
            for key in ("baseline", "target"):
                if key in changes:
                    setattr(g, key, changes[key])
            if "unit" in changes:
                g.unit = (changes["unit"] or "").strip() or None
            try:
                goal_rules.check_measure(g.baseline, g.target)
            except goal_rules.GoalRuleError as exc:
                raise invalid(exc) from exc
        elif any(k in changes for k in ("baseline", "target", "unit")):
            raise InvalidPerformance(
                "An objective has no measure of its own; its progress comes from its children.",
                code="not_measured",
                field="target",
            )
        if "parent_goal_id" in changes and changes["parent_goal_id"] != g.parent_goal_id:
            try:
                parent = self._check_parent(
                    c,
                    g.kind,
                    g.owner_kind,
                    g.owner_employee_id,
                    g.owner_department_id,
                    changes["parent_goal_id"],
                    goal_id=g.id,
                )
            except _GoalCycle as exc:
                raise Conflict(exc.message, code="goal_cycle") from exc
            except goal_rules.GoalRuleError as exc:
                raise invalid(exc) from exc
            g.parent_goal_id = parent.id if parent else None
        g.updated_at = self._clock.now()
        self._repo.add(g)
        self._record(p, "goal.updated", f"goal:{g.id}", {"fields": sorted(changes)})
        return self._one_view(p, g, c)

    def check_in(self, p: Principal, goal_id: int, value: float, note: str | None) -> GoalView:
        g = self._goal_or_404(goal_id)
        c = self._repo.cycle(g.cycle_id)
        assert c is not None
        chain = self._owner_chain(g.owner_kind, g.owner_employee_id)
        head = self._head_of(g.owner_kind, g.owner_department_id)
        reason = policy.deny_checkin(p, g.owner_kind, g.owner_employee_id, head, chain)
        if reason is not None:
            raise self._deny(p, f"goal:{g.id}", reason)
        self._require_goals_open(c)
        if g.kind not in goal_rules.MEASURED:
            raise InvalidPerformance(
                "An objective is not measured directly. Check in on its key results.",
                code="not_measured",
                field="value",
            )
        if g.status == "dropped":
            raise Conflict("This goal was dropped.", code="goal_dropped")
        now = self._clock.now()
        self._repo.add(
            TaGoalCheckin(
                goal_id=g.id,
                value=value,
                note=(note or "").strip() or None,
                by_user_id=p.user_id,
                at=now,
            )
        )
        g.current = value
        g.updated_at = now
        self._record(p, "goal.checkin", f"goal:{g.id}")
        return self._one_view(p, g, c)

    # --- reviews --------------------------------------------------------------------

    def _review_view(self, r: TaReview, *, calibration: bool, final: bool = False) -> ReviewView:
        overall = r.final_overall if final and r.final_overall is not None else r.overall
        return ReviewView(
            kind=r.kind,
            status=r.status,
            ratings={k: int(v) for k, v in (r.ratings or {}).items()},
            overall=overall,
            comments=r.comments,
            reviewer_name=self._name(r.reviewer_employee_id) if r.reviewer_employee_id else None,
            submitted_at=r.submitted_at,
            calibrated_overall=r.calibrated_overall if calibration else None,
            calibration_note=r.calibration_note if calibration else None,
        )

    def _progress_of(self, cycle_id: int, employee_id: int) -> float | None:
        nodes = [node_of(g) for g in self._repo.cycle_goals(cycle_id)]
        return goal_rules.person_progress_map(nodes).get(employee_id)

    @staticmethod
    def _result(manager: TaReview | None) -> ResultView | None:
        if manager is None or manager.final_overall is None:
            return None
        return ResultView(
            manager.final_overall,
            cycle_rules.rating_label(manager.final_overall),
            manager.calibrated_overall is not None
            and manager.calibrated_overall != manager.overall,
        )

    def my_review(self, p: Principal, cycle_id: int) -> MyReviewView:
        me = self._me(p)
        c = self._cycle(p, cycle_id)
        mine = self._repo.review(c.id, me, "self")
        manager = self._repo.review(c.id, me, "manager")
        released = c.status == "released"
        shown = (
            manager
            if released and manager is not None and manager.final_overall is not None
            else None
        )
        return MyReviewView(
            cycle=self._cycle_view(c),
            competencies=COMPETENCIES,
            scale=SCALE,
            self_review=self._review_view(mine, calibration=False) if mine else None,
            manager_review=self._review_view(shown, calibration=False, final=True)
            if shown
            else None,
            result=self._result(shown),
            goal_progress_pct=self._progress_of(c.id, me),
            can_edit=cycle_rules.allows(c.status, "self_review")
            and (mine is None or mine.status == "draft"),
        )

    def save_self_review(
        self,
        p: Principal,
        cycle_id: int,
        ratings: dict[str, int],
        overall: int | None,
        comments: str | None,
        submit: bool,
    ) -> MyReviewView:
        me = self._me(p)
        c = self._cycle(p, cycle_id)
        if not cycle_rules.allows(c.status, "self_review"):
            raise Conflict(
                "Self reviews can be written only in the self review phase.", code="wrong_phase"
            )
        r = self._repo.review(c.id, me, "self")
        if r is not None and r.status == "submitted":
            raise Conflict("Your self review is already submitted.", code="already_submitted")
        r = self._write_review(c, r, me, "self", me, ratings, overall, comments, submit)
        if submit:
            self._record(p, "review.submitted", f"cycle:{c.id}", {"kind": "self"})
        return self.my_review(p, cycle_id)

    def _write_review(
        self,
        c: TaReviewCycle,
        r: TaReview | None,
        employee_id: int,
        kind: str,
        reviewer_id: int,
        ratings: dict[str, int],
        overall: int | None,
        comments: str | None,
        submit: bool,
    ) -> TaReview:
        try:
            cycle_rules.check_ratings(ratings, overall, final=submit)
        except cycle_rules.CycleRuleError as exc:
            raise invalid(exc) from exc
        text = (comments or "").strip() or None
        if text is not None and len(text) > cycle_rules.MAX_COMMENT:
            raise InvalidPerformance(
                "That comment is too long.", code="comment_length", field="comments"
            )
        if r is None:
            r = TaReview(
                cycle_id=c.id, employee_id=employee_id, kind=kind, status="draft", ratings={}
            )
        r.reviewer_employee_id = reviewer_id
        r.ratings = dict(ratings)
        r.overall = overall
        r.comments = text
        if submit:
            r.status = "submitted"
            r.submitted_at = self._clock.now()
        self._repo.add(r)
        return r

    def save_manager_review(
        self,
        p: Principal,
        cycle_id: int,
        employee_id: int,
        ratings: dict[str, int],
        overall: int | None,
        comments: str | None,
        submit: bool,
    ) -> EmployeeReviewView:
        self._me(p)
        self._employee_or_404(employee_id)
        c = self._cycle(p, cycle_id)
        reason = policy.deny_manager_review(p, employee_id, self._chain(employee_id))
        if reason is not None:
            raise self._deny(p, f"review:{c.id}:{employee_id}", reason)
        if not cycle_rules.allows(c.status, "manager_review"):
            raise Conflict(
                "Manager reviews can be written only in the manager review phase.",
                code="wrong_phase",
            )
        r = self._repo.review(c.id, employee_id, "manager")
        if r is not None and (r.status == "submitted" or r.final_overall is not None):
            raise Conflict("This manager review is already submitted.", code="already_submitted")
        assert p.employee_id is not None
        self._write_review(
            c, r, employee_id, "manager", p.employee_id, ratings, overall, comments, submit
        )
        if submit:
            self._record(p, "review.submitted", f"cycle:{c.id}", {"kind": "manager"})
        return self.employee_review(p, cycle_id, employee_id)

    def employee_review(self, p: Principal, cycle_id: int, employee_id: int) -> EmployeeReviewView:
        e = self._employee_or_404(employee_id)
        c = self._cycle(p, cycle_id)
        chain = self._chain(employee_id)
        if not policy.can_see_person(p, employee_id, chain):
            raise self._deny(p, f"review:{c.id}:{employee_id}", "review_scope")
        released = c.status == "released"
        own = self._repo.review(c.id, employee_id, "self")
        manager = self._repo.review(c.id, employee_id, "manager")
        self_shown = own is not None and policy.can_read_self_review(
            p, employee_id, chain, own.status == "submitted"
        )
        manager_shown = manager is not None and policy.can_read_manager_review(
            p, employee_id, chain, released
        )
        mine = policy.is_self(p, employee_id)
        result = (
            self._result(manager)
            if manager is not None and policy.can_read_result(p, employee_id, chain, released)
            else None
        )
        can_write = (
            policy.deny_manager_review(p, employee_id, chain) is None
            and cycle_rules.allows(c.status, "manager_review")
            and (manager is None or manager.status == "draft")
        )
        can_calibrate = (
            policy.is_hr(p)
            and policy.deny_calibration(p, employee_id) is None
            and cycle_rules.allows(c.status, "calibrate")
            and manager is not None
            and manager.status == "submitted"
        )
        return EmployeeReviewView(
            cycle=self._cycle_view(c),
            employee_id=employee_id,
            employee_name=person_name(e),
            job_title=e.job_title,
            competencies=COMPETENCIES,
            scale=SCALE,
            self_review=self._review_view(own, calibration=False)
            if own is not None and self_shown
            else None,
            manager_review=(
                self._review_view(manager, calibration=not mine, final=mine)
                if manager is not None and manager_shown
                else None
            ),
            result=result,
            goal_progress_pct=self._progress_of(c.id, employee_id),
            can_write_manager_review=can_write,
            can_calibrate=can_calibrate,
        )

    def team(self, p: Principal, cycle_id: int) -> TeamReviewsView:
        me = self._me(p)
        c = self._cycle(p, cycle_id)
        reports = sorted(self._people.reports_of(me))
        by_employee: dict[tuple[int, str], TaReview] = {
            (r.employee_id, r.kind): r for r in self._repo.reviews_for(c.id, reports)
        }
        progress = goal_rules.person_progress_map(
            [node_of(g) for g in self._repo.cycle_goals(c.id)]
        )
        open_ = cycle_rules.allows(c.status, "manager_review")
        rows: list[TeamReviewRow] = []
        for eid in reports:
            e = self._employee(eid)
            if e is None:
                continue
            own = by_employee.get((eid, "self"))
            mgr = by_employee.get((eid, "manager"))
            rows.append(
                TeamReviewRow(
                    employee_id=eid,
                    employee_name=person_name(e),
                    job_title=e.job_title,
                    goal_progress_pct=progress.get(eid),
                    self_status="submitted"
                    if own is not None and own.status == "submitted"
                    else "not_submitted",
                    manager_status=mgr.status if mgr is not None else "not_started",
                    can_review=open_ and (mgr is None or mgr.status == "draft"),
                )
            )
        rows.sort(key=lambda r: r.employee_name)
        return TeamReviewsView(self._cycle_view(c), rows)

    def overview(
        self,
        p: Principal,
        cycle_id: int,
        department_id: int | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> OverviewPage:
        c = self._cycle(p, cycle_id)
        people, total = self._people.search(
            query=query, department_id=department_id, limit=limit, offset=offset
        )
        by_employee = {
            (r.employee_id, r.kind): r for r in self._repo.reviews_for(c.id, [e.id for e in people])
        }
        calibrating = cycle_rules.allows(c.status, "calibrate")
        rows: list[OverviewRow] = []
        for e in people:
            own = by_employee.get((e.id, "self"))
            mgr = by_employee.get((e.id, "manager"))
            rows.append(
                OverviewRow(
                    employee_id=e.id,
                    employee_name=person_name(e),
                    job_title=e.job_title,
                    department_name=e.department_name,
                    self_status="submitted"
                    if own is not None and own.status == "submitted"
                    else "not_submitted",
                    manager_status=mgr.status if mgr is not None else "not_started",
                    manager_overall=mgr.overall
                    if mgr is not None and mgr.status == "submitted"
                    else None,
                    calibrated_overall=mgr.calibrated_overall if mgr is not None else None,
                    final_overall=mgr.final_overall if mgr is not None else None,
                    can_calibrate=(
                        calibrating
                        and mgr is not None
                        and mgr.status == "submitted"
                        and policy.deny_calibration(p, e.id) is None
                    ),
                )
            )
        return OverviewPage(self._cycle_view(c), rows, total, limit, offset)

    def calibrate(
        self, p: Principal, cycle_id: int, employee_id: int, overall: int, note: str
    ) -> EmployeeReviewView:
        self._employee_or_404(employee_id)
        c = self._cycle(p, cycle_id)
        reason = policy.deny_calibration(p, employee_id)
        if reason is not None:
            raise self._deny(p, f"review:{c.id}:{employee_id}", reason)
        if not cycle_rules.allows(c.status, "calibrate"):
            raise Conflict(
                "Ratings can be calibrated only in the calibration phase.", code="wrong_phase"
            )
        try:
            cycle_rules.check_ratings({}, overall, final=True)
        except cycle_rules.CycleRuleError as exc:
            raise invalid(exc) from exc
        note = note.strip()
        if len(note) < 3 or len(note) > 500:
            raise InvalidPerformance(
                "Explain the calibration in 3 to 500 characters.", field="note"
            )
        r = self._repo.review(c.id, employee_id, "manager")
        if r is None or r.status != "submitted":
            raise Conflict(
                "There is no submitted manager review to calibrate.", code="no_manager_review"
            )
        if r.final_overall is not None:
            raise Conflict("This rating is already released.", code="already_released")
        r.calibrated_overall = overall
        r.calibration_note = note
        r.calibrated_by_user_id = p.user_id
        r.calibrated_at = self._clock.now()
        self._repo.add(r)
        self._record(p, "review.calibrated", f"cycle:{c.id}")
        return self.employee_review(p, cycle_id, employee_id)


class _GoalCycle(goal_rules.GoalRuleError):
    """A reparent would make a goal its own ancestor (answered as 409 ``goal_cycle``)."""

    def __init__(self, message: str) -> None:
        super().__init__("goal_cycle", message, "parent_goal_id")
