"""Module 2 learning and development: HTTP API (presentation), under /api/v1/talent/learning.

Each route checks the coarse permission with ``require(...)``. The service then applies
the resource rule (self, manager line, HR). Writes need the CSRF header. A denial is
committed before the 403 (or 404) is returned, so the ``access.denied`` row survives.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.learning.repository import LearningRepository
from app.modules.talent.learning.service import (
    AssessmentResult,
    AssessmentView,
    AuditedHidden,
    CertificationView,
    CertTypeView,
    CourseView,
    EmployeeSkillView,
    EnrolmentView,
    EnrolResult,
    GapsView,
    LearningService,
    ProgramView,
    RecommendationsView,
    SkillView,
    StepView,
    TeamView,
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

router = APIRouter(prefix="/learning", tags=["talent-learning"])
CSRF = [Depends(csrf_protect)]
KEY = r"^[a-z0-9][a-z0-9_-]{1,39}$"
EID = Path(ge=1)


def get_learning(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> LearningService:
    return LearningService(
        LearningRepository(db),
        c.ports.core_hr(db),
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
    except (AuditedDenial, AuditedHidden):
        db.commit()
        raise


# --- Request bodies ---------------------------------------------------------------------


class CourseIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    skill_key: str = Field(min_length=1, max_length=40)
    target_level: int = Field(ge=1, le=5)
    hours: int = Field(ge=1, le=400)
    active: bool = True
    provider: str | None = Field(None, max_length=80)
    delivery: Literal["online", "classroom", "blended", "self_paced"] | None = None
    capacity: int | None = Field(None, ge=1, le=1000)


class CourseCreateIn(CourseIn):
    key: str = Field(pattern=KEY)


class ProgramIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field("", max_length=1000)
    active: bool = True
    course_keys: list[str] = Field(default_factory=list, max_length=20)


class ProgramCreateIn(ProgramIn):
    key: str = Field(pattern=KEY)


class EnrolIn(BaseModel):
    employee_id: int | None = Field(None, ge=1, description="Defaults to the caller.")
    course_key: str | None = Field(None, max_length=40)
    program_key: str | None = Field(None, max_length=40)

    @model_validator(mode="after")
    def _one_target(self) -> EnrolIn:
        if (self.course_key is None) == (self.program_key is None):
            raise ValueError("give either course_key or program_key")
        return self


class CompleteIn(BaseModel):
    outcome: Literal["pass", "fail"]


class AssessmentIn(BaseModel):
    employee_id: int | None = Field(None, ge=1, description="Defaults to the caller.")
    skill_key: str = Field(min_length=1, max_length=40)
    level: int = Field(ge=1, le=5)
    source: Literal["self", "manager"]
    note: str | None = Field(None, max_length=500)


class CertTypeIn(BaseModel):
    key: str = Field(pattern=KEY)
    name: str = Field(min_length=2, max_length=120)
    skill_key: str | None = Field(None, max_length=40)
    grants_level: int | None = Field(None, ge=1, le=5)
    validity_months: int | None = Field(None, ge=1, le=120)


class CertificationIn(BaseModel):
    employee_id: int = Field(ge=1)
    type_key: str = Field(min_length=1, max_length=40)
    issued_on: date
    expires_on: date | None = None
    evidence_ref: str | None = Field(None, max_length=200)


# --- Catalogue ---------------------------------------------------------------------------


@router.get("/skills", response_model=list[SkillView])
def list_skills(
    _: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
) -> list[SkillView]:
    return svc.skills()


@router.get("/steps", response_model=list[StepView])
def list_steps(
    _: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
) -> list[StepView]:
    return svc.steps()


@router.get("/courses", response_model=list[CourseView])
def list_courses(
    q: str | None = Query(None, max_length=80),
    skill_key: str | None = Query(None, max_length=40),
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
) -> list[CourseView]:
    return svc.list_courses(p, query=q, skill_key=skill_key)


@router.post("/courses", response_model=CourseView, status_code=201, dependencies=CSRF)
def create_course(
    body: CourseCreateIn,
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> CourseView:
    return svc.save_course(p, body.key, body.model_dump(exclude={"key"}), create=True)


@router.put("/courses/{key}", response_model=CourseView, dependencies=CSRF)
def update_course(
    body: CourseIn,
    key: str = Path(pattern=KEY),
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> CourseView:
    return svc.save_course(p, key, body.model_dump(), create=False)


@router.get("/programs", response_model=list[ProgramView])
def list_programs(
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
) -> list[ProgramView]:
    return svc.list_programs(p)


@router.post("/programs", response_model=ProgramView, status_code=201, dependencies=CSRF)
def create_program(
    body: ProgramCreateIn,
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> ProgramView:
    return svc.save_program(
        p,
        body.key,
        title=body.title,
        description=body.description,
        active=body.active,
        course_keys=body.course_keys,
        create=True,
    )


@router.put("/programs/{key}", response_model=ProgramView, dependencies=CSRF)
def update_program(
    body: ProgramIn,
    key: str = Path(pattern=KEY),
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> ProgramView:
    return svc.save_program(
        p,
        key,
        title=body.title,
        description=body.description,
        active=body.active,
        course_keys=body.course_keys,
        create=False,
    )


# --- Enrolments --------------------------------------------------------------------------


@router.post("/enrolments", response_model=EnrolResult, status_code=201, dependencies=CSRF)
def enrol(
    body: EnrolIn,
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> EnrolResult:
    return _committing(
        db,
        lambda: svc.enrol(
            p,
            employee_id=body.employee_id,
            course_key=body.course_key,
            program_key=body.program_key,
        ),
    )


@router.get("/enrolments", response_model=list[EnrolmentView])
def list_enrolments(
    employee_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> list[EnrolmentView]:
    return _committing(db, lambda: svc.list_enrolments(p, employee_id))


@router.post("/enrolments/{enrolment_id}/complete", response_model=EnrolmentView, dependencies=CSRF)
def complete_enrolment(
    body: CompleteIn,
    enrolment_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.LEARNING_TEAM)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> EnrolmentView:
    return _committing(db, lambda: svc.complete(p, enrolment_id, body.outcome))


@router.post("/enrolments/{enrolment_id}/withdraw", response_model=EnrolmentView, dependencies=CSRF)
def withdraw_enrolment(
    enrolment_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> EnrolmentView:
    return _committing(db, lambda: svc.withdraw(p, enrolment_id))


# --- Assessments, skills, gaps, suggestions ------------------------------------------------


@router.post("/assessments", response_model=AssessmentResult, status_code=201, dependencies=CSRF)
def assess(
    body: AssessmentIn,
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> AssessmentResult:
    return _committing(
        db,
        lambda: svc.assess(
            p,
            employee_id=body.employee_id,
            skill_key=body.skill_key,
            level=body.level,
            source=body.source,
            note=body.note,
        ),
    )


@router.get("/employees/{employee_id}/skills", response_model=list[EmployeeSkillView])
def employee_skills(
    employee_id: int = EID,
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> list[EmployeeSkillView]:
    return _committing(db, lambda: svc.employee_skills(p, employee_id))


@router.get("/employees/{employee_id}/assessments", response_model=list[AssessmentView])
def employee_assessments(
    employee_id: int = EID,
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> list[AssessmentView]:
    return _committing(db, lambda: svc.assessment_history(p, employee_id))


@router.get("/employees/{employee_id}/gaps", response_model=GapsView)
def employee_gaps(
    employee_id: int = EID,
    step_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> GapsView:
    return _committing(db, lambda: svc.gaps(p, employee_id, step_id))


@router.get("/employees/{employee_id}/recommendations", response_model=RecommendationsView)
def employee_recommendations(
    employee_id: int = EID,
    step_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> RecommendationsView:
    return _committing(db, lambda: svc.recommendations(p, employee_id, step_id))


@router.get("/team", response_model=TeamView)
def team(
    p: Principal = Depends(require(Permission.LEARNING_TEAM)),
    svc: LearningService = Depends(get_learning),
) -> TeamView:
    return svc.team(p)


# --- Certifications ----------------------------------------------------------------------


@router.get("/certification-types", response_model=list[CertTypeView])
def list_cert_types(
    _: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
) -> list[CertTypeView]:
    return svc.cert_types()


@router.post(
    "/certification-types", response_model=CertTypeView, status_code=201, dependencies=CSRF
)
def create_cert_type(
    body: CertTypeIn,
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> CertTypeView:
    return svc.save_cert_type(
        p,
        body.key,
        name=body.name,
        skill_key=body.skill_key,
        grants_level=body.grants_level,
        validity_months=body.validity_months,
    )


@router.get("/certifications", response_model=list[CertificationView])
def list_certifications(
    employee_id: int | None = Query(None, ge=1),
    scope: Literal["me", "team", "all"] = "me",
    status: Literal["valid", "expiring", "expired", "revoked"] | None = None,
    p: Principal = Depends(require(Permission.LEARNING_USE)),
    svc: LearningService = Depends(get_learning),
    db: Session = DB,
) -> list[CertificationView]:
    return _committing(
        db,
        lambda: svc.list_certifications(p, employee_id=employee_id, scope=scope, status=status),
    )


@router.post(
    "/certifications", response_model=CertificationView, status_code=201, dependencies=CSRF
)
def record_certification(
    body: CertificationIn,
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> CertificationView:
    return svc.record_certification(
        p,
        employee_id=body.employee_id,
        type_key=body.type_key,
        issued_on=body.issued_on,
        expires_on=body.expires_on,
        evidence_ref=body.evidence_ref,
    )


@router.post(
    "/certifications/{cert_id}/revoke", response_model=CertificationView, dependencies=CSRF
)
def revoke_certification(
    cert_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.LEARNING_MANAGE)),
    svc: LearningService = Depends(get_learning),
) -> CertificationView:
    return svc.revoke_certification(p, cert_id)
