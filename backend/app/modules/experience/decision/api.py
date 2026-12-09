"""Decision support HTTP API (FR-DECISION-001…008)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.experience.decision.deps import get_staffing
from app.modules.experience.decision.service import (
    AnalysisView,
    DecisionService,
    RecommendationView,
    StaffingDecisionService,
    StaffingRecommendationView,
)
from app.modules.experience.deps import get_decision
from app.modules.experience.support import committing_denials
from app.platform.identity.deps import DB, csrf_protect, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/decision", tags=["decision support"])


class SkillOut(BaseModel):
    key: str
    name: str


class RoleSkill(BaseModel):
    skill_key: str = Field(max_length=40)
    level: int = Field(ge=1, le=5)
    weight: int = Field(ge=1, le=5)


class RoleOut(BaseModel):
    key: str
    title: str
    description: str
    skills: list[RoleSkill]
    updated_at: datetime


class RoleIn(BaseModel):
    """Job requirements only: the schema has no field for personal attributes."""

    key: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=2, max_length=120)
    description: str = Field("", max_length=300)
    skills: list[RoleSkill] = Field(min_length=1, max_length=12)


class ContributionOut(BaseModel):
    skill_key: str
    skill_name: str
    required: int
    actual: int
    weight: int
    max_points: float
    points: float
    gap: int


class CourseOut(BaseModel):
    course_key: str
    title: str
    hours: int
    target_level: int
    skill_key: str
    skill_name: str
    gap: int


class AnalysisOut(BaseModel):
    employee_id: int
    employee_name: str
    job_title: str
    role_key: str
    role_title: str
    score: float
    breakdown: list[ContributionOut]
    courses: list[CourseOut]
    explanation: str


class RecommendationOut(BaseModel):
    id: int
    kind: str
    status: str
    analysis: AnalysisOut
    created_by: str
    created_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


class ProposeIn(BaseModel):
    employee_id: int = Field(ge=1)
    role_key: str = Field(max_length=40)
    kind: Literal["role_match", "development"]


class ReviewIn(BaseModel):
    decision: Literal["accept", "dismiss"]
    note: str | None = Field(None, max_length=500)


class MySkillOut(BaseModel):
    skill_key: str
    skill_name: str
    level: int


def _analysis(a: AnalysisView) -> AnalysisOut:
    return AnalysisOut(**a.__dict__)


def _rec(r: RecommendationView) -> RecommendationOut:
    return RecommendationOut(**{**r.__dict__, "analysis": _analysis(r.analysis)})


@router.get("/skills", response_model=list[SkillOut])
def skills(
    _: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: DecisionService = Depends(get_decision),
) -> list[SkillOut]:
    return [
        SkillOut(key=k, name=v) for k, v in sorted(svc.skill_names().items(), key=lambda x: x[1])
    ]


@router.get("/roles", response_model=list[RoleOut])
def roles(
    _: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: DecisionService = Depends(get_decision),
) -> list[RoleOut]:
    return [RoleOut(**r.__dict__) for r in svc.roles()]


@router.put("/roles", response_model=RoleOut, dependencies=[Depends(csrf_protect)])
def save_role(
    body: RoleIn,
    p: Principal = Depends(require(Permission.TALENT_CONFIGURE)),
    svc: DecisionService = Depends(get_decision),
) -> RoleOut:
    v = svc.save_role(
        p,
        key=body.key,
        title=body.title,
        description=body.description,
        skills=[s.model_dump() for s in body.skills],
    )
    return RoleOut(**v.__dict__)


@router.get("/me/skills", response_model=list[MySkillOut])
def my_skills(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: DecisionService = Depends(get_decision),
) -> list[MySkillOut]:
    return [MySkillOut(**s) for s in svc.my_profile(p)]


@router.get("/me/analysis", response_model=AnalysisOut)
def my_analysis(
    role_key: str = Query(max_length=40),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: DecisionService = Depends(get_decision),
) -> AnalysisOut:
    return _analysis(svc.self_analysis(p, role_key))


@router.get("/employees/{employee_id}/analysis", response_model=AnalysisOut)
def analysis(
    employee_id: int = Path(ge=1),
    role_key: str = Query(max_length=40),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: DecisionService = Depends(get_decision),
    db: Session = DB,
) -> AnalysisOut:
    return _analysis(committing_denials(db, lambda: svc.analyse(p, employee_id, role_key)))


@router.get("/roles/{role_key}/matches", response_model=list[AnalysisOut])
def matches(
    role_key: str = Path(max_length=40),
    department_id: int | None = None,
    limit: int = Query(10, ge=1, le=50),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: DecisionService = Depends(get_decision),
) -> list[AnalysisOut]:
    return [_analysis(a) for a in svc.match(p, role_key, department_id=department_id, limit=limit)]


@router.get("/recommendations", response_model=list[RecommendationOut])
def recommendations(
    status: Literal["proposed", "accepted", "dismissed"] | None = None,
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: DecisionService = Depends(get_decision),
) -> list[RecommendationOut]:
    return [_rec(r) for r in svc.recommendations(p, status)]


@router.post(
    "/recommendations",
    response_model=RecommendationOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def propose(
    body: ProposeIn,
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: DecisionService = Depends(get_decision),
    db: Session = DB,
) -> RecommendationOut:
    return _rec(
        committing_denials(db, lambda: svc.propose(p, body.employee_id, body.role_key, body.kind))
    )


@router.post(
    "/recommendations/{rec_id}/review",
    response_model=RecommendationOut,
    dependencies=[Depends(csrf_protect)],
)
def review(
    body: ReviewIn,
    rec_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: DecisionService = Depends(get_decision),
    db: Session = DB,
) -> RecommendationOut:
    return _rec(committing_denials(db, lambda: svc.review(p, rec_id, body.decision, body.note)))


# --- Recruitment and workforce allocation (FR-DECISION-007/008) ------------------------------
# Separate paths keep the employee-centred ``RecommendationOut`` contract unchanged: these
# kinds are about a requisition or a team, not one employee. Nothing here carries pay.


class RequisitionOut(BaseModel):
    id: int
    title: str
    department_name: str
    headcount: int
    skills: list[str]


class RankedApplicationOut(BaseModel):
    rank: int
    application_id: int
    label: str
    stage: str
    score: float | None
    rules_version: str | None
    matched: list[str]
    unmatched: list[str]
    missing_required: list[str]
    reasons: list[str]


class ShortlistOut(BaseModel):
    requisition_id: int
    title: str
    department_name: str
    headcount: int
    ranked: list[RankedApplicationOut]
    reasons: list[str]


class DonorOut(BaseModel):
    department_id: int
    department_name: str
    holders: int
    spare: int


class RoleNeedOut(BaseModel):
    role_key: str
    role_title: str
    required_level: int
    ready_in_donor_teams: int


class AllocationOut(BaseModel):
    department_id: int
    department_name: str
    skill_key: str
    skill_name: str
    target_level: int
    people_short: int
    gap_pp: float
    critical: bool
    mode: Literal["temporary", "permanent"]
    donors: list[DonorOut]
    roles: list[RoleNeedOut]
    reasons: list[str]
    min_group_size: int
    hidden_departments: int


class StaffingRecommendationOut(BaseModel):
    id: int
    kind: Literal["recruitment", "allocation"]
    status: str
    subject_ref: str
    subject_label: str
    reasons: list[str]
    recruitment: ShortlistOut | None
    allocation: AllocationOut | None
    created_by: str
    created_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


class RecruitmentProposeIn(BaseModel):
    kind: Literal["recruitment"]
    requisition_id: int = Field(ge=1)


class AllocationProposeIn(BaseModel):
    kind: Literal["allocation"]
    department_id: int = Field(ge=1)
    skill_key: str = Field(min_length=1, max_length=40)


StaffingProposeIn = Annotated[
    RecruitmentProposeIn | AllocationProposeIn, Field(discriminator="kind")
]


def _staffing(v: StaffingRecommendationView) -> StaffingRecommendationOut:
    return StaffingRecommendationOut(
        id=v.id,
        kind=v.kind,
        status=v.status,
        subject_ref=v.subject_ref,
        subject_label=v.subject_label,
        reasons=v.reasons,
        recruitment=ShortlistOut(**v.details) if v.kind == "recruitment" else None,
        allocation=AllocationOut(**v.details) if v.kind == "allocation" else None,
        created_by=v.created_by,
        created_at=v.created_at,
        reviewed_by=v.reviewed_by,
        reviewed_at=v.reviewed_at,
        review_note=v.review_note,
    )


@router.get("/requisitions", response_model=list[RequisitionOut])
def open_requisitions(
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
) -> list[RequisitionOut]:
    return [RequisitionOut(**r) for r in svc.requisitions(p)]


@router.get("/requisitions/{requisition_id}/shortlist", response_model=ShortlistOut)
def shortlist(
    requisition_id: int = Path(ge=1),
    limit: int = Query(20, ge=1, le=50),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
    db: Session = DB,
) -> ShortlistOut:
    return ShortlistOut(**committing_denials(db, lambda: svc.shortlist(p, requisition_id, limit)))


@router.get("/allocation", response_model=list[AllocationOut])
def allocation(
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
    db: Session = DB,
) -> list[AllocationOut]:
    return [AllocationOut(**o) for o in committing_denials(db, lambda: svc.allocation(p))]


@router.get("/staffing-recommendations", response_model=list[StaffingRecommendationOut])
def staffing_recommendations(
    kind: Literal["recruitment", "allocation"] | None = None,
    status: Literal["proposed", "accepted", "dismissed"] | None = None,
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
) -> list[StaffingRecommendationOut]:
    return [_staffing(v) for v in svc.recommendations(p, kind, status)]


@router.post(
    "/staffing-recommendations",
    response_model=StaffingRecommendationOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def propose_staffing(
    body: StaffingProposeIn,
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
    db: Session = DB,
) -> StaffingRecommendationOut:
    if isinstance(body, RecruitmentProposeIn):
        req_id = body.requisition_id
        return _staffing(committing_denials(db, lambda: svc.propose_recruitment(p, req_id)))
    dept, skill = body.department_id, body.skill_key
    return _staffing(committing_denials(db, lambda: svc.propose_allocation(p, dept, skill)))


@router.post(
    "/staffing-recommendations/{rec_id}/review",
    response_model=StaffingRecommendationOut,
    dependencies=[Depends(csrf_protect)],
)
def review_staffing(
    body: ReviewIn,
    rec_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: StaffingDecisionService = Depends(get_staffing),
    db: Session = DB,
) -> StaffingRecommendationOut:
    return _staffing(
        committing_denials(db, lambda: svc.review(p, rec_id, body.decision, body.note))
    )
