"""Module 1 HRIS HTTP API (MODULE1_PLAN.md section 3.1), mounted at /api/v1/hr."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.hris.repository import HrisRepository
from app.modules.core_hr.hris.service import (
    ContractInput,
    ContractView,
    DocumentView,
    EmployeeFile,
    HireInput,
    HistoryView,
    HrisService,
    QualificationInput,
    QualificationView,
)
from app.modules.core_hr.hris.upload import ParsedUpload, read_upload
from app.modules.core_hr.service import AccessDeniedAudited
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

router = APIRouter(prefix="/hr", tags=["hr-hris"])

EmploymentType = Literal["full_time", "part_time", "contractor"]
ContractType = Literal["permanent", "fixed_term", "internship"]
TerminationReason = Literal[
    "resignation", "retirement", "end_of_contract", "dismissal", "redundancy"
]
QualificationKind = Literal["degree", "certificate", "language", "licence"]
DocumentCategory = Literal["contract", "id_copy", "certificate", "payslip", "other"]
DocumentVisibility = Literal["employee", "hr_only"]

_PHONE = r"^\+?[0-9][0-9 ()-]{4,30}$"
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def get_hris(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> HrisService:
    return HrisService(
        HrisRepository(db),
        c.ports.core_hr(db),
        audit,
        c.clock,
        meta,
        accounts=c.ports.account_admin(db, c.clock),
    )


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AccessDeniedAudited:
        db.commit()  # keep the access.denied audit row; the 403 follows
        raise


# --- Schemas ---------------------------------------------------------------------------


class EmployeeFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    first_name: str
    last_name: str
    job_title: str
    department_id: int
    department_name: str
    work_email: str
    location: str
    manager_id: int | None
    status: str
    view: str
    relationship: str
    employee_number: str | None = None
    hire_date: date | None = None
    employment_type: str | None = None
    birth_date: date | None = None
    phone: str | None = None
    home_city: str | None = None
    position_id: int | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    termination_date: date | None = None
    termination_reason: str | None = None
    termination_type: str | None = None


class HireIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    work_email: str = Field(max_length=254, pattern=_EMAIL)
    job_title: str = Field(min_length=2, max_length=120)
    department_id: int = Field(ge=1)
    manager_id: int | None = Field(None, ge=1)
    position_id: int | None = Field(None, ge=1)
    location: str = Field(min_length=1, max_length=80)
    employment_type: EmploymentType
    birth_date: date
    phone: str = Field(pattern=_PHONE)
    home_city: str = Field(min_length=1, max_length=80)
    contract_type: ContractType
    start_date: date
    end_date: date | None = None
    weekly_hours: Decimal | None = Field(None, gt=0, le=60, max_digits=4, decimal_places=1)
    probation_end: date | None = None


_NULLABLE = {"manager_id", "emergency_contact_name", "emergency_contact_phone"}
_CONTROL = {"is_promotion", "effective_date", "note"}


class EmployeePatch(BaseModel):
    """Only fields that were sent change. Unknown fields are a 422, so nobody can sneak in pay."""

    model_config = ConfigDict(extra="forbid")
    job_title: str | None = Field(None, min_length=2, max_length=120)
    department_id: int | None = Field(None, ge=1)
    manager_id: int | None = Field(None, ge=1)
    location: str | None = Field(None, min_length=1, max_length=80)
    employment_type: EmploymentType | None = None
    birth_date: date | None = None
    phone: str | None = Field(None, pattern=_PHONE)
    home_city: str | None = Field(None, min_length=1, max_length=80)
    emergency_contact_name: str | None = Field(None, max_length=120)
    emergency_contact_phone: str | None = Field(None, pattern=_PHONE)
    is_promotion: bool = False
    effective_date: date | None = None
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _no_null_for_required(self) -> EmployeePatch:
        for name in self.model_fields_set - _CONTROL - _NULLABLE:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self


class TerminateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    termination_date: date
    reason: TerminationReason
    note: str | None = Field(None, max_length=500)


class ContractIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_type: ContractType
    start_date: date
    end_date: date | None = None
    weekly_hours: Decimal = Field(gt=0, le=60, max_digits=4, decimal_places=1)
    probation_end: date | None = None


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    contract_type: str
    start_date: date
    end_date: date | None
    weekly_hours: Decimal
    probation_end: date | None
    status: str


class JobHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    effective_date: date
    change_type: str
    job_title: str
    department_id: int
    department_name: str
    manager_id: int | None
    manager_name: str | None
    note: str | None
    termination_type: str | None


class QualificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: QualificationKind
    title: str = Field(min_length=2, max_length=160)
    issuer: str = Field(min_length=2, max_length=160)
    awarded_on: date
    expires_on: date | None = None


class QualificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    title: str
    issuer: str
    awarded_on: date
    expires_on: date | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    title: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    visibility: str
    uploaded_at: datetime


def _file(f: EmployeeFile) -> EmployeeFileOut:
    return EmployeeFileOut.model_validate(f)


def _hire_input(body: HireIn) -> HireInput:
    return HireInput(**body.model_dump())


# --- Employee file ---------------------------------------------------------------------

EmployeeId = Path(ge=1)


@router.get(
    "/employees/{employee_id}", response_model=EmployeeFileOut, response_model_exclude_none=True
)
def get_employee_file(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
) -> EmployeeFileOut:
    return _file(svc.employee_file(p, employee_id))


@router.post(
    "/employees",
    response_model=EmployeeFileOut,
    response_model_exclude_none=True,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def hire_employee(
    body: HireIn,
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: HrisService = Depends(get_hris),
) -> EmployeeFileOut:
    return _file(svc.hire(p, _hire_input(body)))


@router.patch(
    "/employees/{employee_id}",
    response_model=EmployeeFileOut,
    response_model_exclude_none=True,
    dependencies=[Depends(csrf_protect)],
)
def update_employee(
    body: EmployeePatch,
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> EmployeeFileOut:
    fields = body.model_dump(exclude_unset=True, exclude=_CONTROL)
    result = _committing_denials(
        db,
        lambda: svc.update(
            p,
            employee_id,
            fields,
            promotion=body.is_promotion,
            effective_date=body.effective_date,
            note=body.note,
        ),
    )
    return _file(result)


@router.post(
    "/employees/{employee_id}/terminate",
    response_model=EmployeeFileOut,
    response_model_exclude_none=True,
    dependencies=[Depends(csrf_protect)],
)
def terminate_employee(
    body: TerminateIn,
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.EMPLOYEE_TERMINATE)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> EmployeeFileOut:
    result = _committing_denials(
        db, lambda: svc.terminate(p, employee_id, body.termination_date, body.reason, body.note)
    )
    return _file(result)


# --- Contracts -------------------------------------------------------------------------


def _contract(c: ContractView) -> ContractOut:
    return ContractOut.model_validate(c)


@router.get("/employees/{employee_id}/contracts", response_model=list[ContractOut])
def list_contracts(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> list[ContractOut]:
    return [_contract(c) for c in _committing_denials(db, lambda: svc.contracts(p, employee_id))]


@router.post(
    "/employees/{employee_id}/contracts",
    response_model=ContractOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def add_contract(
    body: ContractIn,
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> ContractOut:
    data = ContractInput(**body.model_dump())
    return _contract(_committing_denials(db, lambda: svc.add_contract(p, employee_id, data)))


# --- Job history -----------------------------------------------------------------------


def _history(h: HistoryView) -> JobHistoryOut:
    return JobHistoryOut.model_validate(h)


@router.get("/employees/{employee_id}/job-history", response_model=list[JobHistoryOut])
def job_history(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> list[JobHistoryOut]:
    return [_history(h) for h in _committing_denials(db, lambda: svc.job_history(p, employee_id))]


# --- Qualifications --------------------------------------------------------------------


def _qualification(q: QualificationView) -> QualificationOut:
    return QualificationOut.model_validate(q)


@router.get("/employees/{employee_id}/qualifications", response_model=list[QualificationOut])
def list_qualifications(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> list[QualificationOut]:
    rows = _committing_denials(db, lambda: svc.qualifications(p, employee_id))
    return [_qualification(q) for q in rows]


@router.post(
    "/employees/{employee_id}/qualifications",
    response_model=QualificationOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def add_qualification(
    body: QualificationIn,
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: HrisService = Depends(get_hris),
) -> QualificationOut:
    return _qualification(
        svc.add_qualification(p, employee_id, QualificationInput(**body.model_dump()))
    )


@router.delete(
    "/employees/{employee_id}/qualifications/{qualification_id}",
    status_code=204,
    dependencies=[Depends(csrf_protect)],
)
def remove_qualification(
    employee_id: int = EmployeeId,
    qualification_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: HrisService = Depends(get_hris),
) -> Response:
    svc.remove_qualification(p, employee_id, qualification_id)
    return Response(status_code=204)


# --- Documents -------------------------------------------------------------------------


def _document(d: DocumentView) -> DocumentOut:
    return DocumentOut.model_validate(d)


@router.get("/employees/{employee_id}/documents", response_model=list[DocumentOut])
def list_documents(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> list[DocumentOut]:
    return [_document(d) for d in _committing_denials(db, lambda: svc.documents(p, employee_id))]


@router.post(
    "/employees/{employee_id}/documents",
    response_model=DocumentOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
async def upload_document(
    employee_id: int = EmployeeId,
    p: Principal = Depends(require(Permission.DOCUMENT_MANAGE)),
    svc: HrisService = Depends(get_hris),
    upload: ParsedUpload = Depends(read_upload),
) -> DocumentOut:
    fields = upload.fields
    doc = svc.upload_document(
        p,
        employee_id,
        category=fields.get("category", ""),
        title=fields.get("title", "").strip() or (upload.filename or "Document")[:160],
        visibility=fields.get("visibility", "employee"),
        filename=upload.filename,
        data=upload.data,
    )
    return _document(doc)


@router.get("/employees/{employee_id}/documents/{document_id}")
def download_document(
    employee_id: int = EmployeeId,
    document_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: HrisService = Depends(get_hris),
    db: Session = DB,
) -> Response:
    doc = _committing_denials(db, lambda: svc.download_document(p, employee_id, document_id))
    return Response(
        content=doc.content,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete(
    "/employees/{employee_id}/documents/{document_id}",
    status_code=204,
    dependencies=[Depends(csrf_protect)],
)
def delete_document(
    employee_id: int = EmployeeId,
    document_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.DOCUMENT_MANAGE)),
    svc: HrisService = Depends(get_hris),
) -> Response:
    svc.delete_document(p, employee_id, document_id)
    return Response(status_code=204)
