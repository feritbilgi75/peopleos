"""Module 2 recruitment and applicant tracking: application service (no FastAPI imports).

Rules are in ``pipeline.py``, ``screening.py`` and ``policy.py``. SQL is in ``repository.py``.
This layer checks who may act, runs each step in one transaction and writes the audit events.
A denial writes ``access.denied`` first, then raises an exception that the API commits.

Audit details carry ids, stages and codes only. Candidate names, e-mail, CV text, feedback
text, ratings and reasons never go into the audit log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from app.core.clock import Clock, as_utc
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory, OrgDirectory
from app.modules.talent import support
from app.modules.talent.hooks import HireListener
from app.modules.talent.models import TaSkill
from app.modules.talent.recruiting import pipeline as pl
from app.modules.talent.recruiting import policy
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationCv,
    TaApplicationEvent,
    TaCandidate,
    TaHireDecision,
    TaInterview,
    TaInterviewFeedback,
    TaRequisition,
    TaRequisitionKeyword,
    TaRequisitionSkill,
    TaScreeningResult,
)
from app.modules.talent.recruiting.repository import RecruitingRepository
from app.modules.talent.recruiting.screening import (
    CvFileRejected,
    CvFileTooLarge,
    KeywordTerm,
    SkillTerm,
    check_cv_file,
    screen,
)
from app.modules.talent.recruiting.vocabulary import DEFAULT_SYNONYMS
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal, Role
from app.platform.notifications.service import EventPublisher

MAX_CV = 20_000
MAX_NOTES = 2_000
MAX_SKILLS = 12
MAX_KEYWORDS = 20
MAX_PANEL = 5
MIN_REASON = 3
EVENT_HIRED = "candidate.hired"
# Placeholders written over a candidate's personal data on erasure (FR-ATS-009).
ERASED_NAME = "Erased candidate"
ERASED_DOMAIN = "erased.invalid"  # reserved top-level domain: never a real mailbox
ERASED_TEXT = "[erased]"


# --- Errors -------------------------------------------------------------------------------


class InvalidInput(AppError):
    status_code = 422
    code = "invalid_input"

    def __init__(self, message: str, *, field: str | None = None, code: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


class AuditedMiss(NotFound):
    """404 raised after an ``access.denied`` row was written. The API commits it first."""


# --- Inputs -------------------------------------------------------------------------------


@dataclass(frozen=True)
class SkillInput:
    skill_key: str
    min_level: int = 1
    weight: int = 3
    required: bool = False


@dataclass(frozen=True)
class KeywordInput:
    term: str
    weight: int = 2


@dataclass(frozen=True)
class RequisitionInput:
    title: str
    department_id: int
    hiring_manager_employee_id: int
    headcount: int
    skills: list[SkillInput]
    keywords: list[KeywordInput] = field(default_factory=list)
    position_id: int | None = None
    visibility: str = "external"


# --- Views --------------------------------------------------------------------------------


@dataclass(frozen=True)
class SkillReqView:
    skill_key: str
    skill_name: str
    min_level: int
    weight: int
    required: bool


@dataclass(frozen=True)
class KeywordView:
    term: str
    weight: int


@dataclass(frozen=True)
class StageCountView:
    stage: str
    count: int


@dataclass(frozen=True)
class RequisitionSummaryView:
    id: int
    title: str
    department_id: int
    department_name: str
    hiring_manager_employee_id: int
    hiring_manager_name: str
    headcount: int
    hired_count: int
    status: str
    visibility: str
    created_at: datetime
    applicants: int
    stage_counts: list[StageCountView]


@dataclass(frozen=True)
class RequisitionView:
    id: int
    title: str
    department_id: int
    department_name: str
    position_id: int | None
    position_title: str | None
    hiring_manager_employee_id: int
    hiring_manager_name: str
    headcount: int
    hired_count: int
    status: str
    visibility: str
    rejection_reason: str | None
    created_by_me: bool
    created_at: datetime
    opened_at: datetime | None
    closed_at: datetime | None
    skills: list[SkillReqView]
    keywords: list[KeywordView]
    stage_counts: list[StageCountView]
    can_edit: bool
    can_submit: bool
    can_approve: bool
    can_change_status: bool
    can_add_application: bool


@dataclass(frozen=True)
class CandidateView:
    id: int
    display_name: str
    email: str | None  # hidden from a hiring manager
    source: str
    created_at: datetime
    retain_until: date | None
    erased: bool


@dataclass(frozen=True)
class CandidateRow:
    id: int
    display_name: str
    email: str
    source: str
    created_at: datetime
    applications: int
    retain_until: date | None
    erased: bool


@dataclass(frozen=True)
class CandidatePage:
    items: list[CandidateRow]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class CandidateApplicationView:
    application_id: int
    requisition_id: int
    requisition_title: str
    stage: str
    applied_at: datetime


@dataclass(frozen=True)
class CandidateDetailView:
    candidate: CandidateView
    applications: list[CandidateApplicationView]
    can_erase: bool
    erase_blocked_reason: str | None  # candidate_hired | candidate_in_progress | already_erased


@dataclass(frozen=True)
class ApplicationSummaryView:
    id: int
    applicant_name: str
    applicant_kind: str  # candidate | employee
    stage: str
    applied_at: datetime
    updated_at: datetime
    latest_score: float | None
    interviews: int
    allowed_moves: list[str]


@dataclass(frozen=True)
class PipelineColumnView:
    stage: str
    count: int
    applications: list[ApplicationSummaryView]


@dataclass(frozen=True)
class PipelineView:
    requisition: RequisitionView
    columns: list[PipelineColumnView]


@dataclass(frozen=True)
class TermView:
    kind: str
    label: str
    weight: int
    required: bool
    matched: bool
    matched_on: str | None
    snippets: list[str]


@dataclass(frozen=True)
class ScreeningView:
    id: int
    score: float
    rules_version: str
    computed_at: datetime
    matched_weight: int
    total_weight: int
    missing_required: list[str]
    note: str | None
    terms: list[TermView]


@dataclass(frozen=True)
class PanelistView:
    employee_id: int
    name: str
    submitted: bool


@dataclass(frozen=True)
class InterviewView:
    id: int
    kind: str
    scheduled_at: datetime
    duration_min: int
    status: str
    panelists: list[PanelistView]


@dataclass(frozen=True)
class EventView:
    from_stage: str | None
    to_stage: str
    reason: str | None
    at: datetime


@dataclass(frozen=True)
class DecisionView:
    outcome: str
    reason: str
    start_date: date | None
    decided_at: datetime


@dataclass(frozen=True)
class FeedbackView:
    id: int
    interview_id: int
    panelist_employee_id: int
    panelist_name: str
    ratings: dict[str, int]
    recommendation: str
    notes: str
    submitted_at: datetime


@dataclass(frozen=True)
class CvFileView:
    """The uploaded CV file's facts. The content itself comes from the download route."""

    filename: str
    content_type: str
    size_bytes: int
    pages: int | None
    text_truncated: bool
    uploaded_at: datetime


@dataclass(frozen=True)
class CvDownload:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class ApplicationView:
    id: int
    requisition_id: int
    requisition_title: str
    requisition_status: str
    applicant_name: str
    applicant_kind: str
    candidate: CandidateView | None
    stage: str
    cv_text: str
    cv_file: CvFileView | None
    can_edit_cv: bool
    applied_at: datetime
    updated_at: datetime
    history: list[EventView]
    screening: ScreeningView | None
    interviews: list[InterviewView]
    decision: DecisionView | None
    allowed_moves: list[str]
    can_screen: bool
    can_move: bool
    can_schedule: bool
    can_decide: bool


@dataclass(frozen=True)
class InterviewMineView:
    id: int
    kind: str
    scheduled_at: datetime
    duration_min: int
    status: str
    candidate_name: str
    requisition_title: str
    required_skills: list[str]
    cv_text: str
    my_feedback: FeedbackView | None
    can_submit: bool


@dataclass(frozen=True)
class SkillOption:
    key: str
    name: str
    category: str


@dataclass(frozen=True)
class PositionOption:
    id: int
    code: str
    title: str
    department_id: int


# --- Service ------------------------------------------------------------------------------


def _utc(value: datetime) -> datetime:
    return as_utc(value)


def _clean(text: str) -> str:
    return " ".join(text.split())


class RecruitingService:
    def __init__(
        self,
        repo: RecruitingRepository,
        directory: CoreHRDirectory,
        org: OrgDirectory,
        accounts: AccountDirectory,
        publisher: EventPublisher,
        listener: HireListener,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._dir = directory
        self._org = org
        self._accounts = accounts
        self._events = publisher
        self._listener = listener
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._names: dict[int, str] = {}
        self._departments: dict[int, str] | None = None

    # Shared helpers -----------------------------------------------------------------------

    def _now(self) -> datetime:
        return self._clock.now()

    def _record(self, p: Principal, event: str, target: str, **details: Any) -> None:
        support.record(self._audit, self._meta, p, event, target, details)

    def _deny(self, p: Principal, target: str, reason: str) -> support.AuditedDenial:
        return support.deny(self._audit, self._meta, p, target, reason)

    def _miss(self, p: Principal, target: str, reason: str) -> AuditedMiss:
        support.deny(self._audit, self._meta, p, target, reason)
        return AuditedMiss("Not found.")

    def _employee_name(self, employee_id: int) -> str:
        if employee_id not in self._names:
            e = self._dir.get(employee_id)
            self._names[employee_id] = f"{e.first_name} {e.last_name}" if e else "Unknown person"
        return self._names[employee_id]

    def _department_names(self) -> dict[int, str]:
        if self._departments is None:
            self._departments = {d.id: d.name for d in self._dir.departments()}
        return self._departments

    def _reports(self, p: Principal) -> frozenset[int]:
        if policy.is_hr(p) or p.employee_id is None:
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def _applicant(self, app: TaApplication, cands: dict[int, TaCandidate]) -> tuple[str, str]:
        if app.candidate_id is not None:
            c = cands.get(app.candidate_id)
            return (c.display_name if c else "Unknown candidate"), "candidate"
        return self._employee_name(app.employee_id or 0), "employee"

    def _hr_user_ids(self, *, exclude: int | None = None) -> list[int]:
        accounts = self._accounts.with_roles([Role.HR_SPECIALIST, Role.HR_ADMIN])
        return [a.user_id for a in accounts if a.user_id != exclude]

    # Scope guards -------------------------------------------------------------------------

    def _requisition_in_scope(
        self, p: Principal, req_id: int, *, for_update: bool = False
    ) -> TaRequisition:
        req = self._repo.requisition(req_id, for_update=for_update)
        if req is None:
            raise NotFound("Requisition not found.")
        if not policy.can_see_requisition(
            p, req.hiring_manager_employee_id, req.created_by_user_id, self._reports(p)
        ):
            raise self._miss(p, f"requisition:{req_id}", "out_of_scope")
        return req

    def _application_in_scope(
        self, p: Principal, app_id: int, *, for_update: bool = False
    ) -> tuple[TaApplication, TaRequisition]:
        app = self._repo.application(app_id, for_update=for_update)
        if app is None:
            raise NotFound("Application not found.")
        req = self._repo.requisition(app.requisition_id)
        if req is None or not policy.can_see_applicants(p, req.hiring_manager_employee_id):
            raise self._miss(p, f"application:{app_id}", "out_of_scope")
        return app, req

    # Requisition: validation and views ----------------------------------------------------

    def _validate_requisition(self, p: Principal, data: RequisitionInput) -> RequisitionInput:
        title = _clean(data.title)
        if not 3 <= len(title) <= 120:
            raise InvalidInput("The title needs 3 to 120 characters.", field="title")
        if not 1 <= data.headcount <= 50:
            raise InvalidInput("Headcount must be between 1 and 50.", field="headcount")
        if data.visibility not in ("external", "internal", "both"):
            raise InvalidInput("Visibility must be external, internal or both.", field="visibility")
        if not 1 <= len(data.skills) <= MAX_SKILLS:
            raise InvalidInput(f"Add 1 to {MAX_SKILLS} skills.", field="skills")
        keys = [s.skill_key for s in data.skills]
        if len(set(keys)) != len(keys):
            raise InvalidInput("Each skill can be listed once.", field="skills")
        for s in data.skills:
            if not 1 <= s.weight <= 5 or not 1 <= s.min_level <= 5:
                raise InvalidInput("Skill weights and levels must be 1 to 5.", field="skills")
        known = {k.key for k in self._repo.skills(keys)}
        unknown = sorted(set(keys) - known)
        if unknown:
            raise InvalidInput(f"Unknown skill: {unknown[0]}.", field="skills")
        if len(data.keywords) > MAX_KEYWORDS:
            raise InvalidInput(f"Add at most {MAX_KEYWORDS} keywords.", field="keywords")
        terms: list[KeywordInput] = []
        seen: set[str] = set()
        for k in data.keywords:
            term = _clean(k.term)
            if not 2 <= len(term) <= 60 or not 1 <= k.weight <= 5:
                raise InvalidInput(
                    "Keywords need 2 to 60 characters and a weight from 1 to 5.", field="keywords"
                )
            if term.lower() in seen:
                raise InvalidInput("Each keyword can be listed once.", field="keywords")
            seen.add(term.lower())
            terms.append(KeywordInput(term, k.weight))
        if data.department_id not in self._department_names():
            raise InvalidInput("Unknown department.", field="department_id")
        if self._dir.get(data.hiring_manager_employee_id) is None:
            raise InvalidInput("Unknown hiring manager.", field="hiring_manager_employee_id")
        if data.position_id is not None:
            positions = {
                x.id: x for x in self._org.positions(department_id=data.department_id, status=None)
            }
            pos = positions.get(data.position_id)
            if pos is None:
                raise InvalidInput(
                    "That position does not exist in this department.", field="position_id"
                )
            if pos.status == "closed":
                raise InvalidInput("That position is closed.", field="position_id")
        if not policy.can_raise_for(p, data.hiring_manager_employee_id, self._reports(p)):
            raise self._deny(p, "requisition:new", "hiring_manager_out_of_scope")
        return RequisitionInput(
            title,
            data.department_id,
            data.hiring_manager_employee_id,
            data.headcount,
            list(data.skills),
            terms,
            data.position_id,
            data.visibility,
        )

    def _term_rows(
        self, req_id: int, data: RequisitionInput
    ) -> tuple[list[TaRequisitionSkill], list[TaRequisitionKeyword]]:
        return (
            [
                TaRequisitionSkill(
                    requisition_id=req_id,
                    skill_key=s.skill_key,
                    min_level=s.min_level,
                    weight=s.weight,
                    required=s.required,
                )
                for s in data.skills
            ],
            [
                TaRequisitionKeyword(requisition_id=req_id, term=k.term, weight=k.weight)
                for k in data.keywords
            ],
        )

    def _requisition_view(self, p: Principal, req: TaRequisition) -> RequisitionView:
        skills = {s.key: s for s in self._repo.skills()}
        stages = self._repo.stages_by_requisition([req.id])[req.id]
        position_title: str | None = None
        if req.position_id is not None:
            for pos in self._org.positions(department_id=req.department_id, status=None):
                if pos.id == req.position_id:
                    position_title = pos.title
        hr = policy.is_hr(p)
        mine = req.created_by_user_id == p.user_id
        return RequisitionView(
            id=req.id,
            title=req.title,
            department_id=req.department_id,
            department_name=self._department_names().get(req.department_id, "Unknown"),
            position_id=req.position_id,
            position_title=position_title,
            hiring_manager_employee_id=req.hiring_manager_employee_id,
            hiring_manager_name=self._employee_name(req.hiring_manager_employee_id),
            headcount=req.headcount,
            hired_count=self._repo.hire_count(req.id),
            status=req.status,
            visibility=req.visibility,
            rejection_reason=req.rejection_reason,
            created_by_me=mine,
            created_at=_utc(req.created_at),
            opened_at=_utc(req.opened_at) if req.opened_at else None,
            closed_at=_utc(req.closed_at) if req.closed_at else None,
            skills=[
                SkillReqView(
                    s.skill_key,
                    skills[s.skill_key].name if s.skill_key in skills else s.skill_key,
                    s.min_level,
                    s.weight,
                    s.required,
                )
                for s in self._repo.requisition_skills(req.id)
            ],
            keywords=[
                KeywordView(k.term, k.weight) for k in self._repo.requisition_keywords(req.id)
            ],
            stage_counts=[StageCountView(c.stage, c.count) for c in pl.stage_counts(stages)],
            can_edit=req.status == "draft"
            and policy.can_edit_requisition(p, req.created_by_user_id),
            can_submit=req.status == "draft"
            and policy.can_edit_requisition(p, req.created_by_user_id),
            can_approve=req.status == "pending"
            and hr
            and not policy.is_self_approval(p, req.created_by_user_id),
            can_change_status=hr and req.status in pl.STATUS_MOVES,
            can_add_application=hr and pl.accepts_moves(req.status),
        )

    # Requisitions -------------------------------------------------------------------------

    def create_requisition(
        self, p: Principal, data: RequisitionInput, idempotency_key: str | None
    ) -> tuple[RequisitionView, bool]:
        if idempotency_key:
            existing = self._repo.requisition_by_key(p.user_id, idempotency_key)
            if existing is not None:
                return self._replay_requisition(p, existing, data)
        valid = self._validate_requisition(p, data)
        row = TaRequisition(
            title=valid.title,
            department_id=valid.department_id,
            position_id=valid.position_id,
            hiring_manager_employee_id=valid.hiring_manager_employee_id,
            headcount=valid.headcount,
            status="draft",
            visibility=valid.visibility,
            created_by_user_id=p.user_id,
            idempotency_key=idempotency_key,
            created_at=self._now(),
        )
        if not self._repo.add_requisition(row):
            existing = self._repo.requisition_by_key(p.user_id, idempotency_key or "")
            if existing is None:
                raise Conflict("The requisition could not be saved. Try again.", code="conflict")
            return self._replay_requisition(p, existing, data)
        skills, keywords = self._term_rows(row.id, valid)
        self._repo.replace_terms(row.id, skills, keywords)
        self._record(
            p, "requisition.created", f"requisition:{row.id}", department_id=row.department_id
        )
        return self._requisition_view(p, row), True

    def _replay_requisition(
        self, p: Principal, existing: TaRequisition, data: RequisitionInput
    ) -> tuple[RequisitionView, bool]:
        if existing.title != _clean(data.title) or existing.department_id != data.department_id:
            raise InvalidInput(
                "This Idempotency-Key was already used for a different requisition.",
                field="idempotency_key",
                code="idempotency_key_reused",
            )
        return self._requisition_view(p, existing), False

    def update_requisition(
        self, p: Principal, req_id: int, data: RequisitionInput
    ) -> RequisitionView:
        req = self._requisition_in_scope(p, req_id, for_update=True)
        if not policy.can_edit_requisition(p, req.created_by_user_id):
            raise self._deny(p, f"requisition:{req_id}", "not_creator")
        if req.status != "draft":
            raise Conflict("Only a draft requisition can be edited.", code="not_draft")
        valid = self._validate_requisition(p, data)
        req.title = valid.title
        req.department_id = valid.department_id
        req.position_id = valid.position_id
        req.hiring_manager_employee_id = valid.hiring_manager_employee_id
        req.headcount = valid.headcount
        req.visibility = valid.visibility
        skills, keywords = self._term_rows(req.id, valid)
        self._repo.replace_terms(req.id, skills, keywords)
        self._record(p, "requisition.updated", f"requisition:{req.id}")
        return self._requisition_view(p, req)

    def submit_requisition(self, p: Principal, req_id: int) -> RequisitionView:
        req = self._requisition_in_scope(p, req_id, for_update=True)
        if not policy.can_edit_requisition(p, req.created_by_user_id):
            raise self._deny(p, f"requisition:{req_id}", "not_creator")
        if req.status != "draft":
            raise Conflict("Only a draft requisition can be submitted.", code="not_draft")
        req.status = "pending"
        req.rejection_reason = None
        self._record(p, "requisition.submitted", f"requisition:{req.id}")
        self._events.publish(
            "requisition.approval_requested",
            recipients=self._hr_user_ids(exclude=p.user_id),
            title="A requisition needs approval",
            body=f"{req.title} is waiting for HR approval.",
            link=f"/recruiting/requisitions/{req.id}",
            data={"requisition_id": req.id},
        )
        return self._requisition_view(p, req)

    def approve_requisition(self, p: Principal, req_id: int) -> RequisitionView:
        req = self._requisition_in_scope(p, req_id, for_update=True)
        if policy.is_self_approval(p, req.created_by_user_id):
            raise self._deny(p, f"requisition:{req_id}", "self_approval")
        if req.status != "pending":
            raise Conflict("Only a pending requisition can be approved.", code="not_pending")
        now = self._now()
        req.status = "open"
        req.approved_by_user_id = p.user_id
        req.opened_at = now
        self._record(p, "requisition.approved", f"requisition:{req.id}")
        self._events.publish(
            "requisition.approved",
            recipients=[req.created_by_user_id],
            title="Your requisition was approved",
            body=f"{req.title} is open for applications.",
            link=f"/recruiting/requisitions/{req.id}",
            data={"requisition_id": req.id},
        )
        return self._requisition_view(p, req)

    def reject_requisition(self, p: Principal, req_id: int, reason: str) -> RequisitionView:
        req = self._requisition_in_scope(p, req_id, for_update=True)
        if policy.is_self_approval(p, req.created_by_user_id):
            raise self._deny(p, f"requisition:{req_id}", "self_approval")
        text = self._reason(reason, 500)
        if req.status != "pending":
            raise Conflict("Only a pending requisition can be rejected.", code="not_pending")
        req.status = "draft"  # back to the creator, who can edit and send it again
        req.rejection_reason = text
        self._record(p, "requisition.rejected", f"requisition:{req.id}")
        self._events.publish(
            "requisition.rejected",
            recipients=[req.created_by_user_id],
            title="Your requisition was sent back",
            body=f"{req.title} needs changes before it can open.",
            link=f"/recruiting/requisitions/{req.id}",
            data={"requisition_id": req.id},
        )
        return self._requisition_view(p, req)

    def set_requisition_status(self, p: Principal, req_id: int, status: str) -> RequisitionView:
        req = self._requisition_in_scope(p, req_id, for_update=True)
        if not policy.is_hr(p):
            raise self._deny(p, f"requisition:{req_id}", "not_hr")
        if not pl.requisition_move_allowed(req.status, status):
            raise Conflict(
                f"A {req.status} requisition cannot become {status}.", code="invalid_status_change"
            )
        before = req.status
        req.status = status
        if status in ("closed", "cancelled"):
            req.closed_at = self._now()
        self._record(
            p,
            "requisition.status_changed",
            f"requisition:{req.id}",
            **{"from": before, "to": status},
        )
        return self._requisition_view(p, req)

    def list_requisitions(self, p: Principal, status: str | None) -> list[RequisitionSummaryView]:
        if status is not None and status not in pl.REQUISITION_STATUSES:
            raise InvalidInput("Unknown status.", field="status")
        if policy.is_hr(p):
            rows = self._repo.requisitions(
                hiring_manager_ids=None, created_by_user_id=None, status=status
            )
        else:
            scope = set(self._reports(p))
            if p.employee_id is not None:
                scope.add(p.employee_id)
            rows = self._repo.requisitions(
                hiring_manager_ids=scope, created_by_user_id=p.user_id, status=status
            )
        stages = self._repo.stages_by_requisition([r.id for r in rows])
        return [
            RequisitionSummaryView(
                id=r.id,
                title=r.title,
                department_id=r.department_id,
                department_name=self._department_names().get(r.department_id, "Unknown"),
                hiring_manager_employee_id=r.hiring_manager_employee_id,
                hiring_manager_name=self._employee_name(r.hiring_manager_employee_id),
                headcount=r.headcount,
                hired_count=sum(1 for s in stages[r.id] if s == "hired"),
                status=r.status,
                visibility=r.visibility,
                created_at=_utc(r.created_at),
                applicants=len(stages[r.id]),
                stage_counts=[
                    StageCountView(c.stage, c.count) for c in pl.stage_counts(stages[r.id])
                ],
            )
            for r in rows
        ]

    def get_requisition(self, p: Principal, req_id: int) -> RequisitionView:
        return self._requisition_view(p, self._requisition_in_scope(p, req_id))

    def skill_options(self) -> list[SkillOption]:
        return [SkillOption(s.key, s.name, s.category) for s in self._repo.skills()]

    def position_options(self, department_id: int | None) -> list[PositionOption]:
        return [
            PositionOption(x.id, x.code, x.title, x.department_id)
            for x in self._org.positions(department_id=department_id, status="active")
        ]

    # Candidates ---------------------------------------------------------------------------

    def _candidate_view(self, p: Principal, c: TaCandidate) -> CandidateView:
        return CandidateView(
            c.id,
            c.display_name,
            c.email if policy.is_hr(p) and c.erased_at is None else None,
            c.source,
            _utc(c.created_at),
            c.retain_until,
            c.erased_at is not None,
        )

    def _erase_blocker(self, c: TaCandidate, apps: list[TaApplication]) -> str | None:
        if c.erased_at is not None:
            return "already_erased"
        ids = [a.id for a in apps]
        return pl.erase_blocker(
            [a.stage for a in apps], hire_decided=self._repo.any_hire_decision(ids)
        )

    def erase_candidate(self, p: Principal, candidate_id: int) -> CandidateDetailView:
        """Erase a candidate's personal data for good (FR-ATS-009). HR only.

        Name and e-mail become placeholders. CV text, stage and decision reasons, interview
        notes and screening snippets are emptied. Stages, dates, sources, scores and ratings
        stay, so pipeline counts and time-to-hire do not change. A hired candidate (now an
        employee in Module 1) and one with an application in progress cannot be erased (409).
        The audit event holds the id and a count only.
        """
        if not policy.is_hr(p):
            raise self._deny(p, f"candidate:{candidate_id}", "not_hr")
        cand = self._repo.candidate(candidate_id, for_update=True)
        if cand is None:
            raise NotFound("Candidate not found.")
        apps = self._repo.applications_of_candidate(candidate_id)
        blocker = self._erase_blocker(cand, apps)
        if blocker == "already_erased":
            raise Conflict("This candidate's data was already erased.", code=blocker)
        if blocker == pl.ERASE_BLOCKED_HIRED:
            raise Conflict(
                "This candidate was hired. The data now belongs to the employee record.",
                code=blocker,
            )
        if blocker is not None:
            raise Conflict(
                "An application is still in progress. Reject it or mark it withdrawn first.",
                code=blocker,
            )
        now = self._now()
        cand.display_name = ERASED_NAME
        cand.email = f"erased-{cand.id}@{ERASED_DOMAIN}"
        cand.retain_until = None
        cand.erased_at = now
        self._repo.erase_application_texts([a.id for a in apps], ERASED_TEXT)
        self._record(p, "candidate.erased", f"candidate:{cand.id}", applications=len(apps))
        return self.get_candidate(p, candidate_id)

    def create_candidate(
        self, p: Principal, display_name: str, email: str, source: str
    ) -> CandidateView:
        name = _clean(display_name)
        if not 2 <= len(name) <= 120:
            raise InvalidInput("The name needs 2 to 120 characters.", field="display_name")
        if source not in ("referral", "job_board", "agency", "internal", "other"):
            raise InvalidInput("Unknown source.", field="source")
        mail = email.strip().lower()
        if self._repo.candidate_by_email(mail) is not None:
            raise Conflict("A candidate with this e-mail already exists.", code="candidate_exists")
        row = TaCandidate(display_name=name, email=mail, source=source, created_at=self._now())
        if not self._repo.add_candidate(row):
            raise Conflict("A candidate with this e-mail already exists.", code="candidate_exists")
        self._record(p, "candidate.created", f"candidate:{row.id}", source=source)
        return self._candidate_view(p, row)

    def list_candidates(
        self,
        p: Principal,
        query: str | None,
        limit: int,
        offset: int,
        *,
        retention_ended: bool = False,
    ) -> CandidatePage:
        """``retention_ended`` lists only candidates whose retention date has passed and who
        are not erased yet, so HR can review and erase them."""
        rows, total = self._repo.search_candidates(
            query=query,
            limit=limit,
            offset=offset,
            retention_before=self._now().date() if retention_ended else None,
        )
        return CandidatePage(
            [
                CandidateRow(
                    c.id,
                    c.display_name,
                    "" if c.erased_at is not None else c.email,
                    c.source,
                    _utc(c.created_at),
                    n,
                    c.retain_until,
                    c.erased_at is not None,
                )
                for c, n in rows
            ],
            total,
            limit,
            offset,
        )

    def get_candidate(self, p: Principal, candidate_id: int) -> CandidateDetailView:
        cand = self._repo.candidate(candidate_id)
        if cand is None:
            raise NotFound("Candidate not found.")
        if policy.is_hr(p):
            apps = self._repo.applications_of_candidate(candidate_id)
        elif p.employee_id is not None and p.has(Permission.RECRUIT_READ):
            apps = self._repo.applications_visible_to_hiring_manager(candidate_id, p.employee_id)
        else:
            apps = []
        if not apps and not policy.is_hr(p):
            raise self._miss(p, f"candidate:{candidate_id}", "out_of_scope")
        reqs = self._repo.requisitions_by_ids({a.requisition_id for a in apps})
        blocker = self._erase_blocker(cand, apps) if policy.is_hr(p) else "not_hr"
        return CandidateDetailView(
            self._candidate_view(p, cand),
            [
                CandidateApplicationView(
                    a.id,
                    a.requisition_id,
                    reqs[a.requisition_id].title,
                    a.stage,
                    _utc(a.applied_at),
                )
                for a in apps
            ],
            blocker is None,
            blocker,
        )

    # Applications -------------------------------------------------------------------------

    def create_application(
        self,
        p: Principal,
        candidate_id: int,
        requisition_id: int,
        cv_text: str,
        idempotency_key: str | None,
    ) -> tuple[ApplicationView, bool]:
        if len(cv_text) > MAX_CV:
            raise InvalidInput(
                f"The CV text can have at most {MAX_CV} characters.", field="cv_text"
            )
        if idempotency_key:
            existing = self._repo.application_by_key(p.user_id, idempotency_key)
            if existing is not None:
                return self._replay_application(p, existing, candidate_id, requisition_id), False
        cand = self._repo.candidate(candidate_id)
        if cand is None:
            raise InvalidInput("Unknown candidate.", field="candidate_id")
        if cand.erased_at is not None:
            raise Conflict("This candidate's data was erased.", code="candidate_erased")
        req = self._repo.requisition(requisition_id, for_update=True)
        if req is None:
            raise InvalidInput("Unknown requisition.", field="requisition_id")
        if not pl.accepts_moves(req.status):
            raise Conflict(
                "This requisition is not open for applications.", code="requisition_not_open"
            )
        if self._repo.application_of(candidate_id, requisition_id) is not None:
            raise Conflict(
                "This candidate already applied to this requisition.", code="already_applied"
            )
        now = self._now()
        row = TaApplication(
            candidate_id=candidate_id,
            requisition_id=requisition_id,
            stage="applied",
            cv_text=cv_text.replace("\x00", ""),
            created_by_user_id=p.user_id,
            idempotency_key=idempotency_key,
            applied_at=now,
            updated_at=now,
        )
        if not self._repo.add_application(row):
            # Two requests raced: the same key (replay) or the same candidate (duplicate).
            if idempotency_key:
                existing = self._repo.application_by_key(p.user_id, idempotency_key)
                if existing is not None:
                    return self._replay_application(
                        p, existing, candidate_id, requisition_id
                    ), False
            raise Conflict(
                "This candidate already applied to this requisition.", code="already_applied"
            )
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
        self._record(
            p, "application.created", f"application:{row.id}", requisition_id=requisition_id
        )
        return self._application_view(p, row, req), True

    def _replay_application(
        self, p: Principal, existing: TaApplication, candidate_id: int, requisition_id: int
    ) -> ApplicationView:
        if existing.candidate_id != candidate_id or existing.requisition_id != requisition_id:
            raise InvalidInput(
                "This Idempotency-Key was already used for a different application.",
                field="idempotency_key",
                code="idempotency_key_reused",
            )
        req = self._repo.requisition(existing.requisition_id)
        assert req is not None
        return self._application_view(p, existing, req)

    def _allowed_moves(self, p: Principal, app: TaApplication, req: TaRequisition) -> list[str]:
        if not policy.is_hr(p) or not pl.accepts_moves(req.status):
            return []
        return list(pl.allowed_targets(app.stage))

    def _interview_views(self, interviews: list[TaInterview]) -> list[InterviewView]:
        panels = self._repo.panelists([i.id for i in interviews])
        done = {
            (f.interview_id, f.panelist_employee_id) for f in self._repo.feedback_for(panels.keys())
        }
        return [
            InterviewView(
                i.id,
                i.kind,
                _utc(i.scheduled_at),
                i.duration_min,
                i.status,
                [PanelistView(e, self._employee_name(e), (i.id, e) in done) for e in panels[i.id]],
            )
            for i in interviews
        ]

    def _screening_view(self, row: TaScreeningResult) -> ScreeningView:
        x = row.explanation
        return ScreeningView(
            id=row.id,
            score=row.score,
            rules_version=row.rules_version,
            computed_at=_utc(row.computed_at),
            matched_weight=int(x.get("matched_weight", 0)),
            total_weight=int(x.get("total_weight", 0)),
            missing_required=list(x.get("missing_required", [])),
            note=x.get("note"),
            terms=[TermView(**t) for t in x.get("terms", [])],
        )

    def _application_view(
        self, p: Principal, app: TaApplication, req: TaRequisition
    ) -> ApplicationView:
        cands = self._repo.candidates([app.candidate_id] if app.candidate_id else [])
        name, kind = self._applicant(app, cands)
        cand = cands.get(app.candidate_id) if app.candidate_id else None
        shot = self._repo.latest_screening(app.id)
        decision = self._repo.decision(app.id)
        moves = self._allowed_moves(p, app, req)
        open_req = pl.accepts_moves(req.status)
        cv = self._repo.cv_file(app.id)
        return ApplicationView(
            id=app.id,
            requisition_id=req.id,
            requisition_title=req.title,
            requisition_status=req.status,
            applicant_name=name,
            applicant_kind=kind,
            candidate=self._candidate_view(p, cand) if cand else None,
            stage=app.stage,
            cv_text=app.cv_text,
            cv_file=(
                CvFileView(
                    cv.filename,
                    cv.content_type,
                    cv.size_bytes,
                    cv.pages,
                    cv.text_truncated,
                    _utc(cv.uploaded_at),
                )
                if cv
                else None
            ),
            can_edit_cv=not (cand is not None and cand.erased_at is not None),
            applied_at=_utc(app.applied_at),
            updated_at=_utc(app.updated_at),
            history=[
                EventView(e.from_stage, e.to_stage, e.reason, _utc(e.at))
                for e in self._repo.events(app.id)
            ],
            screening=self._screening_view(shot) if shot else None,
            interviews=self._interview_views(self._repo.interviews_of_application(app.id)),
            decision=(
                DecisionView(
                    decision.outcome,
                    decision.reason,
                    decision.start_date,
                    _utc(decision.decided_at),
                )
                if decision
                else None
            ),
            allowed_moves=moves,
            can_screen=not pl.is_terminal(app.stage),
            can_move=bool(moves),
            can_schedule=policy.is_hr(p) and open_req and app.stage == "interview",
            can_decide=(
                decision is None
                and open_req
                and app.stage == "offer"
                and policy.can_decide(p, req.hiring_manager_employee_id)
            ),
        )

    def get_application(self, p: Principal, app_id: int) -> ApplicationView:
        app, req = self._application_in_scope(p, app_id)
        return self._application_view(p, app, req)

    def pipeline_board(self, p: Principal, req_id: int) -> PipelineView:
        req = self._requisition_in_scope(p, req_id)
        if not policy.can_see_applicants(p, req.hiring_manager_employee_id):
            # A manager who only sees the requisition (a report's) gets the counts, no people.
            apps: list[TaApplication] = []
        else:
            apps = self._repo.applications_of_requisition(req_id)
        cands = self._repo.candidates({a.candidate_id for a in apps if a.candidate_id})
        scores = self._repo.latest_scores([a.id for a in apps])
        counts = self._repo.interview_counts([a.id for a in apps])
        rows: dict[str, list[ApplicationSummaryView]] = {s: [] for s in pl.STAGES}
        for a in apps:
            name, kind = self._applicant(a, cands)
            rows[a.stage].append(
                ApplicationSummaryView(
                    a.id,
                    name,
                    kind,
                    a.stage,
                    _utc(a.applied_at),
                    _utc(a.updated_at),
                    scores.get(a.id),
                    counts.get(a.id, 0),
                    self._allowed_moves(p, a, req),
                )
            )
        view = self._requisition_view(p, req)
        all_stages = self._repo.stages_by_requisition([req_id])[req_id]
        totals = {c.stage: c.count for c in pl.stage_counts(all_stages)}
        return PipelineView(
            view,
            [PipelineColumnView(s, totals[s], rows[s]) for s in pl.STAGES],
        )

    def move_stage(
        self, p: Principal, app_id: int, stage: str, reason: str | None
    ) -> ApplicationView:
        app, req = self._application_in_scope(p, app_id, for_update=True)
        if not policy.is_hr(p):
            raise self._deny(p, f"application:{app_id}", "not_hr")
        if not pl.accepts_moves(req.status):
            raise Conflict("This requisition is not open.", code="requisition_not_open")
        try:
            pl.check_transition(app.stage, stage)
        except pl.PipelineError as exc:
            raise Conflict(exc.message, code=exc.code) from exc
        text = self._reason(reason or "", 500) if pl.requires_reason(stage) else None
        self._apply_stage(p, app, stage, text)
        return self._application_view(p, app, req)

    def _apply_stage(
        self, p: Principal, app: TaApplication, stage: str, reason: str | None
    ) -> None:
        before = app.stage
        now = self._now()
        app.stage = stage
        self._repo.touch(app, now)
        self._repo.add_event(
            TaApplicationEvent(
                application_id=app.id,
                from_stage=before,
                to_stage=stage,
                actor_user_id=p.user_id,
                reason=reason,
                at=now,
            )
        )
        self._record(
            p, "application.stage_changed", f"application:{app.id}", **{"from": before, "to": stage}
        )

    @staticmethod
    def _reason(text: str, limit: int) -> str:
        clean = _clean(text)
        if len(clean) < MIN_REASON:
            raise InvalidInput("Give a short reason.", field="reason")
        if len(clean) > limit:
            raise InvalidInput(f"The reason can have at most {limit} characters.", field="reason")
        return clean

    # Screening ----------------------------------------------------------------------------

    def screen(self, p: Principal, app_id: int) -> ScreeningView:
        app, req = self._application_in_scope(p, app_id)
        skills = {s.key: s for s in self._repo.skills()}
        skill_terms = [
            SkillTerm(
                key=r.skill_key,
                name=skills[r.skill_key].name,
                synonyms=tuple(_synonyms(skills[r.skill_key])),
                weight=r.weight,
                required=r.required,
            )
            for r in self._repo.requisition_skills(req.id)
            if r.skill_key in skills
        ]
        keywords = [KeywordTerm(k.term, k.weight) for k in self._repo.requisition_keywords(req.id)]
        result = screen(app.cv_text, skill_terms, keywords)
        row = TaScreeningResult(
            application_id=app.id,
            score=result.score,
            explanation={
                "terms": [
                    {
                        "kind": t.kind,
                        "label": t.label,
                        "weight": t.weight,
                        "required": t.required,
                        "matched": t.matched,
                        "matched_on": t.matched_on,
                        "snippets": list(t.snippets),
                    }
                    for t in result.terms
                ],
                "matched_weight": result.matched_weight,
                "total_weight": result.total_weight,
                "missing_required": list(result.missing_required),
                "note": result.note,
            },
            rules_version=result.rules_version,
            computed_at=self._now(),
        )
        self._repo.add_screening(row)
        self._record(
            p, "screening.scored", f"application:{app.id}", rules_version=result.rules_version
        )
        return self._screening_view(row)

    # CV files -----------------------------------------------------------------------------
    # HR and the requisition's hiring manager (``_application_in_scope``). Anyone else gets
    # 404 with ``access.denied``. Audit details hold sizes and codes, never the text.

    def _cv_target(self, p: Principal, app_id: int) -> tuple[TaApplication, TaRequisition]:
        app, req = self._application_in_scope(p, app_id, for_update=True)
        if app.candidate_id is not None:
            cand = self._repo.candidate(app.candidate_id)
            if cand is not None and cand.erased_at is not None:
                raise Conflict("This candidate's data was erased.", code="candidate_erased")
        return app, req

    def upload_cv(
        self, p: Principal, app_id: int, filename: str | None, data: bytes
    ) -> ApplicationView:
        """Store the CV file and put its extracted text in ``cv_text`` (FR-ATS-002).

        A refused file writes ``application.cv_rejected`` with the reason code; the API
        commits it before answering 422 or 413. The text is cut at ``MAX_CV`` characters.
        """
        app, req = self._cv_target(p, app_id)
        try:
            checked = check_cv_file(filename, data)
        except (CvFileRejected, CvFileTooLarge) as exc:
            self._record(p, "application.cv_rejected", f"application:{app.id}", code=exc.code)
            raise
        text = checked.text.replace("\x00", "")
        now = self._now()
        self._repo.replace_cv_file(
            TaApplicationCv(
                application_id=app.id,
                filename=checked.filename,
                content_type=checked.content_type,
                size_bytes=len(data),
                pages=checked.pages,
                text_truncated=len(text) > MAX_CV,
                data=data,
                uploaded_by_user_id=p.user_id,
                uploaded_at=now,
            )
        )
        app.cv_text = text[:MAX_CV]
        self._repo.touch(app, now)
        self._record(
            p,
            "application.cv_uploaded",
            f"application:{app.id}",
            content_type=checked.content_type,
            size_bytes=len(data),
            pages=checked.pages,
        )
        return self._application_view(p, app, req)

    def download_cv(self, p: Principal, app_id: int) -> CvDownload:
        app, _ = self._application_in_scope(p, app_id)
        row = self._repo.cv_file(app.id)
        if row is None:
            raise NotFound("This application has no CV file.")
        self._record(p, "application.cv_downloaded", f"application:{app.id}")
        return CvDownload(row.filename, row.content_type, row.data)

    def delete_cv(self, p: Principal, app_id: int) -> ApplicationView:
        """Delete the stored file. The text stays: it is what the screening read, and HR can
        clear or correct it with ``update_cv_text``."""
        app, req = self._application_in_scope(p, app_id, for_update=True)
        if not self._repo.delete_cv_file(app.id):
            raise NotFound("This application has no CV file.")
        self._repo.touch(app, self._now())
        self._record(p, "application.cv_deleted", f"application:{app.id}")
        return self._application_view(p, app, req)

    def update_cv_text(self, p: Principal, app_id: int, cv_text: str) -> ApplicationView:
        """HR or the hiring manager corrects the extracted text. Screen again to rescore."""
        if len(cv_text) > MAX_CV:
            raise InvalidInput(
                f"The CV text can have at most {MAX_CV} characters.", field="cv_text"
            )
        app, req = self._cv_target(p, app_id)
        app.cv_text = cv_text.replace("\x00", "")
        self._repo.touch(app, self._now())
        self._record(
            p, "application.cv_text_updated", f"application:{app.id}", length=len(app.cv_text)
        )
        return self._application_view(p, app, req)

    # Interviews ---------------------------------------------------------------------------

    def schedule_interview(
        self,
        p: Principal,
        app_id: int,
        kind: str,
        scheduled_at: datetime,
        duration_min: int,
        panelist_ids: list[int],
    ) -> InterviewView:
        app, req = self._application_in_scope(p, app_id, for_update=True)
        if not policy.is_hr(p):
            raise self._deny(p, f"application:{app_id}", "not_hr")
        if kind not in pl.INTERVIEW_KINDS:
            raise InvalidInput("Unknown interview kind.", field="kind")
        if not 15 <= duration_min <= 240:
            raise InvalidInput("Duration must be 15 to 240 minutes.", field="duration_min")
        ids = list(dict.fromkeys(panelist_ids))
        if not 1 <= len(ids) <= MAX_PANEL:
            raise InvalidInput(
                f"Choose 1 to {MAX_PANEL} different panelists.", field="panelist_employee_ids"
            )
        for e in ids:
            if self._dir.get(e) is None:
                raise InvalidInput("Unknown panelist.", field="panelist_employee_ids")
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=UTC)
        if scheduled_at <= self._now():
            raise InvalidInput("Choose a time in the future.", field="scheduled_at")
        if not pl.accepts_moves(req.status):
            raise Conflict("This requisition is not open.", code="requisition_not_open")
        if app.stage != "interview":
            raise Conflict(
                "Move the application to interview first.", code="not_at_interview_stage"
            )
        row = TaInterview(
            application_id=app.id,
            kind=kind,
            scheduled_at=scheduled_at,
            duration_min=duration_min,
            status="scheduled",
            created_by_user_id=p.user_id,
        )
        self._repo.add_interview(row, ids)
        self._record(p, "interview.scheduled", f"interview:{row.id}", application_id=app.id)
        users = self._accounts.for_employees(ids)
        self._events.publish(
            "interview.scheduled",
            recipients=[a.user_id for a in users.values()],
            title="You are on an interview panel",
            body="Open your interviews to see the candidate summary and the time.",
            link="/recruiting/interviews",
            data={"interview_id": row.id},
        )
        return self._interview_views([row])[0]

    def cancel_interview(self, p: Principal, interview_id: int) -> InterviewView:
        row = self._repo.interview(interview_id, for_update=True)
        if row is None:
            raise NotFound("Interview not found.")
        self._application_in_scope(p, row.application_id)
        if not policy.is_hr(p):
            raise self._deny(p, f"interview:{interview_id}", "not_hr")
        if row.status != "scheduled":
            raise Conflict("Only a scheduled interview can be cancelled.", code="not_scheduled")
        row.status = "cancelled"
        self._record(p, "interview.cancelled", f"interview:{row.id}")
        return self._interview_views([row])[0]

    def my_interviews(self, p: Principal) -> list[InterviewMineView]:
        if p.employee_id is None:
            return []
        rows = self._repo.interviews_of_panelist(p.employee_id)
        apps = {a.id: a for a in (self._repo.application(i.application_id) for i in rows) if a}
        reqs = self._repo.requisitions_by_ids({a.requisition_id for a in apps.values()})
        cands = self._repo.candidates({a.candidate_id for a in apps.values() if a.candidate_id})
        mine = {
            f.interview_id: f
            for f in self._repo.feedback_for([i.id for i in rows])
            if f.panelist_employee_id == p.employee_id
        }
        skill_names = {s.key: s.name for s in self._repo.skills()}
        out: list[InterviewMineView] = []
        for i in rows:
            app = apps[i.application_id]
            req = reqs[app.requisition_id]
            name, _ = self._applicant(app, cands)
            fb = mine.get(i.id)
            out.append(
                InterviewMineView(
                    id=i.id,
                    kind=i.kind,
                    scheduled_at=_utc(i.scheduled_at),
                    duration_min=i.duration_min,
                    status=i.status,
                    candidate_name=name,
                    requisition_title=req.title,
                    required_skills=[
                        skill_names.get(s.skill_key, s.skill_key)
                        for s in self._repo.requisition_skills(req.id)
                    ],
                    cv_text=app.cv_text,
                    my_feedback=self._feedback_view(fb) if fb else None,
                    can_submit=i.status == "scheduled" and fb is None,
                )
            )
        return out

    def _feedback_view(self, f: TaInterviewFeedback) -> FeedbackView:
        return FeedbackView(
            f.id,
            f.interview_id,
            f.panelist_employee_id,
            self._employee_name(f.panelist_employee_id),
            dict(f.ratings),
            f.recommendation,
            f.notes,
            _utc(f.submitted_at),
        )

    def submit_feedback(
        self,
        p: Principal,
        interview_id: int,
        ratings: dict[str, int],
        recommendation: str,
        notes: str,
    ) -> FeedbackView:
        row = self._repo.interview(interview_id, for_update=True)
        if row is None:
            raise NotFound("Interview not found.")
        panel = self._repo.panelists([interview_id])[interview_id]
        if p.employee_id is None or not policy.is_panelist(p, panel):
            raise self._deny(p, f"interview:{interview_id}", "not_panelist")
        if row.status == "cancelled":
            raise Conflict("This interview was cancelled.", code="interview_cancelled")
        if set(ratings) != set(pl.FEEDBACK_CRITERIA) or any(
            not isinstance(v, int) or not 1 <= v <= 5 for v in ratings.values()
        ):
            raise InvalidInput(
                f"Rate each of {', '.join(pl.FEEDBACK_CRITERIA)} from 1 to 5.", field="ratings"
            )
        if recommendation not in pl.RECOMMENDATIONS:
            raise InvalidInput("Unknown recommendation.", field="recommendation")
        if len(notes) > MAX_NOTES:
            raise InvalidInput(f"Notes can have at most {MAX_NOTES} characters.", field="notes")
        if self._repo.feedback_of(interview_id, p.employee_id) is not None:
            raise Conflict("You already gave feedback for this interview.", code="feedback_exists")
        fb = TaInterviewFeedback(
            interview_id=interview_id,
            panelist_employee_id=p.employee_id,
            ratings=dict(ratings),
            recommendation=recommendation,
            notes=notes.strip(),
            submitted_at=self._now(),
        )
        if not self._repo.add_feedback(fb):
            raise Conflict("You already gave feedback for this interview.", code="feedback_exists")
        given = {f.panelist_employee_id for f in self._repo.feedback_for([interview_id])}
        if set(panel) <= given and row.status == "scheduled":
            row.status = "completed"
        self._record(p, "interview.feedback_submitted", f"interview:{interview_id}")
        return self._feedback_view(fb)

    def list_feedback(self, p: Principal, app_id: int) -> list[FeedbackView]:
        app = self._repo.application(app_id)
        if app is None:
            raise NotFound("Application not found.")
        req = self._repo.requisition(app.requisition_id)
        assert req is not None
        interviews = self._repo.interviews_of_application(app_id)
        panels = self._repo.panelists([i.id for i in interviews])
        on_panel = any(policy.is_panelist(p, ids) for ids in panels.values())
        if not policy.can_see_applicants(p, req.hiring_manager_employee_id) and not on_panel:
            raise self._miss(p, f"application:{app_id}", "out_of_scope")
        rows = self._repo.feedback_for([i.id for i in interviews])
        return [
            self._feedback_view(f)
            for f in rows
            if policy.can_read_feedback_of(
                p, req.hiring_manager_employee_id, f.panelist_employee_id
            )
        ]

    # Decision -----------------------------------------------------------------------------

    def decide(
        self,
        p: Principal,
        app_id: int,
        outcome: str,
        reason: str,
        start_date: date | None,
    ) -> ApplicationView:
        app, req = self._application_in_scope(p, app_id, for_update=True)
        if not policy.can_decide(p, req.hiring_manager_employee_id):
            raise self._deny(p, f"application:{app_id}", "not_decider")
        if outcome not in ("hire", "reject"):
            raise InvalidInput("The outcome is hire or reject.", field="outcome")
        text = self._reason(reason, 1000)
        if self._repo.decision(app_id) is not None:
            raise Conflict("A decision was already recorded.", code="already_decided")
        if app.stage != "offer":
            raise Conflict("A decision needs the offer stage.", code="not_at_offer")
        if not pl.accepts_moves(req.status):
            raise Conflict("This requisition is not open.", code="requisition_not_open")
        now = self._now()
        if outcome == "hire":
            # Lock the requisition, not only this application: two hires on different
            # applications would otherwise both see a free opening. The count is read
            # under the lock.
            self._repo.requisition(req.id, for_update=True)
            if not pl.accepts_moves(req.status):
                raise Conflict("This requisition is not open.", code="requisition_not_open")
            if self._repo.hire_count(req.id) >= req.headcount:
                raise Conflict(
                    "Every opening on this requisition is filled.", code="requisition_full"
                )
            if start_date is None:
                raise InvalidInput("Give the start date.", field="start_date")
            if start_date < now.date():
                raise InvalidInput("The start date cannot be in the past.", field="start_date")
        row = TaHireDecision(
            application_id=app_id,
            outcome=outcome,
            reason=text,
            start_date=start_date if outcome == "hire" else None,
            decided_by_user_id=p.user_id,
            decided_at=now,
        )
        if not self._repo.add_decision(row):
            raise Conflict("A decision was already recorded.", code="already_decided")
        target = "hired" if outcome == "hire" else "rejected"
        pl.check_transition(app.stage, target, via_decision=True)
        self._apply_stage(p, app, target, text)
        self._record(
            p, "hire.decided", f"application:{app_id}", outcome=outcome, requisition_id=req.id
        )
        if outcome == "hire" and start_date is not None:
            self._events.publish(
                EVENT_HIRED,
                recipients=[],
                title="Candidate hired",
                body="A hire decision was recorded.",
                link=f"/recruiting/applications/{app_id}",
                data={
                    "application_id": app_id,
                    "requisition_id": req.id,
                    "start_date": start_date.isoformat(),
                    "position_id": req.position_id,
                },
            )
            self._listener.on_hired(app_id, start_date)
            if self._repo.hire_count(req.id) >= req.headcount:
                req.status = "closed"
                req.closed_at = now
                self._record(
                    p,
                    "requisition.status_changed",
                    f"requisition:{req.id}",
                    **{"from": "open", "to": "closed", "reason": "filled"},
                )
        return self._application_view(p, app, req)


def _synonyms(skill: TaSkill) -> list[str]:
    return list(skill.keywords or DEFAULT_SYNONYMS.get(skill.key, []))
