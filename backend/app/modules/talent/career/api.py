"""Module 2 career and succession: HTTP API (presentation), under /api/v1/talent/career.

Each route checks the coarse permission with ``require(...)``. The service then applies
the resource rule (self, manager line, HR). Writes need the CSRF header. A denial is
committed before the 403 is returned, so the ``access.denied`` row survives.

Employees (``career:use`` only) reach paths, their own target, internal openings and their
own applications. Potential and succession routes need ``career:team`` or ``career:manage``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.career.repository import CareerRepository
from app.modules.talent.career.service import (
    CareerApplicationView,
    CareerCriticalOverview,
    CareerCriticalView,
    CareerMoveView,
    CareerNominationView,
    CareerOpeningView,
    CareerPathView,
    CareerPlanView,
    CareerPositionView,
    CareerReadinessView,
    CareerService,
    CareerSuggestionsView,
    CareerSyncResult,
    CareerTargetResult,
)
from app.modules.talent.support import AuditedDenial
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

router = APIRouter(prefix="/career", tags=["talent-career"])
CSRF = [Depends(csrf_protect)]
KEY = r"^[a-z0-9][a-z0-9_-]{1,39}$"
IDEMPOTENCY = Header(None, alias="Idempotency-Key", min_length=8, max_length=64)


def get_career(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> CareerService:
    return CareerService(
        CareerRepository(db),
        c.ports.core_hr(db),
        c.ports.org(db),
        c.ports.workforce_facts(db),
        c.ports.skills(db),
        c.ports.performance_facts(db),
        c.ports.learning_facts(db),
        AccountDirectory(db),
        audit,
        EventPublisher(db, c.clock),
        c.clock,
        meta,
    )


def _committing[T](db: Session, fn: Callable[[], T]) -> T:
    """Run a service call. Keep the ``access.denied`` row when the call is refused."""
    try:
        return fn()
    except AuditedDenial:
        db.commit()
        raise


# --- Request bodies ---------------------------------------------------------------------


class CareerStepSkillIn(BaseModel):
    skill_key: str = Field(min_length=1, max_length=40)
    required_level: int = Field(ge=1, le=5)
    weight: int = Field(1, ge=1, le=5)


class CareerStepIn(BaseModel):
    id: int | None = Field(None, ge=1, description="Give it to keep an existing step.")
    title: str = Field(min_length=2, max_length=120)
    summary: str = Field("", max_length=500)
    skills: list[CareerStepSkillIn] = Field(default_factory=list, max_length=12)


class CareerPathIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field("", max_length=1000)
    active: bool = True
    steps: list[CareerStepIn] = Field(min_length=1, max_length=10)


class CareerPathCreateIn(CareerPathIn):
    key: str = Field(pattern=KEY)


class CareerTargetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a target is always your own

    step_id: int = Field(ge=1)


class CareerApplyIn(BaseModel):
    note: str = Field("", max_length=1000)


class CareerNominateIn(BaseModel):
    employee_id: int = Field(ge=1)
    reason: str = Field(min_length=10, max_length=500)


class CareerDecideIn(BaseModel):
    decision: Literal["confirmed", "declined"]
    note: str = Field(min_length=10, max_length=500)


class CareerCriticalIn(BaseModel):
    reason: str = Field(min_length=10, max_length=300)


class CareerPlanIn(BaseModel):
    incumbent_employee_id: int | None = Field(None, ge=1)
    target_step_id: int | None = Field(None, ge=1)
    risk_of_loss: Literal["low", "medium", "high"] = "medium"


class CareerPlanCreateIn(CareerPlanIn):
    position_id: int = Field(ge=1)


class CareerSuccessorIn(BaseModel):
    employee_id: int = Field(ge=1)
    readiness: Literal["ready_now", "one_to_two_years", "later"] | None = Field(
        None, description="Left out: the readiness score for the target step decides."
    )
    note: str = Field("", max_length=300)


class CareerSuccessorsIn(BaseModel):
    successors: list[CareerSuccessorIn] = Field(max_length=5)


# --- Career paths -------------------------------------------------------------------------


@router.get("/paths", response_model=list[CareerPathView])
def list_paths(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
) -> list[CareerPathView]:
    return svc.list_paths(p)


@router.get("/paths/{key}", response_model=CareerPathView)
def get_path(
    key: str = Path(pattern=KEY),
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
) -> CareerPathView:
    return svc.get_path(p, key)


@router.post("/paths", response_model=CareerPathView, status_code=201, dependencies=CSRF)
def create_path(
    body: CareerPathCreateIn,
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerPathView:
    return svc.save_path(
        p,
        body.key,
        name=body.name,
        description=body.description,
        active=body.active,
        steps=[s.model_dump() for s in body.steps],
        create=True,
    )


@router.put("/paths/{key}", response_model=CareerPathView, dependencies=CSRF)
def update_path(
    body: CareerPathIn,
    key: str = Path(pattern=KEY),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerPathView:
    return svc.save_path(
        p,
        key,
        name=body.name,
        description=body.description,
        active=body.active,
        steps=[s.model_dump() for s in body.steps],
        create=False,
    )


# --- My target, readiness and applications -------------------------------------------------


@router.get("/me/target", response_model=CareerTargetResult)
def my_target(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerTargetResult:
    return _committing(db, lambda: svc.my_target(p))


@router.put("/me/target", response_model=CareerTargetResult, dependencies=CSRF)
def set_target(
    body: CareerTargetIn,
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerTargetResult:
    return _committing(db, lambda: svc.set_target(p, body.step_id))


@router.delete("/me/target", response_model=CareerTargetResult, dependencies=CSRF)
def clear_target(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerTargetResult:
    return _committing(db, lambda: svc.clear_target(p))


@router.get("/me/readiness", response_model=CareerReadinessView)
def my_readiness(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerReadinessView:
    return _committing(db, lambda: svc.my_readiness(p))


@router.get("/me/applications", response_model=list[CareerApplicationView])
def my_applications(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> list[CareerApplicationView]:
    return _committing(db, lambda: svc.my_applications(p))


# --- Internal openings ----------------------------------------------------------------------


@router.get("/openings", response_model=list[CareerOpeningView])
def list_openings(
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
) -> list[CareerOpeningView]:
    return svc.list_openings(p)


@router.post(
    "/openings/{req_id}/apply",
    response_model=CareerApplicationView,
    status_code=201,
    dependencies=CSRF,
)
def apply(
    body: CareerApplyIn,
    response: Response,
    req_id: int = Path(ge=1),
    idempotency_key: str | None = IDEMPOTENCY,
    p: Principal = Depends(require(Permission.CAREER_USE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerApplicationView:
    view, created = _committing(db, lambda: svc.apply(p, req_id, body.note, idempotency_key))
    if not created:
        response.status_code = 200
    return view


@router.post("/internal/sync", response_model=CareerSyncResult, dependencies=CSRF)
def sync_internal(
    _: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerSyncResult:
    return svc.scan()


@router.get("/internal/moves", response_model=list[CareerMoveView])
def list_moves(
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> list[CareerMoveView]:
    return svc.list_moves(p)


@router.post(
    "/internal/moves/{app_id}/apply",
    response_model=CareerMoveView,
    status_code=201,
    dependencies=CSRF,
)
def apply_move(
    response: Response,
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
    c: Container = Depends(get_container),
    db: Session = DB,
) -> CareerMoveView:
    """Apply an internal hire to the Module 1 employee record. A repeat returns 200."""
    view, created = _committing(db, lambda: svc.apply_move(p, app_id, c.ports.job_moves(db)))
    if not created:
        response.status_code = 200
    return view


# --- High potential --------------------------------------------------------------------------


@router.get("/potential/suggestions", response_model=CareerSuggestionsView)
def suggestions(
    only_suggested: bool = True,
    department_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.CAREER_TEAM)),
    svc: CareerService = Depends(get_career),
) -> CareerSuggestionsView:
    return svc.suggestions(p, only_suggested=only_suggested, department_id=department_id)


@router.get("/potential/nominations", response_model=list[CareerNominationView])
def list_nominations(
    status: Literal["nominated", "confirmed", "declined", "withdrawn"] | None = None,
    p: Principal = Depends(require(Permission.CAREER_TEAM)),
    svc: CareerService = Depends(get_career),
) -> list[CareerNominationView]:
    return svc.list_nominations(p, status=status)


@router.post(
    "/potential/nominations",
    response_model=CareerNominationView,
    status_code=201,
    dependencies=CSRF,
)
def nominate(
    body: CareerNominateIn,
    p: Principal = Depends(require(Permission.CAREER_TEAM)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerNominationView:
    return _committing(db, lambda: svc.nominate(p, body.employee_id, body.reason))


@router.post(
    "/potential/nominations/{nomination_id}/decide",
    response_model=CareerNominationView,
    dependencies=CSRF,
)
def decide(
    body: CareerDecideIn,
    nomination_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerNominationView:
    return _committing(db, lambda: svc.decide(p, nomination_id, body.decision, body.note))


@router.post(
    "/potential/nominations/{nomination_id}/withdraw",
    response_model=CareerNominationView,
    dependencies=CSRF,
)
def withdraw(
    nomination_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_TEAM)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerNominationView:
    return _committing(db, lambda: svc.withdraw(p, nomination_id))


# --- Critical positions and succession (HR only) -----------------------------------------------


@router.get("/succession/positions", response_model=list[CareerPositionView])
def list_positions(
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> list[CareerPositionView]:
    return svc.positions(p)


@router.get("/succession/critical", response_model=CareerCriticalOverview)
def critical_overview(
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerCriticalOverview:
    return svc.critical_overview(p)


@router.put(
    "/succession/critical/{position_id}", response_model=CareerCriticalView, dependencies=CSRF
)
def mark_critical(
    body: CareerCriticalIn,
    position_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerCriticalView:
    return svc.mark_critical(p, position_id, body.reason)


@router.delete("/succession/critical/{position_id}", status_code=204, dependencies=CSRF)
def unmark_critical(
    position_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> Response:
    svc.unmark_critical(p, position_id)
    return Response(status_code=204)


@router.get("/succession/plans", response_model=list[CareerPlanView])
def list_plans(
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> list[CareerPlanView]:
    return svc.list_plans(p)


@router.post("/succession/plans", response_model=CareerPlanView, status_code=201, dependencies=CSRF)
def create_plan(
    body: CareerPlanCreateIn,
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerPlanView:
    return svc.create_plan(
        p,
        position_id=body.position_id,
        incumbent_employee_id=body.incumbent_employee_id,
        target_step_id=body.target_step_id,
        risk_of_loss=body.risk_of_loss,
    )


@router.get("/succession/plans/{plan_id}", response_model=CareerPlanView)
def get_plan(
    plan_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerPlanView:
    return svc.get_plan(p, plan_id)


@router.put("/succession/plans/{plan_id}", response_model=CareerPlanView, dependencies=CSRF)
def update_plan(
    body: CareerPlanIn,
    plan_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
) -> CareerPlanView:
    return svc.update_plan(
        p,
        plan_id,
        incumbent_employee_id=body.incumbent_employee_id,
        target_step_id=body.target_step_id,
        risk_of_loss=body.risk_of_loss,
    )


@router.put(
    "/succession/plans/{plan_id}/successors", response_model=CareerPlanView, dependencies=CSRF
)
def set_successors(
    body: CareerSuccessorsIn,
    plan_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.CAREER_MANAGE)),
    svc: CareerService = Depends(get_career),
    db: Session = DB,
) -> CareerPlanView:
    return _committing(
        db, lambda: svc.set_successors(p, plan_id, [s.model_dump() for s in body.successors])
    )
