"""Module 1 organisation and positions: HTTP API (presentation, MODULE1_PLAN.md section 3.2)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.hris.adapters import SqlJobChangeRecorder
from app.modules.core_hr.org import service as svc
from app.modules.core_hr.org.repository import OrgRepository
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import (
    DB,
    csrf_protect,
    get_audit,
    get_container,
    request_meta,
    require,
)
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/hr", tags=["hr-org"])

_Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]+$"
    ),
]
_Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
_Grade = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8)]
_Fte = Annotated[Decimal, Field(gt=0, le=50, decimal_places=1)]
_Id = Annotated[int, Field(ge=1)]


def get_org_service(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> svc.OrgService:
    return svc.OrgService(
        OrgRepository(db),
        audit,
        container.clock,
        meta,
        SqlJobChangeRecorder(db, container.clock),  # transfers and manager changes -> job history
    )


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except svc.OrgAccessDenied:
        db.commit()  # keep the access.denied audit row; the 403 follows
        raise


# --- Output models -------------------------------------------------------------------------


class OrgDepartmentOut(BaseModel):
    id: int
    code: str
    name: str
    parent_id: int | None
    depth: int
    head_employee_id: int | None
    head_name: str | None
    member_count: int


class OrgPersonOut(BaseModel):
    id: int
    first_name: str
    last_name: str
    job_title: str
    department_id: int
    department_name: str


class OrgChartOut(BaseModel):
    person: OrgPersonOut
    chain: list[OrgPersonOut]
    reports: list[OrgPersonOut]


class OrgPositionOut(BaseModel):
    id: int
    code: str
    title: str
    department_id: int
    department_name: str
    pay_grade: str
    budgeted_fte: float
    filled_fte: float
    open_fte: float
    reports_to_position_id: int | None
    status: Literal["active", "frozen", "closed"]


class OrgHeadcountLineOut(BaseModel):
    department_id: int
    department_code: str
    department_name: str
    depth: int
    budgeted_fte: float
    filled_fte: float
    open_fte: float
    variance_fte: float


class OrgHeadcountTotalsOut(BaseModel):
    budgeted_fte: float
    filled_fte: float
    open_fte: float
    variance_fte: float


class OrgHeadcountOut(BaseModel):
    as_of: date
    rows: list[OrgHeadcountLineOut]
    totals: OrgHeadcountTotalsOut


class OrgAssignmentOut(BaseModel):
    employee_id: int
    position_id: int | None
    department_id: int
    department_changed: bool
    over_budget_override: bool


class OrgManagerOut(BaseModel):
    employee_id: int
    manager_id: int | None


def _dept(v: svc.DepartmentView) -> OrgDepartmentOut:
    return OrgDepartmentOut(**v.__dict__)


def _person(v: svc.PersonView) -> OrgPersonOut:
    return OrgPersonOut(**v.__dict__)


def _position(v: svc.PositionView) -> OrgPositionOut:
    data: dict[str, Any] = {
        **v.__dict__,
        "budgeted_fte": float(v.budgeted_fte),
        "filled_fte": float(v.filled_fte),
        "open_fte": float(v.open_fte),
    }
    return OrgPositionOut(**data)


# --- Input models --------------------------------------------------------------------------


class OrgDepartmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[_Code, Field(min_length=2, max_length=16)]
    name: _Name
    parent_id: _Id | None = None
    head_employee_id: _Id | None = None


class OrgDepartmentPatch(BaseModel):
    """Send only the fields to change. ``parent_id: null`` moves to the top level."""

    model_config = ConfigDict(extra="forbid")

    name: _Name | None = None
    parent_id: _Id | None = None
    head_employee_id: _Id | None = None


class OrgPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[_Code, Field(min_length=2, max_length=24)]
    title: _Name
    department_id: _Id
    pay_grade: _Grade
    budgeted_fte: _Fte
    reports_to_position_id: _Id | None = None


class OrgPositionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: _Name | None = None
    pay_grade: _Grade | None = None
    budgeted_fte: _Fte | None = None
    status: Literal["active", "frozen", "closed"] | None = None
    reports_to_position_id: _Id | None = None


class OrgAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position_id: _Id | None
    allow_over_budget: bool = False


class OrgManagerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manager_id: _Id | None


# --- Endpoints -----------------------------------------------------------------------------


@router.get("/org/tree", response_model=list[OrgDepartmentOut])
def org_tree(
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    service: svc.OrgService = Depends(get_org_service),
) -> list[OrgDepartmentOut]:
    return [_dept(v) for v in service.tree(p)]


@router.get("/org/chart/{employee_id}", response_model=OrgChartOut)
def org_chart(
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    service: svc.OrgService = Depends(get_org_service),
) -> OrgChartOut:
    c = service.chart(p, employee_id)
    return OrgChartOut(
        person=_person(c.person),
        chain=[_person(x) for x in c.chain],
        reports=[_person(x) for x in c.reports],
    )


@router.post(
    "/org/departments",
    response_model=OrgDepartmentOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def create_department(
    body: OrgDepartmentIn,
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
) -> OrgDepartmentOut:
    return _dept(
        service.create_department(
            p,
            code=body.code,
            name=body.name,
            parent_id=body.parent_id,
            head=body.head_employee_id,
        )
    )


@router.patch(
    "/org/departments/{department_id}",
    response_model=OrgDepartmentOut,
    dependencies=[Depends(csrf_protect)],
)
def update_department(
    body: OrgDepartmentPatch,
    department_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
) -> OrgDepartmentOut:
    sent = {k: getattr(body, k) for k in body.model_fields_set}
    return _dept(service.update_department(p, department_id, **sent))


@router.get("/org/positions", response_model=list[OrgPositionOut])
def list_positions(
    department_id: int | None = Query(None, ge=1),
    status: Literal["active", "frozen", "closed"] | None = None,
    p: Principal = Depends(require(Permission.ORG_READ)),
    service: svc.OrgService = Depends(get_org_service),
) -> list[OrgPositionOut]:
    return [_position(v) for v in service.positions(p, department_id=department_id, status=status)]


@router.post(
    "/org/positions",
    response_model=OrgPositionOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def create_position(
    body: OrgPositionIn,
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
) -> OrgPositionOut:
    return _position(
        service.create_position(
            p,
            code=body.code,
            title=body.title,
            department_id=body.department_id,
            pay_grade=body.pay_grade,
            budgeted_fte=body.budgeted_fte,
            reports_to_position_id=body.reports_to_position_id,
        )
    )


@router.patch(
    "/org/positions/{position_id}",
    response_model=OrgPositionOut,
    dependencies=[Depends(csrf_protect)],
)
def update_position(
    body: OrgPositionPatch,
    position_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
) -> OrgPositionOut:
    sent = {k: getattr(body, k) for k in body.model_fields_set}
    return _position(service.update_position(p, position_id, **sent))


@router.put(
    "/employees/{employee_id}/position",
    response_model=OrgAssignmentOut,
    dependencies=[Depends(csrf_protect)],
)
def assign_position(
    body: OrgAssignIn,
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
    db: Session = DB,
) -> OrgAssignmentOut:
    a = _committing_denials(
        db,
        lambda: service.assign_position(
            p, employee_id, body.position_id, allow_over_budget=body.allow_over_budget
        ),
    )
    return OrgAssignmentOut(**a.__dict__)


@router.put(
    "/employees/{employee_id}/manager",
    response_model=OrgManagerOut,
    dependencies=[Depends(csrf_protect)],
)
def change_manager(
    body: OrgManagerIn,
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ORG_MANAGE)),
    service: svc.OrgService = Depends(get_org_service),
    db: Session = DB,
) -> OrgManagerOut:
    m = _committing_denials(db, lambda: service.change_manager(p, employee_id, body.manager_id))
    return OrgManagerOut(**m.__dict__)


@router.get("/org/headcount", response_model=OrgHeadcountOut)
def headcount(
    as_of: date | None = None,
    department_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.HEADCOUNT_READ)),
    service: svc.OrgService = Depends(get_org_service),
    db: Session = DB,
) -> OrgHeadcountOut:
    h = _committing_denials(
        db, lambda: service.headcount(p, as_of=as_of, department_id=department_id)
    )
    assert h.totals is not None
    return OrgHeadcountOut(
        as_of=h.as_of,
        rows=[
            OrgHeadcountLineOut(
                **{
                    **r.__dict__,
                    "budgeted_fte": float(r.budgeted_fte),
                    "filled_fte": float(r.filled_fte),
                    "open_fte": float(r.open_fte),
                    "variance_fte": float(r.variance_fte),
                }
            )
            for r in h.rows
        ],
        totals=OrgHeadcountTotalsOut(
            budgeted_fte=float(h.totals.budgeted_fte),
            filled_fte=float(h.totals.filled_fte),
            open_fte=float(h.totals.open_fte),
            variance_fte=float(h.totals.variance_fte),
        ),
    )
