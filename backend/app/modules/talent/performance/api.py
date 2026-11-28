"""Module 2 performance and goals: HTTP API (presentation). Routes sit under /api/v1/talent.

Each route checks the coarse permission with ``require(...)``. The service then applies the
resource rule (self, manager chain, HR) and writes the audit events. Writes need the CSRF
header. A denial is committed before the 403 is returned, so its audit row survives.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.performance.feedback_service import (
    FeedbackService,
    NotePage,
    NoteView,
    PendingRequestView,
    SentRequestView,
    Summary360View,
)
from app.modules.talent.performance.repository import PerformanceRepository
from app.modules.talent.performance.service import (
    CycleView,
    EmployeeReviewView,
    GoalDetailView,
    GoalTreeView,
    GoalView,
    MyReviewView,
    OverviewPage,
    PerformanceService,
    TeamReviewsView,
)
from app.modules.talent.support import committing_denials
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.deps import (
    DB,
    csrf_protect,
    get_audit,
    get_container,
    request_meta,
    require,
)
from app.platform.identity.permissions import Permission, Principal
from app.platform.notifications.service import EventPublisher

router = APIRouter(prefix="/performance", tags=["talent-performance"])
CSRF = [Depends(csrf_protect)]

USE = Permission.PERFORMANCE_USE
TEAM = Permission.PERFORMANCE_REVIEW_TEAM
MANAGE = Permission.PERFORMANCE_MANAGE


def _parts(db: Session, audit: AuditService, c: Container, meta: RequestMeta) -> tuple[object, ...]:
    return (
        PerformanceRepository(db),
        c.ports.core_hr(db),
        c.ports.org(db),
        AccountDirectory(db),
        EventPublisher(db, c.clock),
        audit,
        c.clock,
        meta,
    )


def get_performance(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> PerformanceService:
    return PerformanceService(*_parts(db, audit, c, meta))  # type: ignore[arg-type]


def get_feedback(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> FeedbackService:
    return FeedbackService(*_parts(db, audit, c, meta))  # type: ignore[arg-type]


# --- Request bodies ---------------------------------------------------------------------

GoalKind = Literal["objective", "key_result", "kpi"]
OwnerKind = Literal["company", "department", "person"]
Ratings = dict[str, int]


class CycleIn(BaseModel):
    name: str = Field(max_length=80)
    period_start: date
    period_end: date
    self_due: date
    manager_due: date


class CycleStatusIn(BaseModel):
    status: Literal[
        "draft", "goal_setting", "self_review", "manager_review", "calibration", "released"
    ]


class GoalIn(BaseModel):
    cycle_id: int = Field(ge=1)
    kind: GoalKind
    owner_kind: OwnerKind = "person"
    owner_employee_id: int | None = Field(None, ge=1)
    owner_department_id: int | None = Field(None, ge=1)
    parent_goal_id: int | None = Field(None, ge=1)
    title: str = Field(max_length=120)
    description: str | None = Field(None, max_length=500)
    unit: str | None = Field(None, max_length=16)
    baseline: float | None = Field(None, allow_inf_nan=False)
    target: float | None = Field(None, allow_inf_nan=False)
    weight: float = Field(1.0, gt=0, le=100, allow_inf_nan=False)
    due_on: date | None = None


class GoalPatch(BaseModel):
    title: str | None = Field(None, max_length=120)
    description: str | None = Field(None, max_length=500)
    unit: str | None = Field(None, max_length=16)
    baseline: float | None = Field(None, allow_inf_nan=False)
    target: float | None = Field(None, allow_inf_nan=False)
    weight: float | None = Field(None, gt=0, le=100, allow_inf_nan=False)
    status: Literal["active", "done", "dropped"] | None = None
    due_on: date | None = None
    parent_goal_id: int | None = Field(None, ge=1)


class CheckinIn(BaseModel):
    value: float = Field(allow_inf_nan=False)
    note: str | None = Field(None, max_length=500)


class ReviewWriteIn(BaseModel):
    ratings: Ratings = Field(default_factory=dict, max_length=10)
    overall: int | None = None
    comments: str | None = Field(None, max_length=4000)
    submit: bool = False


class CalibrationIn(BaseModel):
    overall: int = Field(ge=1, le=5)
    note: str = Field(max_length=500)


class FeedbackRequestIn(BaseModel):
    cycle_id: int = Field(ge=1)
    subject_employee_id: int | None = Field(None, ge=1)
    provider_employee_ids: list[int] = Field(max_length=50)
    due_on: date | None = None


class FeedbackRequestOut(BaseModel):
    created: int


class AnswerIn(BaseModel):
    ratings: Ratings = Field(max_length=10)
    comments: str | None = Field(None, max_length=1000)


class NoteIn(BaseModel):
    to_employee_id: int = Field(ge=1)
    text: str = Field(max_length=1000)
    visibility: Literal["private", "shared"] = "private"
    kind: Literal["note", "recognition"] = "note"


# --- Cycles ---------------------------------------------------------------------------


@router.get("/cycles", response_model=list[CycleView])
def list_cycles(
    p: Principal = Depends(require(USE)), svc: PerformanceService = Depends(get_performance)
) -> list[CycleView]:
    return svc.list_cycles(p)


@router.post("/cycles", response_model=CycleView, status_code=201, dependencies=CSRF)
def create_cycle(
    body: CycleIn,
    p: Principal = Depends(require(MANAGE)),
    svc: PerformanceService = Depends(get_performance),
) -> CycleView:
    return svc.create_cycle(
        p, body.name, body.period_start, body.period_end, body.self_due, body.manager_due
    )


@router.post("/cycles/{cycle_id}/status", response_model=CycleView, dependencies=CSRF)
def set_cycle_status(
    body: CycleStatusIn,
    cycle_id: int = Path(ge=1),
    p: Principal = Depends(require(MANAGE)),
    svc: PerformanceService = Depends(get_performance),
) -> CycleView:
    return svc.set_status(p, cycle_id, body.status)


# --- Goals ----------------------------------------------------------------------------


@router.get("/goals/tree", response_model=GoalTreeView)
def goal_tree(
    cycle_id: int = Query(ge=1),
    employee_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> GoalTreeView:
    return committing_denials(db, lambda: svc.tree(p, cycle_id, employee_id))


@router.post("/goals", response_model=GoalView, status_code=201, dependencies=CSRF)
def create_goal(
    body: GoalIn,
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> GoalView:
    return committing_denials(
        db,
        lambda: svc.create_goal(
            p,
            cycle_id=body.cycle_id,
            kind=body.kind,
            owner_kind=body.owner_kind,
            owner_employee_id=body.owner_employee_id,
            owner_department_id=body.owner_department_id,
            parent_goal_id=body.parent_goal_id,
            title=body.title,
            description=body.description,
            unit=body.unit,
            baseline=body.baseline,
            target=body.target,
            weight=body.weight,
            due_on=body.due_on,
        ),
    )


@router.get("/goals/{goal_id}", response_model=GoalDetailView)
def goal_detail(
    goal_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> GoalDetailView:
    return committing_denials(db, lambda: svc.goal_detail(p, goal_id))


@router.patch("/goals/{goal_id}", response_model=GoalView, dependencies=CSRF)
def update_goal(
    body: GoalPatch,
    goal_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> GoalView:
    changes = body.model_dump(exclude_unset=True)
    return committing_denials(db, lambda: svc.update_goal(p, goal_id, changes))


@router.post(
    "/goals/{goal_id}/checkins", response_model=GoalView, status_code=201, dependencies=CSRF
)
def check_in(
    body: CheckinIn,
    goal_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> GoalView:
    return committing_denials(db, lambda: svc.check_in(p, goal_id, body.value, body.note))


# --- Reviews --------------------------------------------------------------------------


@router.get("/reviews/{cycle_id}/self", response_model=MyReviewView)
def my_review(
    cycle_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
) -> MyReviewView:
    return svc.my_review(p, cycle_id)


@router.put("/reviews/{cycle_id}/self", response_model=MyReviewView, dependencies=CSRF)
def save_self_review(
    body: ReviewWriteIn,
    cycle_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
) -> MyReviewView:
    return svc.save_self_review(p, cycle_id, body.ratings, body.overall, body.comments, body.submit)


@router.get("/reviews/{cycle_id}/team", response_model=TeamReviewsView)
def team_reviews(
    cycle_id: int = Path(ge=1),
    p: Principal = Depends(require(TEAM)),
    svc: PerformanceService = Depends(get_performance),
) -> TeamReviewsView:
    return svc.team(p, cycle_id)


@router.get("/reviews/{cycle_id}/all", response_model=OverviewPage)
def review_overview(
    cycle_id: int = Path(ge=1),
    department_id: int | None = Query(None, ge=1),
    q: str | None = Query(None, max_length=80),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(MANAGE)),
    svc: PerformanceService = Depends(get_performance),
) -> OverviewPage:
    return svc.overview(p, cycle_id, department_id, q, limit, offset)


@router.put(
    "/reviews/{cycle_id}/employees/{employee_id}",
    response_model=EmployeeReviewView,
    dependencies=CSRF,
)
def save_manager_review(
    body: ReviewWriteIn,
    cycle_id: int = Path(ge=1),
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(TEAM)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> EmployeeReviewView:
    return committing_denials(
        db,
        lambda: svc.save_manager_review(
            p, cycle_id, employee_id, body.ratings, body.overall, body.comments, body.submit
        ),
    )


@router.get("/reviews/{cycle_id}/employees/{employee_id}", response_model=EmployeeReviewView)
def employee_review(
    cycle_id: int = Path(ge=1),
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> EmployeeReviewView:
    return committing_denials(db, lambda: svc.employee_review(p, cycle_id, employee_id))


@router.post(
    "/reviews/{cycle_id}/employees/{employee_id}/calibrate",
    response_model=EmployeeReviewView,
    dependencies=CSRF,
)
def calibrate(
    body: CalibrationIn,
    cycle_id: int = Path(ge=1),
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(MANAGE)),
    svc: PerformanceService = Depends(get_performance),
    db: Session = DB,
) -> EmployeeReviewView:
    return committing_denials(
        db, lambda: svc.calibrate(p, cycle_id, employee_id, body.overall, body.note)
    )


# --- 360 feedback ---------------------------------------------------------------------


@router.post(
    "/feedback/requests", response_model=FeedbackRequestOut, status_code=201, dependencies=CSRF
)
def request_feedback(
    body: FeedbackRequestIn,
    p: Principal = Depends(require(USE)),
    svc: FeedbackService = Depends(get_feedback),
    db: Session = DB,
) -> FeedbackRequestOut:
    n = committing_denials(
        db,
        lambda: svc.request_feedback(
            p, body.cycle_id, body.subject_employee_id, body.provider_employee_ids, body.due_on
        ),
    )
    return FeedbackRequestOut(created=n)


@router.get("/feedback/requests/mine", response_model=list[PendingRequestView])
def requests_to_answer(
    p: Principal = Depends(require(USE)), svc: FeedbackService = Depends(get_feedback)
) -> list[PendingRequestView]:
    return svc.pending_for_me(p)


@router.get("/feedback/requests/sent", response_model=list[SentRequestView])
def requests_sent(
    p: Principal = Depends(require(USE)), svc: FeedbackService = Depends(get_feedback)
) -> list[SentRequestView]:
    return svc.sent_by_me(p)


@router.post("/feedback/requests/{request_id}/respond", status_code=204, dependencies=CSRF)
def respond(
    body: AnswerIn,
    request_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: FeedbackService = Depends(get_feedback),
    db: Session = DB,
) -> Response:
    committing_denials(db, lambda: svc.respond(p, request_id, body.ratings, body.comments))
    return Response(status_code=204)


@router.get("/feedback/360/{cycle_id}/{employee_id}", response_model=Summary360View)
def summary_360(
    cycle_id: int = Path(ge=1),
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(USE)),
    svc: FeedbackService = Depends(get_feedback),
    db: Session = DB,
) -> Summary360View:
    return committing_denials(db, lambda: svc.summary(p, cycle_id, employee_id))


@router.post("/feedback/notes", response_model=NoteView, status_code=201, dependencies=CSRF)
def create_note(
    body: NoteIn,
    p: Principal = Depends(require(USE)),
    svc: FeedbackService = Depends(get_feedback),
) -> NoteView:
    return svc.create_note(p, body.to_employee_id, body.text, body.visibility, body.kind)


@router.get("/feedback/notes", response_model=NotePage)
def list_notes(
    box: Literal["received", "sent", "team", "shared"] = "received",
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(USE)),
    svc: FeedbackService = Depends(get_feedback),
) -> NotePage:
    return svc.notes(p, box, limit, offset)
