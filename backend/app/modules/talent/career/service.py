"""Module 2 career and succession: application service (no FastAPI imports).

Rules live in ``potential.py`` and ``policy.py``. SQL lives in ``repository.py``. Facts
about ratings, goals, courses and skills come through the Module 2 and Module 1 ports, so
this slice never reads another slice's tables. This layer checks who may act, runs each
change in one transaction and writes audit events. A denial writes ``access.denied``
first, then raises an error the API layer commits before it returns 403.

Audit details hold ids and codes only: never ratings, reasons or decision notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.core.clock import Clock, as_utc
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import (
    CoreHRDirectory,
    EmployeeFactDTO,
    JobMoveCommand,
    JobMoves,
    OrgDirectory,
    WorkforceFacts,
)
from app.modules.talent import support
from app.modules.talent.career import policy
from app.modules.talent.career import potential as rules
from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCriticalPosition,
    TaInternalApplication,
    TaInternalMove,
    TaPotentialNomination,
    TaSuccessionPlan,
    TaSuccessor,
)
from app.modules.talent.career.repository import CareerRepository
from app.modules.talent.ports import LearningFacts, PerformanceFacts, RatingDTO, SkillsDirectory
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaHireDecision,
    TaRequisition,
)
from app.platform.audit.domain import AuditEventType
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal
from app.platform.notifications.service import EventPublisher

ADVICE = (
    "Suggestions are advice. A person is flagged only when someone nominates them and HR confirms."
)
MIN_TEXT = 10
SUGGESTION_LIMIT = 100
NOMINATION_LIMIT = 200
SCAN_LIMIT = 200
MOVE_LIMIT = 200
MAX_SUCCESSORS = 5
STAGE_TEXT = {
    "applied": "applied",
    "screening": "screening",
    "interview": "interview",
    "offer": "offer",
    "hired": "hired",
    "rejected": "closed without an offer",
    "withdrawn": "withdrawn",
}
EVENT_MOVED = "employee.moved"
EVENT_PROMOTED = "employee.promoted"


class CareerInvalid(AppError):
    status_code = 422
    code = "invalid_career"

    def __init__(self, message: str, *, field: str | None = None, code: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


# --- Views returned to the API layer (every name starts with Career: unique in OpenAPI) -----


@dataclass(frozen=True)
class CareerStepSkillView:
    skill_key: str
    skill_name: str
    required_level: int
    weight: int


@dataclass(frozen=True)
class CareerStepView:
    id: int
    position: int
    title: str
    summary: str
    skills: list[CareerStepSkillView]


@dataclass(frozen=True)
class CareerPathView:
    key: str
    name: str
    description: str
    active: bool
    steps: list[CareerStepView]


@dataclass(frozen=True)
class CareerTargetView:
    step_id: int
    step_title: str
    path_key: str
    path_name: str
    set_at: datetime


@dataclass(frozen=True)
class CareerTargetResult:
    target: CareerTargetView | None


@dataclass(frozen=True)
class CareerGapView:
    skill_key: str
    skill_name: str
    required: int
    current: int
    weight: int


@dataclass(frozen=True)
class CareerStepReadinessView:
    step_id: int
    path_key: str
    path_name: str
    position: int
    title: str
    readiness_pct: float
    skills_met: int
    skills_total: int
    missing: list[CareerGapView]
    is_target: bool


@dataclass(frozen=True)
class CareerReadinessView:
    target_step_id: int | None
    steps: list[CareerStepReadinessView]


@dataclass(frozen=True)
class CareerOpeningSkillView:
    skill_key: str
    skill_name: str
    min_level: int
    my_level: int | None
    met: bool
    required: bool


@dataclass(frozen=True)
class CareerOpeningView:
    id: int
    title: str
    department_id: int
    department_name: str
    hiring_manager_name: str
    headcount: int
    opened_at: datetime | None
    skills: list[CareerOpeningSkillView]
    skills_met: int
    skills_total: int
    my_application_stage: str | None
    can_apply: bool
    blocked_reason: str | None


@dataclass(frozen=True)
class CareerApplicationView:
    id: int
    requisition_id: int
    title: str
    department_name: str
    stage: str
    stage_text: str
    applied_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class CareerSyncResult:
    handled: int
    applicant_notices: int
    manager_notices: int
    moves: int


@dataclass(frozen=True)
class CareerMoveView:
    """An internal hire and whether HR has applied it to the employee record."""

    application_id: int
    employee_id: int
    employee_name: str
    from_job_title: str
    to_job_title: str
    to_department_name: str
    effective_date: date
    kind: str  # promotion | lateral
    status: str  # waiting (start date ahead) | due | applied
    applied_at: datetime | None
    change_types: list[str]
    can_apply: bool


@dataclass(frozen=True)
class CareerCriterionView:
    key: str
    label: str
    rule: str
    met: bool
    has_data: bool
    value: str
    detail: str


@dataclass(frozen=True)
class CareerSuggestionView:
    employee_id: int
    name: str
    job_title: str
    department_name: str
    met_count: int
    suggested: bool
    criteria: list[CareerCriterionView]
    nomination_status: str | None


@dataclass(frozen=True)
class CareerSuggestionsView:
    items: list[CareerSuggestionView]
    total: int
    advice: str
    rule_version: str


@dataclass(frozen=True)
class CareerNominationView:
    id: int
    employee_id: int
    employee_name: str
    job_title: str
    status: str
    reason: str
    nominated_by_name: str
    created_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    met_count: int
    criteria: list[CareerCriterionView]
    can_decide: bool
    can_withdraw: bool


@dataclass(frozen=True)
class CareerPositionView:
    position_id: int
    code: str
    title: str
    department_id: int
    department_name: str
    status: str
    critical: bool


@dataclass(frozen=True)
class CareerWarningView:
    code: str
    text: str


@dataclass(frozen=True)
class CareerSuccessorView:
    employee_id: int
    name: str
    job_title: str
    rank: int
    readiness: str
    readiness_text: str
    readiness_pct: float | None
    suggested_readiness: str | None
    note: str


@dataclass(frozen=True)
class CareerPlanView:
    id: int
    position_id: int
    position_title: str
    department_name: str
    incumbent_employee_id: int | None
    incumbent_name: str | None
    target_step_id: int | None
    target_step_title: str | None
    risk_of_loss: str
    updated_at: datetime
    successors: list[CareerSuccessorView]
    warnings: list[CareerWarningView]


@dataclass(frozen=True)
class CareerCriticalView:
    position_id: int
    code: str
    title: str
    department_id: int
    department_name: str
    reason: str
    marked_at: datetime
    plan_id: int | None
    incumbent_name: str | None
    risk_of_loss: str | None
    successors_total: int
    successors_ready_now: int
    warnings: list[CareerWarningView]


@dataclass(frozen=True)
class CareerPoolView:
    critical_total: int
    with_plan: int
    with_ready_successor: int
    without_ready_successor: int


@dataclass(frozen=True)
class CareerCriticalOverview:
    items: list[CareerCriticalView]
    pool: CareerPoolView


def _text(value: str, *, field: str, low: int, high: int, what: str) -> str:
    clean = " ".join(value.replace("\x00", "").split())
    if len(clean) < low:
        raise CareerInvalid(f"Give {what} of at least {low} characters.", field=field)
    if len(clean) > high:
        raise CareerInvalid(f"{what.capitalize()} can have at most {high} characters.", field=field)
    return clean


class CareerService:
    def __init__(
        self,
        repo: CareerRepository,
        directory: CoreHRDirectory,
        org: OrgDirectory,
        workforce: WorkforceFacts,
        skills: SkillsDirectory,
        performance: PerformanceFacts,
        learning: LearningFacts,
        accounts: AccountDirectory,
        audit: AuditService,
        publisher: EventPublisher,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._dir = directory
        self._org = org
        self._workforce = workforce
        self._skills = skills
        self._performance = performance
        self._learning = learning
        self._accounts = accounts
        self._audit = audit
        self._publisher = publisher
        self._clock = clock
        self._meta = meta
        self._people: dict[int, Any] = {}
        self._active_cache: dict[int, EmployeeFactDTO] | None = None

    # --- helpers -------------------------------------------------------------------------

    def _now(self) -> datetime:
        return self._clock.now()

    def _today(self) -> date:
        return self._clock.now().date()

    def _deny(self, p: Principal, target: str, reason: str) -> support.AuditedDenial:
        return support.deny(self._audit, self._meta, p, target, reason)

    def _record(self, p: Principal | None, event: str, target: str, **details: Any) -> None:
        support.record(self._audit, self._meta, p, event, target, details)

    def _sensitive_read(self, p: Principal, target: str, **details: Any) -> None:
        support.record(self._audit, self._meta, p, AuditEventType.SENSITIVE_READ, target, details)

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.CAREER_TEAM):
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def _person(self, employee_id: int) -> Any:
        if employee_id not in self._people:
            self._people[employee_id] = self._dir.get(employee_id)
        return self._people[employee_id]

    def _name(self, employee_id: int | None) -> str:
        if employee_id is None:
            return ""
        e = self._person(employee_id)
        return "Unknown person" if e is None else f"{e.first_name} {e.last_name}"

    def _title(self, employee_id: int) -> str:
        e = self._person(employee_id)
        return "" if e is None else str(e.job_title)

    def _department(self, department_id: int) -> str:
        names = {d.id: d.name for d in self._dir.departments()}
        return names.get(department_id, "")

    def _department_names(self) -> dict[int, str]:
        return {d.id: d.name for d in self._dir.departments()}

    def _active(self) -> dict[int, EmployeeFactDTO]:
        if self._active_cache is None:
            self._active_cache = {
                f.employee_id: f for f in self._workforce.employees_as_of(self._today())
            }
        return self._active_cache

    def _require_active(self, employee_id: int, *, field: str) -> None:
        if employee_id not in self._active():
            raise CareerInvalid(
                "This person is not an active employee.", field=field, code="unknown_employee"
            )

    def _user_of(self, employee_id: int | None) -> int | None:
        if employee_id is None:
            return None
        acc = self._accounts.for_employees([employee_id]).get(employee_id)
        return None if acc is None else acc.user_id

    def _self_id(self, p: Principal, target: str) -> int:
        if p.employee_id is None:
            raise self._deny(p, target, policy.NO_EMPLOYEE_RECORD)
        return p.employee_id

    # --- paths and steps -------------------------------------------------------------------

    def _path_views(self, paths: list[TaCareerPath]) -> list[CareerPathView]:
        steps = self._repo.steps_by_path([p.key for p in paths])
        skills = self._repo.step_skills(s.id for ss in steps.values() for s in ss)
        names = self._repo.skill_names()
        return [
            CareerPathView(
                p.key,
                p.name,
                p.description,
                bool(p.active),
                [
                    CareerStepView(
                        s.id,
                        s.position,
                        s.title,
                        s.summary,
                        [
                            CareerStepSkillView(
                                k.skill_key,
                                names.get(k.skill_key, k.skill_key),
                                k.required_level,
                                k.weight,
                            )
                            for k in skills.get(s.id, [])
                        ],
                    )
                    for s in steps[p.key]
                ],
            )
            for p in paths
        ]

    def list_paths(self, p: Principal) -> list[CareerPathView]:
        rows = self._repo.paths(include_inactive=policy.is_hr(p))
        return self._path_views(rows)

    def get_path(self, p: Principal, key: str) -> CareerPathView:
        row = self._repo.path(key)
        if row is None or (not row.active and not policy.is_hr(p)):
            raise NotFound("Career path not found.", code="path_not_found")
        return self._path_views([row])[0]

    def save_path(
        self,
        p: Principal,
        key: str,
        *,
        name: str,
        description: str,
        active: bool,
        steps: list[dict[str, Any]],
        create: bool,
    ) -> CareerPathView:
        title = _text(name, field="name", low=2, high=120, what="a name")
        if not 1 <= len(steps) <= 10:
            raise CareerInvalid("A path has 1 to 10 steps.", field="steps")
        known = self._repo.skill_names()
        for i, st in enumerate(steps):
            _text(st["title"], field=f"steps[{i}].title", low=2, high=120, what="a step title")
            keys = [s["skill_key"] for s in st["skills"]]
            if len(keys) > 12:
                raise CareerInvalid("A step has at most 12 skills.", field=f"steps[{i}].skills")
            if len(set(keys)) != len(keys):
                raise CareerInvalid("A skill is listed twice.", field=f"steps[{i}].skills")
            if any(k not in known for k in keys):
                raise CareerInvalid(
                    "Unknown skill.", field=f"steps[{i}].skills", code="unknown_skill"
                )
        row = self._repo.path(key, lock=True)
        if create:
            if row is not None:
                raise Conflict("A career path with this key exists.", code="path_exists")
            row = TaCareerPath(key=key, name=title, description=description, active=active)
            if not self._repo.add_path(row):
                raise Conflict("A career path with this key exists.", code="path_exists")
        else:
            if row is None:
                raise NotFound("Career path not found.", code="path_not_found")
            row.name = title
            row.description = description
            row.active = active
        self._save_steps(key, steps)
        self._record(p, "career.path_saved", f"career_path:{key}", created=create, steps=len(steps))
        return self._path_views([row])[0]

    def _save_steps(self, path_key: str, steps: list[dict[str, Any]]) -> None:
        existing = {s.id: s for s in self._repo.steps_by_path([path_key])[path_key]}
        wanted = {st["id"] for st in steps if st.get("id") is not None}
        foreign = wanted - set(existing)
        if foreign:
            raise CareerInvalid(
                "A step does not belong to this path.", field="steps", code="unknown_step"
            )
        if len(wanted) != sum(1 for st in steps if st.get("id") is not None):
            raise CareerInvalid("A step is listed twice.", field="steps")
        dropped = set(existing) - wanted
        in_use = self._repo.referenced_steps(dropped)
        if in_use:
            raise Conflict(
                "A step that people target or a succession plan uses cannot be removed.",
                code="step_in_use",
            )
        for gone in sorted(dropped):
            self._repo.delete_step(existing[gone])
        # Move kept steps out of the way first: (path, position) is unique.
        for old in existing.values():
            if old.id in wanted:
                old.position = old.position + 1000
        self._repo.db.flush()
        names = self._repo.skill_names()
        for position, st in enumerate(steps, start=1):
            step_id = st.get("id")
            if step_id is None:
                step = TaCareerStep(
                    path_key=path_key,
                    position=position,
                    title=st["title"].strip(),
                    summary=st["summary"],
                )
                self._repo.add_step(step)
            else:
                step = existing[step_id]
                step.position = position
                step.title = st["title"].strip()
                step.summary = st["summary"]
                self._repo.db.flush()
            self._repo.replace_step_skills(
                step.id,
                [
                    TaCareerStepSkill(
                        step_id=step.id,
                        skill_key=s["skill_key"],
                        required_level=s["required_level"],
                        weight=s["weight"],
                    )
                    for s in st["skills"]
                    if s["skill_key"] in names
                ],
            )

    # --- my target and readiness ------------------------------------------------------------

    def _target_view(self, employee_id: int) -> CareerTargetView | None:
        row = self._repo.target(employee_id)
        if row is None:
            return None
        step = self._repo.step(row.step_id)
        path = None if step is None else self._repo.path(step.path_key)
        if step is None or path is None:
            return None
        return CareerTargetView(step.id, step.title, path.key, path.name, row.set_at)

    def my_target(self, p: Principal) -> CareerTargetResult:
        me = self._self_id(p, "career_target:me")
        return CareerTargetResult(self._target_view(me))

    def set_target(self, p: Principal, step_id: int) -> CareerTargetResult:
        me = self._self_id(p, "career_target:me")
        step = self._repo.step(step_id)
        path = None if step is None else self._repo.path(step.path_key)
        if step is None or path is None or not path.active:
            raise CareerInvalid("Unknown career step.", field="step_id", code="unknown_step")
        self._repo.save_target(me, step_id, self._now())
        self._record(p, "career.target_set", f"employee:{me}", step_id=step_id)
        return CareerTargetResult(self._target_view(me))

    def clear_target(self, p: Principal) -> CareerTargetResult:
        me = self._self_id(p, "career_target:me")
        if self._repo.clear_target(me):
            self._record(p, "career.target_cleared", f"employee:{me}")
        return CareerTargetResult(None)

    def _requirements(self, step_ids: list[int]) -> dict[int, list[rules.StepSkill]]:
        names = self._repo.skill_names()
        return {
            sid: [
                rules.StepSkill(
                    r.skill_key, names.get(r.skill_key, r.skill_key), r.required_level, r.weight
                )
                for r in rows
            ]
            for sid, rows in self._repo.step_skills(step_ids).items()
        }

    def my_readiness(self, p: Principal) -> CareerReadinessView:
        me = self._self_id(p, "career_readiness:me")
        paths = self._repo.paths(include_inactive=False)
        steps_by_path = self._repo.steps_by_path([x.key for x in paths])
        all_steps = [s for ss in steps_by_path.values() for s in ss]
        reqs = self._requirements([s.id for s in all_steps])
        profile = self._skills.profile(me)
        target = self._repo.target(me)
        out: list[CareerStepReadinessView] = []
        for path in paths:
            for s in steps_by_path[path.key]:
                r = rules.readiness(reqs.get(s.id, []), profile)
                out.append(
                    CareerStepReadinessView(
                        s.id,
                        path.key,
                        path.name,
                        s.position,
                        s.title,
                        r.pct,
                        r.met,
                        r.total,
                        [
                            CareerGapView(
                                g.skill_key, g.skill_name, g.required, g.current, g.weight
                            )
                            for g in r.missing
                        ],
                        target is not None and target.step_id == s.id,
                    )
                )
        return CareerReadinessView(None if target is None else target.step_id, out)

    # --- internal openings and applications ----------------------------------------------------

    def _opening_view(
        self,
        req: TaRequisition,
        skills: list[Any],
        profile: dict[str, int],
        names: dict[str, str],
        departments: dict[int, str],
        stage: str | None,
        p: Principal,
    ) -> CareerOpeningView:
        items = [
            CareerOpeningSkillView(
                s.skill_key,
                names.get(s.skill_key, s.skill_key),
                s.min_level,
                profile.get(s.skill_key),
                profile.get(s.skill_key, 0) >= s.min_level,
                bool(s.required),
            )
            for s in skills
        ]
        blocked: str | None = None
        if stage is not None:
            blocked = "You already applied."
        elif policy.apply_denial(p, req.hiring_manager_employee_id) is not None:
            blocked = "You are the hiring manager for this opening."
        return CareerOpeningView(
            req.id,
            req.title,
            req.department_id,
            departments.get(req.department_id, ""),
            self._name(req.hiring_manager_employee_id),
            req.headcount,
            req.opened_at,
            items,
            sum(1 for i in items if i.met),
            len(items),
            stage,
            blocked is None,
            blocked,
        )

    def list_openings(self, p: Principal) -> list[CareerOpeningView]:
        reqs = self._repo.open_internal_requisitions()
        skills = self._repo.requisition_skills([r.id for r in reqs])
        profile = {} if p.employee_id is None else self._skills.profile(p.employee_id)
        applied = {} if p.employee_id is None else self._repo.applied_requisitions(p.employee_id)
        names, departments = self._repo.skill_names(), self._department_names()
        return [
            self._opening_view(r, skills[r.id], profile, names, departments, applied.get(r.id), p)
            for r in reqs
        ]

    def _application_views(self, apps: list[TaApplication]) -> list[CareerApplicationView]:
        reqs = self._repo.requisitions({a.requisition_id for a in apps})
        departments = self._department_names()
        return [
            CareerApplicationView(
                a.id,
                a.requisition_id,
                reqs[a.requisition_id].title,
                departments.get(reqs[a.requisition_id].department_id, ""),
                a.stage,
                STAGE_TEXT.get(a.stage, a.stage),
                a.applied_at,
                a.updated_at,
            )
            for a in apps
        ]

    def my_applications(self, p: Principal) -> list[CareerApplicationView]:
        me = self._self_id(p, "career_applications:me")
        return self._application_views(self._repo.applications_of_employee(me))

    def apply(
        self, p: Principal, req_id: int, note: str, idempotency_key: str | None
    ) -> tuple[CareerApplicationView, bool]:
        me = self._self_id(p, f"requisition:{req_id}")
        if idempotency_key:
            existing = self._repo.application_by_key(p.user_id, idempotency_key)
            if existing is not None:
                if existing.employee_id != me or existing.requisition_id != req_id:
                    raise CareerInvalid(
                        "This Idempotency-Key was used for another application.",
                        field="Idempotency-Key",
                    )
                return self._application_views([existing])[0], False
        req = self._repo.requisition(req_id, lock=True)
        if req is None or req.status != "open" or req.visibility not in ("internal", "both"):
            raise NotFound("Opening not found.", code="opening_not_found")
        reason = policy.apply_denial(p, req.hiring_manager_employee_id)
        if reason is not None:
            raise self._deny(p, f"requisition:{req_id}", reason)
        if self._repo.application_of(me, req_id) is not None:
            raise Conflict("You already applied for this opening.", code="already_applied")
        person = self._person(me)
        if person is None:
            raise NotFound("Employee not found.", code="employee_not_found")
        text = _text(note, field="note", low=0, high=1000, what="a note") if note else ""
        now = self._now()
        row = TaApplication(
            candidate_id=None,
            employee_id=me,
            requisition_id=req_id,
            stage="applied",
            cv_text=text,
            created_by_user_id=p.user_id,
            idempotency_key=idempotency_key,
            applied_at=now,
            updated_at=now,
        )
        if not self._repo.add_application(row):
            raise Conflict("You already applied for this opening.", code="already_applied")
        self._repo.add_event(
            TaApplicationEvent(
                application_id=row.id,
                from_stage=None,
                to_stage="applied",
                actor_user_id=p.user_id,
                reason=None,
                at=now,
            )
        )
        self._repo.add_internal(
            TaInternalApplication(
                application_id=row.id,
                employee_id=me,
                from_department_id=person.department_id,
                from_job_title=person.job_title,
                created_at=now,
            )
        )
        self._record(p, "internal.applied", f"application:{row.id}", requisition_id=req_id)
        return self._application_views([row])[0], True

    # --- internal mobility scan -----------------------------------------------------------------

    def scan(self) -> CareerSyncResult:
        """Handle new stage changes of internal applications, once each.

        Recruiting writes the stage history. This scan reads it and (a) tells the applicant,
        (b) tells the applicant's manager when the stage reaches interview, and (c) sends
        ``employee.moved`` (and ``employee.promoted``) when the person is hired. Each stage
        change is claimed in a ledger row first, so a repeated or parallel scan is safe.
        Only the worker (``career_sync`` job) and HR's ``POST /internal/sync`` run it; the
        GET endpoints are pure reads.
        """
        now = self._now()
        handled = applicant = manager = moves = 0
        paths: list[rules.PathSteps] | None = None
        for event, app in self._repo.unhandled_events(SCAN_LIMIT):
            if not self._repo.claim_notice(event.id, now):
                continue
            handled += 1
            employee_id = app.employee_id
            req = self._repo.requisition(app.requisition_id)
            if employee_id is None or req is None:
                continue
            stage = event.to_stage
            owner = self._user_of(employee_id)
            if owner is not None:
                self._publisher.publish(
                    "internal.stage_changed",
                    recipients=[owner],
                    title="Your internal application moved",
                    body=(
                        f"Your application for {req.title} is now at the "
                        f"{STAGE_TEXT.get(stage, stage)} stage."
                    ),
                    link="/careers/openings",
                    data={"application_id": app.id, "stage": stage},
                )
                applicant += 1
            if stage == "interview":
                manager += self._tell_manager(employee_id, req, app.id)
            if stage == "hired":
                if paths is None:
                    paths = self._paths_for_moves()
                self._emit_move(app, req, event, paths)
                moves += 1
        return CareerSyncResult(handled, applicant, manager, moves)

    def _paths_for_moves(self) -> list[rules.PathSteps]:
        grouped: dict[str, list[tuple[int, str]]] = {}
        for key, position, title in self._repo.active_step_titles():
            grouped.setdefault(key, []).append((position, title))
        return [rules.PathSteps(k, v) for k, v in grouped.items()]

    def _tell_manager(self, employee_id: int, req: TaRequisition, app_id: int) -> int:
        person = self._person(employee_id)
        manager_user = None if person is None else self._user_of(person.manager_id)
        if manager_user is None:
            return 0
        self._publisher.publish(
            "internal.applicant_at_interview",
            recipients=[manager_user],
            title="A report reached an internal interview",
            body=f"{self._name(employee_id)} is at the interview stage for {req.title}.",
            link="/careers",
            data={"application_id": app_id},
        )
        return 1

    def _emit_move(
        self,
        app: TaApplication,
        req: TaRequisition,
        event: TaApplicationEvent,
        paths: list[rules.PathSteps],
    ) -> None:
        info = self._repo.internal_info(app.id)
        employee_id = app.employee_id
        assert employee_id is not None
        from_title = "" if info is None else info.from_job_title
        kind = rules.classify_move(from_title, req.title, paths)
        data = {
            "employee_id": employee_id,
            "application_id": app.id,
            "kind": kind,
            "from_department_id": None if info is None else info.from_department_id,
            "to_department_id": req.department_id,
            "moved_on": as_utc(event.at).date().isoformat(),
        }
        self._publisher.publish(
            EVENT_MOVED,
            recipients=[],
            title="Employee moved",
            body="An internal application ended in a hire.",
            data=data,
        )
        if kind == "promotion":
            self._publisher.publish(
                EVENT_PROMOTED,
                recipients=[],
                title="Employee promoted",
                body="An internal hire moved to a later career step.",
                data=data,
            )
        self._record(None, "internal.moved", f"application:{app.id}", kind=kind)

    # --- applying an internal hire to the employee record (Module 1) ---------------------------

    def _move_view(
        self,
        p: Principal,
        decision: TaHireDecision,
        app: TaApplication,
        req: TaRequisition,
        info: TaInternalApplication | None,
        done: TaInternalMove | None,
        paths: list[rules.PathSteps],
    ) -> CareerMoveView:
        employee_id = app.employee_id
        assert employee_id is not None and decision.start_date is not None
        from_title = "" if info is None else info.from_job_title
        if done is not None:
            status = "applied"
        elif decision.start_date > self._today():
            status = "waiting"
        else:
            status = "due"
        return CareerMoveView(
            application_id=app.id,
            employee_id=employee_id,
            employee_name=self._name(employee_id),
            from_job_title=from_title,
            to_job_title=req.title,
            to_department_name=self._department(req.department_id),
            effective_date=decision.start_date,
            kind=done.kind if done else rules.classify_move(from_title, req.title, paths),
            status=status,
            applied_at=done.applied_at if done else None,
            change_types=[t for t in (done.change_types if done else "").split(",") if t],
            can_apply=status == "due" and policy.move_denial(p, employee_id) is None,
        )

    def list_moves(self, p: Principal) -> list[CareerMoveView]:
        """Internal hires, newest first, with their Module 1 status (HR)."""
        hires = self._repo.recent_internal_hires(MOVE_LIMIT)
        done = self._repo.internal_moves([a.id for _d, a, _r, _i in hires])
        paths = self._paths_for_moves()
        return [self._move_view(p, d, a, r, i, done.get(a.id), paths) for d, a, r, i in hires]

    def apply_move(self, p: Principal, app_id: int, moves: JobMoves) -> tuple[CareerMoveView, bool]:
        """Write an internal hire to the employee record through the Module 1 port, once.

        HR applies it on or after the start date (Module 1 refuses a future effective date).
        A second call finds the ledger row and returns it unchanged (``False``).
        """
        hit = self._repo.internal_hire(app_id)
        if hit is None:
            raise NotFound("Internal hire not found.", code="internal_hire_not_found")
        decision, app, req, info = hit
        employee_id = app.employee_id
        assert employee_id is not None and decision.start_date is not None
        reason = policy.move_denial(p, employee_id)
        if reason is not None:
            raise self._deny(p, f"application:{app_id}", reason)
        paths = self._paths_for_moves()
        existing = self._repo.internal_moves([app_id]).get(app_id)
        if existing is not None:
            return self._move_view(p, decision, app, req, info, existing, paths), False
        if decision.start_date > self._today():
            raise Conflict(
                "The move starts on a later date. Apply it on or after the start date.",
                code="move_not_due",
            )
        from_title = "" if info is None else info.from_job_title
        kind = rules.classify_move(from_title, req.title, paths)
        row = TaInternalMove(
            application_id=app_id,
            employee_id=employee_id,
            effective_date=decision.start_date,
            kind=kind,
            change_types="",
            applied_by_user_id=p.user_id,
            applied_at=self._now(),
        )
        if not self._repo.claim_move(row):  # a parallel request applied it first
            again = self._repo.internal_moves([app_id]).get(app_id)
            return self._move_view(p, decision, app, req, info, again, paths), False
        types = moves.apply(
            JobMoveCommand(
                employee_id=employee_id,
                effective_date=decision.start_date,
                job_title=req.title,
                department_id=req.department_id,
                manager_id=req.hiring_manager_employee_id,
                position_id=req.position_id,
                promotion=kind == "promotion",
                note=f"Internal move (application {app_id})",
            ),
            actor_user_id=p.user_id,
        )
        row.change_types = ",".join(types)
        self._people.pop(employee_id, None)
        self._record(
            p, "internal.move_applied", f"application:{app_id}", kind=kind, change_types=types
        )
        return self._move_view(p, decision, app, req, info, row, paths), True

    # --- high potential -------------------------------------------------------------------------

    def _potential_facts(
        self, employee_ids: list[int]
    ) -> dict[int, tuple[rules.PotentialFacts, int | None]]:
        """Facts per person for the rule, and the cycle the rating came from."""
        wanted = set(employee_ids)
        latest: dict[int, RatingDTO] = {}
        for cycle_id, _name, _start, _end in reversed(self._performance.released_cycles()):
            for r in self._performance.ratings(cycle_id):
                if r.employee_id in wanted and r.employee_id not in latest:
                    latest[r.employee_id] = r
        today = self._today()
        window = today - timedelta(days=365)
        passed: dict[int, int] = {}
        for e in self._learning.enrolments(since=today - timedelta(days=730), until=today):
            if (
                e.employee_id in wanted
                and e.status == "completed"
                and e.outcome == "pass"
                and e.completed_on is not None
                and e.completed_on >= window
            ):
                passed[e.employee_id] = passed.get(e.employee_id, 0) + 1
        profiles = self._skills.profiles(wanted)
        targets = self._repo.targets(wanted)
        steps = self._repo.steps(set(targets.values()))
        reqs = self._requirements(list(steps))
        out: dict[int, tuple[rules.PotentialFacts, int | None]] = {}
        for emp in employee_ids:
            rating = latest.get(emp)
            pct: float | None = None
            step_title: str | None = None
            step = steps.get(targets.get(emp, 0))
            if step is not None:
                pct = rules.readiness(reqs.get(step.id, []), profiles.get(emp, {})).pct
                step_title = step.title
            facts = rules.PotentialFacts(
                None if rating is None else rating.overall,
                None if rating is None else rating.goal_progress_pct,
                pct,
                step_title,
                passed.get(emp, 0),
            )
            out[emp] = (facts, None if rating is None else rating.cycle_id)
        return out

    @staticmethod
    def _criteria_views(assessment: rules.PotentialAssessment) -> list[CareerCriterionView]:
        return [
            CareerCriterionView(c.key, c.label, c.rule, c.met, c.has_data, c.value, c.detail)
            for c in assessment.criteria
        ]

    def suggestions(
        self, p: Principal, *, only_suggested: bool, department_id: int | None
    ) -> CareerSuggestionsView:
        active = self._active()
        scope = set(active) if policy.is_hr(p) else set(self._team(p)) & set(active)
        if p.employee_id is not None:
            scope.discard(p.employee_id)  # nobody is suggested to themselves
        if department_id is not None:
            scope = {e for e in scope if active[e].department_id == department_id}
        ordered = sorted(scope)
        facts = self._potential_facts(ordered)
        assessed = {e: rules.assess_potential(facts[e][0]) for e in ordered}
        chosen = [e for e in ordered if assessed[e].suggested or not only_suggested]
        chosen.sort(key=lambda e: (-assessed[e].met_count, e))
        total = len(chosen)
        shown = chosen[:SUGGESTION_LIMIT]
        status = self._repo.open_status(shown)
        departments = self._department_names()
        items = []
        for e in shown:
            person = self._person(e)
            if person is None:
                continue
            a = assessed[e]
            items.append(
                CareerSuggestionView(
                    e,
                    f"{person.first_name} {person.last_name}",
                    person.job_title,
                    departments.get(person.department_id, ""),
                    a.met_count,
                    a.suggested,
                    self._criteria_views(a),
                    status.get(e),
                )
            )
        return CareerSuggestionsView(items, total, ADVICE, rules.RULE_VERSION)

    def nominate(self, p: Principal, employee_id: int, reason: str) -> CareerNominationView:
        denial = policy.nominate_denial(p, employee_id, self._team(p))
        if denial is not None:
            raise self._deny(p, f"employee:{employee_id}", denial)
        text = _text(reason, field="reason", low=MIN_TEXT, high=500, what="a reason")
        if self._person(employee_id) is None:
            raise NotFound("Employee not found.", code="employee_not_found")
        self._require_active(employee_id, field="employee_id")
        if self._repo.open_nomination(employee_id) is not None:
            raise Conflict("This person already has an open nomination.", code="already_nominated")
        facts, cycle_id = self._potential_facts([employee_id])[employee_id]
        assessment = rules.assess_potential(facts)
        row = TaPotentialNomination(
            employee_id=employee_id,
            cycle_id=cycle_id,
            rule_snapshot={
                "met_count": assessment.met_count,
                "suggested": assessment.suggested,
                "criteria": [
                    {
                        "key": c.key,
                        "label": c.label,
                        "rule": c.rule,
                        "met": c.met,
                        "has_data": c.has_data,
                        "value": c.value,
                        "detail": c.detail,
                    }
                    for c in assessment.criteria
                ],
            },
            rule_version=rules.RULE_VERSION,
            status="nominated",
            nominated_by_user_id=p.user_id,
            nominated_by_employee_id=p.employee_id,
            reason=text,
            created_at=self._now(),
        )
        if not self._repo.add_nomination(row):
            raise Conflict("This person already has an open nomination.", code="already_nominated")
        self._record(p, "potential.nominated", f"employee:{employee_id}", nomination_id=row.id)
        return self._nomination_views(p, [row])[0]

    def _nomination_views(
        self, p: Principal, rows: list[TaPotentialNomination]
    ) -> list[CareerNominationView]:
        accounts = self._accounts.by_ids(
            {r.nominated_by_user_id for r in rows}
            | {r.decided_by_user_id for r in rows if r.decided_by_user_id}
        )

        def who(user_id: int | None) -> str | None:
            return (
                None
                if user_id is None or user_id not in accounts
                else accounts[user_id].display_name
            )

        out = []
        for r in rows:
            snap = r.rule_snapshot or {}
            criteria = [
                CareerCriterionView(
                    c["key"],
                    c["label"],
                    c["rule"],
                    bool(c["met"]),
                    bool(c["has_data"]),
                    c["value"],
                    c["detail"],
                )
                for c in snap.get("criteria", [])
            ]
            open_now = r.status == "nominated"
            can_decide = (
                policy.is_hr(p)
                and open_now
                and policy.decide_denial(p, r.employee_id, r.nominated_by_user_id) is None
            )
            can_withdraw = policy.withdraw_denial(p, r.nominated_by_user_id) is None and (
                open_now or (r.status == "confirmed" and policy.is_hr(p))
            )
            out.append(
                CareerNominationView(
                    r.id,
                    r.employee_id,
                    self._name(r.employee_id),
                    self._title(r.employee_id),
                    r.status,
                    r.reason,
                    who(r.nominated_by_user_id) or "",
                    r.created_at,
                    who(r.decided_by_user_id),
                    r.decided_at,
                    r.decision_note,
                    int(snap.get("met_count", 0)),
                    criteria,
                    can_decide,
                    can_withdraw,
                )
            )
        return out

    def list_nominations(self, p: Principal, *, status: str | None) -> list[CareerNominationView]:
        scope = None if policy.is_hr(p) else self._team(p)
        rows = self._repo.nominations(employee_ids=scope, status=status, limit=NOMINATION_LIMIT)
        return self._nomination_views(p, rows)

    def decide(
        self, p: Principal, nomination_id: int, decision: str, note: str
    ) -> CareerNominationView:
        row = self._repo.nomination(nomination_id, lock=True)
        if row is None:
            raise NotFound("Nomination not found.", code="nomination_not_found")
        denial = policy.decide_denial(p, row.employee_id, row.nominated_by_user_id)
        if denial is not None:
            raise self._deny(p, f"nomination:{nomination_id}", denial)
        if decision not in ("confirmed", "declined"):
            raise CareerInvalid("Decide to confirm or decline.", field="decision")
        text = _text(note, field="note", low=MIN_TEXT, high=500, what="a reason")
        if row.status != "nominated":
            raise Conflict(
                "This nomination was already decided or withdrawn.", code="already_decided"
            )
        row.status = decision
        row.decided_by_user_id = p.user_id
        row.decided_at = self._now()
        row.decision_note = text
        self._repo.db.flush()
        self._record(
            p,
            "potential.decided",
            f"nomination:{row.id}",
            employee_id=row.employee_id,
            decision=decision,
        )
        self._publisher.publish(
            "potential.decided",
            recipients=[row.nominated_by_user_id],
            title="Your nomination was decided",
            body="HR confirmed your nomination."
            if decision == "confirmed"
            else "HR declined your nomination.",
            link="/careers/potential",
            data={"nomination_id": row.id, "decision": decision},
        )
        return self._nomination_views(p, [row])[0]

    def withdraw(self, p: Principal, nomination_id: int) -> CareerNominationView:
        row = self._repo.nomination(nomination_id, lock=True)
        if row is None:
            raise NotFound("Nomination not found.", code="nomination_not_found")
        denial = policy.withdraw_denial(p, row.nominated_by_user_id)
        if denial is not None:
            raise self._deny(p, f"nomination:{nomination_id}", denial)
        waiting = row.status == "nominated"
        if not (waiting or (row.status == "confirmed" and policy.is_hr(p))):
            raise Conflict("This nomination cannot be withdrawn.", code="not_withdrawable")
        row.status = "withdrawn"
        self._repo.db.flush()
        self._record(p, "potential.withdrawn", f"nomination:{row.id}", employee_id=row.employee_id)
        return self._nomination_views(p, [row])[0]

    # --- succession -----------------------------------------------------------------------------

    def _positions(self) -> dict[int, Any]:
        return {x.id: x for x in self._org.positions(department_id=None, status=None)}

    @staticmethod
    def _warnings(codes: list[str]) -> list[CareerWarningView]:
        return [CareerWarningView(c, rules.WARNING_TEXT[c]) for c in codes]

    def positions(self, p: Principal) -> list[CareerPositionView]:
        critical = {c.position_id for c in self._repo.critical_positions()}
        departments = self._department_names()
        return [
            CareerPositionView(
                x.id,
                x.code,
                x.title,
                x.department_id,
                departments.get(x.department_id, ""),
                x.status,
                x.id in critical,
            )
            for x in sorted(self._positions().values(), key=lambda x: (x.title, x.id))
        ]

    def mark_critical(self, p: Principal, position_id: int, reason: str) -> CareerCriticalView:
        text = _text(reason, field="reason", low=MIN_TEXT, high=300, what="a reason")
        position = self._positions().get(position_id)
        if position is None:
            raise CareerInvalid("Unknown position.", field="position_id", code="unknown_position")
        if position.status != "active":
            raise CareerInvalid(
                "Only an active position can be critical.",
                field="position_id",
                code="position_not_active",
            )
        self._repo.save_critical(
            TaCriticalPosition(
                position_id=position_id,
                department_id=position.department_id,
                reason=text,
                marked_by_user_id=p.user_id,
                marked_at=self._now(),
            )
        )
        self._record(p, "succession.critical_marked", f"position:{position_id}")
        return self._critical_items(only=position_id)[0]

    def unmark_critical(self, p: Principal, position_id: int) -> None:
        row = self._repo.critical_position(position_id)
        if row is None:
            raise NotFound("This position is not marked as critical.", code="not_critical")
        if self._repo.plan_of_position(position_id) is not None:
            raise Conflict("Remove the succession plan first.", code="has_plan")
        self._repo.delete_critical(row)
        self._record(p, "succession.critical_unmarked", f"position:{position_id}")

    def _critical_items(self, only: int | None = None) -> list[CareerCriticalView]:
        rows = [c for c in self._repo.critical_positions() if only is None or c.position_id == only]
        positions = self._positions()
        departments = self._department_names()
        plans = {pl.position_id: pl for pl in self._repo.plans()}
        successors = self._repo.successors_by_plan([pl.id for pl in plans.values()])
        out = []
        for c in rows:
            pos = positions.get(c.position_id)
            plan = plans.get(c.position_id)
            people = successors.get(plan.id, []) if plan is not None else []
            ready = [s.readiness for s in people]
            codes = rules.succession_warnings(
                has_plan=plan is not None,
                has_incumbent=plan is not None and plan.incumbent_employee_id is not None,
                successor_readiness=ready,
            )
            out.append(
                CareerCriticalView(
                    c.position_id,
                    "" if pos is None else pos.code,
                    "Closed position" if pos is None else pos.title,
                    c.department_id,
                    departments.get(c.department_id, ""),
                    c.reason,
                    c.marked_at,
                    None if plan is None else plan.id,
                    None if plan is None else (self._name(plan.incumbent_employee_id) or None),
                    None if plan is None else plan.risk_of_loss,
                    len(people),
                    sum(1 for r in ready if r == rules.READY_NOW),
                    self._warnings(codes),
                )
            )
        return out

    def critical_overview(self, p: Principal) -> CareerCriticalOverview:
        items = self._critical_items()
        self._sensitive_read(p, "succession:overview", positions=len(items))
        with_plan = sum(1 for i in items if i.plan_id is not None)
        ready = sum(1 for i in items if i.successors_ready_now > 0)
        return CareerCriticalOverview(
            items, CareerPoolView(len(items), with_plan, ready, len(items) - ready)
        )

    def _plan_view(self, plan: TaSuccessionPlan, people: list[TaSuccessor]) -> CareerPlanView:
        position = self._positions().get(plan.position_id)
        step = None if plan.target_step_id is None else self._repo.step(plan.target_step_id)
        pct_of: dict[int, float] = {}
        if step is not None and people:
            reqs = self._requirements([step.id]).get(step.id, [])
            profiles = self._skills.profiles([s.employee_id for s in people])
            pct_of = {
                s.employee_id: rules.readiness(reqs, profiles.get(s.employee_id, {})).pct
                for s in people
            }
        views = [
            CareerSuccessorView(
                s.employee_id,
                self._name(s.employee_id),
                self._title(s.employee_id),
                s.rank,
                s.readiness,
                rules.READINESS_TEXT[s.readiness],
                pct_of.get(s.employee_id),
                rules.suggest_readiness(pct_of[s.employee_id]) if s.employee_id in pct_of else None,
                s.note,
            )
            for s in people
        ]
        codes = rules.succession_warnings(
            has_plan=True,
            has_incumbent=plan.incumbent_employee_id is not None,
            successor_readiness=[s.readiness for s in people],
        )
        dept = self._department_names()
        crit = self._repo.critical_position(plan.position_id)
        return CareerPlanView(
            plan.id,
            plan.position_id,
            "Closed position" if position is None else position.title,
            dept.get(
                crit.department_id if crit else (position.department_id if position else 0), ""
            ),
            plan.incumbent_employee_id,
            self._name(plan.incumbent_employee_id) or None,
            plan.target_step_id,
            None if step is None else step.title,
            plan.risk_of_loss,
            plan.updated_at,
            views,
            self._warnings(codes),
        )

    def list_plans(self, p: Principal) -> list[CareerPlanView]:
        plans = self._repo.plans()
        successors = self._repo.successors_by_plan([x.id for x in plans])
        self._sensitive_read(p, "succession:plans", plans=len(plans))
        return [self._plan_view(x, successors.get(x.id, [])) for x in plans]

    def get_plan(self, p: Principal, plan_id: int) -> CareerPlanView:
        plan = self._repo.plan(plan_id)
        if plan is None:
            raise NotFound("Succession plan not found.", code="plan_not_found")
        self._sensitive_read(p, f"succession_plan:{plan_id}")
        return self._plan_view(plan, self._repo.successors_by_plan([plan_id]).get(plan_id, []))

    def _check_plan_fields(self, incumbent: int | None, step_id: int | None) -> None:
        if incumbent is not None:
            self._require_active(incumbent, field="incumbent_employee_id")
        if step_id is not None:
            step = self._repo.step(step_id)
            if step is None:
                raise CareerInvalid(
                    "Unknown career step.", field="target_step_id", code="unknown_step"
                )

    def create_plan(
        self,
        p: Principal,
        *,
        position_id: int,
        incumbent_employee_id: int | None,
        target_step_id: int | None,
        risk_of_loss: str,
    ) -> CareerPlanView:
        if position_id not in self._positions():
            raise CareerInvalid("Unknown position.", field="position_id", code="unknown_position")
        if self._repo.critical_position(position_id) is None:
            raise CareerInvalid(
                "Mark the position as critical first.", field="position_id", code="not_critical"
            )
        if self._repo.plan_of_position(position_id) is not None:
            raise Conflict("This position already has a succession plan.", code="plan_exists")
        self._check_plan_fields(incumbent_employee_id, target_step_id)
        now = self._now()
        row = TaSuccessionPlan(
            position_id=position_id,
            incumbent_employee_id=incumbent_employee_id,
            target_step_id=target_step_id,
            risk_of_loss=risk_of_loss,
            owner_user_id=p.user_id,
            created_at=now,
            updated_at=now,
        )
        if not self._repo.add_plan(row):
            raise Conflict("This position already has a succession plan.", code="plan_exists")
        self._record(
            p,
            "succession.plan_saved",
            f"succession_plan:{row.id}",
            position_id=position_id,
            created=True,
        )
        return self._plan_view(row, [])

    def update_plan(
        self,
        p: Principal,
        plan_id: int,
        *,
        incumbent_employee_id: int | None,
        target_step_id: int | None,
        risk_of_loss: str,
    ) -> CareerPlanView:
        plan = self._repo.plan(plan_id, lock=True)
        if plan is None:
            raise NotFound("Succession plan not found.", code="plan_not_found")
        self._check_plan_fields(incumbent_employee_id, target_step_id)
        people = self._repo.successors_by_plan([plan_id]).get(plan_id, [])
        if incumbent_employee_id is not None and any(
            s.employee_id == incumbent_employee_id for s in people
        ):
            raise CareerInvalid(
                "The incumbent is on the successor list.",
                field="incumbent_employee_id",
                code="successor_is_incumbent",
            )
        plan.incumbent_employee_id = incumbent_employee_id
        plan.target_step_id = target_step_id
        plan.risk_of_loss = risk_of_loss
        plan.updated_at = self._now()
        self._repo.db.flush()
        self._record(
            p,
            "succession.plan_saved",
            f"succession_plan:{plan.id}",
            position_id=plan.position_id,
            created=False,
        )
        return self._plan_view(plan, people)

    def set_successors(
        self, p: Principal, plan_id: int, items: list[dict[str, Any]]
    ) -> CareerPlanView:
        plan = self._repo.plan(plan_id, lock=True)
        if plan is None:
            raise NotFound("Succession plan not found.", code="plan_not_found")
        if len(items) > MAX_SUCCESSORS:
            raise CareerInvalid("A plan has at most 5 successors.", field="successors")
        ids = [i["employee_id"] for i in items]
        if len(set(ids)) != len(ids):
            raise CareerInvalid("A person is listed twice.", field="successors")
        for emp in ids:
            reason = policy.successor_denial(p, emp)
            if reason is not None:
                raise self._deny(p, f"succession_plan:{plan_id}", reason)
        if plan.incumbent_employee_id in ids:
            raise CareerInvalid(
                "The incumbent cannot be their own successor.",
                field="successors",
                code="successor_is_incumbent",
            )
        for emp in ids:
            self._require_active(emp, field="successors")
        pct_of: dict[int, float] = {}
        if plan.target_step_id is not None and ids:
            reqs = self._requirements([plan.target_step_id]).get(plan.target_step_id, [])
            profiles = self._skills.profiles(ids)
            pct_of = {e: rules.readiness(reqs, profiles.get(e, {})).pct for e in ids}
        rows = []
        for rank, item in enumerate(items, start=1):
            level = item.get("readiness") or rules.suggest_readiness(
                pct_of.get(item["employee_id"])
            )
            rows.append(
                TaSuccessor(
                    plan_id=plan_id,
                    employee_id=item["employee_id"],
                    readiness=level,
                    rank=rank,
                    note=_text(
                        item.get("note") or "", field="note", low=0, high=300, what="a note"
                    ),
                )
            )
        self._repo.replace_successors(plan_id, rows)
        plan.updated_at = self._now()
        self._repo.db.flush()
        self._record(
            p, "succession.successors_changed", f"succession_plan:{plan_id}", count=len(rows)
        )
        return self._plan_view(plan, rows)
