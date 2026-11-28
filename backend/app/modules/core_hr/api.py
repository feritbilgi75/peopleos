"""Directory HTTP API over the synthetic Core HR adapter (FR-PLAT-006)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import TypeVar

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.policy import ProfileView
from app.modules.core_hr.ports import EmployeeDTO
from app.modules.core_hr.service import AccessDeniedAudited, DirectoryService
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import DB, get_audit, get_container, request_meta, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/directory", tags=["directory"])
T = TypeVar("T")

SYNTHETIC_NOTICE = "Fictional demo data, served by Module 1 (Core HR) from its own tables."


def get_directory(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> DirectoryService:
    return DirectoryService(SqlCoreHRDirectory(db), audit, container.clock, meta)


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AccessDeniedAudited:
        db.commit()  # keep the access.denied audit row; session_scope then rolls back nothing
        raise


class EmployeeSummary(BaseModel):
    id: int
    first_name: str
    last_name: str
    job_title: str
    department_id: int
    department_name: str
    work_email: str
    location: str
    manager_id: int | None


class EmployeeProfile(EmployeeSummary):
    view: str
    relationship: str
    employee_number: str | None = None
    hire_date: date | None = None
    employment_type: str | None = None
    birth_date: date | None = None
    phone: str | None = None
    home_city: str | None = None


class EmployeePage(BaseModel):
    items: list[EmployeeSummary]
    total: int
    limit: int
    offset: int
    data_notice: str = SYNTHETIC_NOTICE


class CompensationOut(BaseModel):
    employee_id: int
    currency: str
    annual_base: Decimal
    bonus_target_pct: Decimal
    pay_grade: str
    effective_from: date


class LeaveBalanceOut(BaseModel):
    leave_type: str
    year: int
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal


class DepartmentOut(BaseModel):
    id: int
    name: str
    code: str


def _summary(e: EmployeeDTO) -> EmployeeSummary:
    return EmployeeSummary(
        id=e.id,
        first_name=e.first_name,
        last_name=e.last_name,
        job_title=e.job_title,
        department_id=e.department_id,
        department_name=e.department_name,
        work_email=e.work_email,
        location=e.location,
        manager_id=e.manager_id,
    )


@router.get("/employees", response_model=EmployeePage)
def search_employees(
    q: str | None = Query(None, max_length=80),
    department_id: int | None = None,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: DirectoryService = Depends(get_directory),
) -> EmployeePage:
    items, total = svc.search(
        principal, query=q, department_id=department_id, limit=limit, offset=offset
    )
    return EmployeePage(items=[_summary(e) for e in items], total=total, limit=limit, offset=offset)


@router.get(
    "/employees/{employee_id}", response_model=EmployeeProfile, response_model_exclude_none=True
)
def get_employee(
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: DirectoryService = Depends(get_directory),
) -> EmployeeProfile:
    r = svc.profile(principal, employee_id)
    out = EmployeeProfile(
        **_summary(r.employee).model_dump(), view=r.view.value, relationship=r.relationship
    )
    if r.view is ProfileView.FULL:
        e = r.employee
        out = out.model_copy(
            update={
                "employee_number": e.employee_number,
                "hire_date": e.hire_date,
                "employment_type": e.employment_type,
                "birth_date": e.birth_date,
                "phone": e.phone,
                "home_city": e.home_city,
            }
        )
    return out


@router.get("/employees/{employee_id}/compensation", response_model=CompensationOut)
def get_compensation(
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: DirectoryService = Depends(get_directory),
    db: Session = DB,
) -> CompensationOut:
    c = _committing_denials(db, lambda: svc.compensation(principal, employee_id))
    return CompensationOut(**c.__dict__)


@router.get("/employees/{employee_id}/leave-balances", response_model=list[LeaveBalanceOut])
def get_leave_balances(
    employee_id: int = Path(ge=1),
    principal: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: DirectoryService = Depends(get_directory),
    db: Session = DB,
) -> list[LeaveBalanceOut]:
    rows = _committing_denials(db, lambda: svc.leave(principal, employee_id))
    return [
        LeaveBalanceOut(
            leave_type=b.leave_type,
            year=b.year,
            entitled_days=b.entitled_days,
            used_days=b.used_days,
            remaining_days=b.remaining_days,
        )
        for b in rows
    ]


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(
    _: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: DirectoryService = Depends(get_directory),
) -> list[DepartmentOut]:
    return [DepartmentOut(id=d.id, name=d.name, code=d.code) for d in svc.departments()]
