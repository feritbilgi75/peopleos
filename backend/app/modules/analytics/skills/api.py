"""Module 3 skills and talent intelligence: HTTP API (presentation; FR-ANALYTICS-304, PDF 3.2.4).

Role permission first (``require``), then the resource rules in the service. Denials write
``access.denied`` and are committed before the 403 goes out.
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.analytics.deps import require_any
from app.modules.analytics.skills.deps import get_skills
from app.modules.analytics.skills.gaps import SkillTarget
from app.modules.analytics.skills.service import (
    CountCell,
    CoverageView,
    GapRow,
    GapsView,
    MatchesView,
    SkillsService,
    SupplyGroup,
    SupplyView,
    TargetsView,
)
from app.modules.analytics.support import committing_denials
from app.platform.identity.deps import DB, csrf_protect, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/skills", tags=["analytics-skills"])

_read = require_any(Permission.ANALYTICS_READ_TEAM, Permission.ANALYTICS_READ_ALL)


class ScopeOut(BaseModel):
    kind: str  # company | department | team
    department_id: int | None


# --- supply ---


class SkillRefOut(BaseModel):
    key: str
    name: str


class SupplyCellOut(BaseModel):
    skill_key: str
    holders: int | None
    share: float | None  # percent of the group at the supply level or above
    mean_level: float | None


class SupplyGroupOut(BaseModel):
    department_id: int | None  # None is the company total
    label: str
    headcount: int | None
    suppressed: bool
    cells: list[SupplyCellOut]


class SupplyOut(BaseModel):
    scope: ScopeOut
    min_group_size: int
    level: int  # "supply" means this level or above
    skills: list[SkillRefOut]
    groups: list[SupplyGroupOut]


# --- gaps and targets ---


class GapOut(BaseModel):
    department_id: int
    department_name: str
    skill_key: str
    skill_name: str
    target_level: int
    target_share: float
    suppressed: bool
    headcount: int | None
    holders: int | None
    actual_share: float | None
    gap_pp: float | None
    people_short: int | None
    coverage: float | None
    critical: bool | None


class GapsOut(BaseModel):
    scope: ScopeOut
    min_group_size: int
    gaps: list[GapOut]


class TargetIn(BaseModel):
    skill_key: str = Field(min_length=1, max_length=40)
    target_level: int = Field(ge=1, le=5)
    target_share: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)


class TargetsIn(BaseModel):
    """The complete target list of one department. Missing skills are removed."""

    department_id: int = Field(ge=1)
    targets: list[TargetIn] = Field(max_length=60)


class TargetOut(BaseModel):
    skill_key: str
    skill_name: str
    target_level: int
    target_share: float


class TargetsOut(BaseModel):
    department_id: int
    department_name: str
    count: int
    targets: list[TargetOut]


# --- role coverage ---


class CountCellOut(BaseModel):
    count: int | None
    suppressed: bool


class CoverageRowOut(BaseModel):
    role_key: str
    title: str
    total: int | None
    ready: CountCellOut
    development: CountCellOut
    rest: CountCellOut


class CoverageOut(BaseModel):
    min_group_size: int
    headcount: int | None
    ready_from: float
    development_from: float
    roles: list[CoverageRowOut]


# --- employee matches ---


class SkillPointsOut(BaseModel):
    skill_key: str
    skill_name: str
    required: int
    actual: int
    weight: int
    max_points: float
    points: float
    gap: int


class CourseHintOut(BaseModel):
    course_key: str
    title: str
    hours: int
    target_level: int
    skill_key: str
    skill_name: str
    gap: int


class RoleMatchOut(BaseModel):
    role_key: str
    title: str
    score: float
    band: str  # ready | development | rest
    explanation: str
    skills: list[SkillPointsOut]
    courses: list[CourseHintOut]


class MatchesOut(BaseModel):
    employee_id: int
    employee_name: str
    job_title: str
    matches: list[RoleMatchOut]


# --- mapping ---


def _scope(view: SupplyView | GapsView) -> ScopeOut:
    return ScopeOut(kind=view.scope.kind, department_id=view.scope.department_id)


def _supply_group(g: SupplyGroup) -> SupplyGroupOut:
    return SupplyGroupOut(
        department_id=g.department_id,
        label=g.label,
        headcount=g.headcount,
        suppressed=g.suppressed,
        cells=[SupplyCellOut(**c.__dict__) for c in g.cells],
    )


def _gap(r: GapRow) -> GapOut:
    g = r.gap
    return GapOut(
        department_id=r.department_id,
        department_name=r.department_name,
        skill_key=r.skill_key,
        skill_name=r.skill_name,
        target_level=r.target_level,
        target_share=r.target_share,
        suppressed=r.suppressed,
        headcount=g.headcount if g else None,
        holders=g.holders if g else None,
        actual_share=g.actual_share if g else None,
        gap_pp=g.gap_pp if g else None,
        people_short=g.people_short if g else None,
        coverage=g.coverage if g else None,
        critical=g.critical if g else None,
    )


def _count(c: CountCell) -> CountCellOut:
    return CountCellOut(count=c.count, suppressed=c.suppressed)


def _targets_out(v: TargetsView) -> TargetsOut:
    return TargetsOut(
        department_id=v.department_id,
        department_name=v.department_name,
        count=v.count,
        targets=[
            TargetOut(
                skill_key=t.skill_key,
                skill_name=name,
                target_level=t.target_level,
                target_share=float(t.target_share),
            )
            for t, name in v.targets
        ],
    )


def _coverage_out(v: CoverageView) -> CoverageOut:
    return CoverageOut(
        min_group_size=v.min_group_size,
        headcount=v.headcount,
        ready_from=v.ready_from,
        development_from=v.development_from,
        roles=[
            CoverageRowOut(
                role_key=r.role_key,
                title=r.title,
                total=r.total,
                ready=_count(r.ready),
                development=_count(r.development),
                rest=_count(r.rest),
            )
            for r in v.roles
        ],
    )


def _matches_out(v: MatchesView) -> MatchesOut:
    names = v.skill_names
    return MatchesOut(
        employee_id=v.employee.id,
        employee_name=f"{v.employee.first_name} {v.employee.last_name}",
        job_title=v.employee.job_title,
        matches=[
            RoleMatchOut(
                role_key=m.match.role_key,
                title=m.match.title,
                score=m.score,
                band=m.band,
                explanation=m.explanation,
                skills=[
                    SkillPointsOut(
                        skill_key=s.skill_key,
                        skill_name=names.get(s.skill_key, s.skill_key),
                        required=s.required,
                        actual=s.actual,
                        weight=s.weight,
                        max_points=s.max_points,
                        points=s.points,
                        gap=s.gap,
                    )
                    for s in m.match.skills
                ],
                courses=[
                    CourseHintOut(
                        course_key=h.course.key,
                        title=h.course.title,
                        hours=h.course.hours,
                        target_level=h.course.target_level,
                        skill_key=h.skill_key,
                        skill_name=names.get(h.skill_key, h.skill_key),
                        gap=h.gap,
                    )
                    for h in m.courses
                ],
            )
            for m in v.matches
        ],
    )


# --- routes ---


@router.get("/supply", response_model=SupplyOut)
def supply(
    department_id: int | None = Query(None, ge=1),
    p: Principal = Depends(_read),
    svc: SkillsService = Depends(get_skills),
    db: Session = DB,
) -> SupplyOut:
    v = committing_denials(db, lambda: svc.supply(p, department_id))
    return SupplyOut(
        scope=_scope(v),
        min_group_size=v.min_group_size,
        level=v.level,
        skills=[SkillRefOut(key=k, name=n) for k, n in v.skills],
        groups=[_supply_group(g) for g in v.groups],
    )


@router.get("/gaps", response_model=GapsOut)
def gaps(
    department_id: int | None = Query(None, ge=1),
    p: Principal = Depends(_read),
    svc: SkillsService = Depends(get_skills),
    db: Session = DB,
) -> GapsOut:
    v = committing_denials(db, lambda: svc.gaps(p, department_id))
    return GapsOut(scope=_scope(v), min_group_size=v.min_group_size, gaps=[_gap(r) for r in v.rows])


@router.put("/targets", response_model=TargetsOut, dependencies=[Depends(csrf_protect)])
def put_targets(
    body: TargetsIn,
    p: Principal = Depends(require(Permission.ANALYTICS_PLAN)),
    svc: SkillsService = Depends(get_skills),
) -> TargetsOut:
    targets = [SkillTarget(t.skill_key, t.target_level, t.target_share) for t in body.targets]
    return _targets_out(svc.set_targets(p, body.department_id, targets))


@router.get("/role-coverage", response_model=CoverageOut)
def role_coverage(
    p: Principal = Depends(require(Permission.ANALYTICS_READ_ALL)),
    svc: SkillsService = Depends(get_skills),
) -> CoverageOut:
    return _coverage_out(svc.role_coverage())


@router.get("/employees/{employee_id}/matches", response_model=MatchesOut)
def employee_matches(
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TALENT_RECOMMEND)),
    svc: SkillsService = Depends(get_skills),
    db: Session = DB,
) -> MatchesOut:
    return _matches_out(committing_denials(db, lambda: svc.matches(p, employee_id)))
