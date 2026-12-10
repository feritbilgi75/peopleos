"""Module 1 employee self-service: HTTP API (presentation), MODULE1_PLAN.md section 3.5.

Mounted at ``/api/v1/hr``. Every ``/me`` route uses the employee id of the session, so no
route takes an employee id. Schema names start with ``Ess`` to stay unique in OpenAPI.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.attendance.repository import LeaveBalanceStore, TimeRepository
from app.modules.core_hr.attendance.service import TimeService
from app.modules.core_hr.ess.repository import EssRepository
from app.modules.core_hr.ess.service import (
    EssBankAccountView,
    EssBankChangeView,
    EssDocumentView,
    EssMeView,
    EssProfileView,
    EssService,
    EssTeamView,
)
from app.modules.core_hr.hris.repository import HrisRepository
from app.modules.core_hr.hris.service import HrisService
from app.modules.core_hr.hris.upload import ParsedUpload, read_upload
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.modules.core_hr.payroll.service import PayrollService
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

router = APIRouter(prefix="/hr", tags=["hr-ess"])

CSRF = [Depends(csrf_protect)]
_PHONE = r"^\+?[0-9][0-9 ()-]{4,30}$"
_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def get_ess(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> EssService:
    directory = c.ports.core_hr(db)
    hris_repo = HrisRepository(db)
    accounts = c.ports.account_admin(db, c.clock)
    return EssService(
        hris=HrisService(hris_repo, directory, audit, c.clock, meta, accounts=accounts),
        hris_repo=hris_repo,
        time=TimeService(
            TimeRepository(db), directory, LeaveBalanceStore(db, c.clock), audit, c.clock, meta
        ),
        payroll=PayrollService(PayrollRepository(db), audit, c.clock, meta),
        repo=EssRepository(db),
        directory=directory,
        accounts=accounts,
        audit=audit,
        clock=c.clock,
        meta=meta,
    )


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AccessDeniedAudited:
        db.commit()  # keep the access.denied audit row; the 403 follows
        raise


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Schemas: "My HR" summary ----------------------------------------------------------


class EssManagerOut(_Out):
    id: int
    name: str
    job_title: str


class EssProfileOut(_Out):
    id: int
    employee_number: str
    first_name: str
    last_name: str
    job_title: str
    department_name: str
    location: str
    work_email: str
    hire_date: date
    employment_type: str
    phone: str
    home_city: str
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    status: str
    manager: EssManagerOut | None


class EssContractOut(_Out):
    contract_type: str
    start_date: date
    end_date: date | None
    weekly_hours: Decimal
    probation_end: date | None


class EssBalanceOut(_Out):
    leave_type: str
    year: int
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal


class EssWeekOut(_Out):
    week: str
    week_start: date
    week_end: date
    status: str
    timesheet_id: int | None
    total_minutes: int
    overtime_minutes: int
    weekly_limit_minutes: int
    decision_note: str | None
    clocked_in: bool
    can_submit: bool


class EssPayslipOut(_Out):
    id: int
    period: str
    gross: Decimal
    net: Decimal


class EssOpenItemOut(_Out):
    kind: str
    label: str
    status: str
    since: datetime | None
    path: str


class EssAlertOut(_Out):
    kind: str
    severity: str
    subject: str
    due_date: date | None
    days_left: int | None
    path: str


class EssShortcutOut(_Out):
    key: str
    label: str
    path: str
    enabled: bool


class EssMeOut(_Out):
    profile: EssProfileOut
    contract: EssContractOut | None
    leave_balances: list[EssBalanceOut]
    week: EssWeekOut
    latest_payslip: EssPayslipOut | None
    open_items: list[EssOpenItemOut]
    alerts: list[EssAlertOut]
    shortcuts: list[EssShortcutOut]
    data_notice: str


@router.get("/me", response_model=EssMeOut)
def my_hr(
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssMeOut:
    view: EssMeView = svc.me(p)
    return EssMeOut.model_validate(view)


# --- Schemas: personal details ---------------------------------------------------------


class EssPersonalPatch(BaseModel):
    """Only these four fields. Any other field (name, job title, pay) is a 422."""

    model_config = ConfigDict(extra="forbid")
    phone: str | None = Field(None, max_length=32, pattern=_PHONE)
    home_city: str | None = Field(None, max_length=80)
    emergency_contact_name: str | None = Field(None, max_length=120)
    emergency_contact_phone: str | None = Field(None, max_length=32, pattern=_PHONE)


@router.patch("/me/personal", response_model=EssProfileOut, dependencies=CSRF)
def update_personal(
    body: EssPersonalPatch,
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssProfileOut:
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    view: EssProfileView = svc.update_personal(p, changes)
    return EssProfileOut.model_validate(view)


# --- Schemas: bank account -------------------------------------------------------------


class EssBankChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    iban: str = Field(min_length=10, max_length=42)
    holder_name: str = Field(min_length=2, max_length=160)


class EssBankChangeOut(_Out):
    id: int
    iban_masked: str
    holder_name: str
    status: Literal["pending", "approved", "rejected"]
    requested_at: datetime
    decided_at: datetime | None
    note: str | None


class EssBankAccountOut(_Out):
    has_account: bool
    iban_masked: str | None
    holder_name: str | None
    updated_at: datetime | None
    pending_change: EssBankChangeOut | None
    changes: list[EssBankChangeOut]


@router.get("/me/bank-account", response_model=EssBankAccountOut)
def my_bank_account(
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssBankAccountOut:
    view: EssBankAccountView = svc.bank_account(p)
    return EssBankAccountOut.model_validate(view)


@router.post(
    "/me/bank-account/changes",
    response_model=EssBankChangeOut,
    status_code=201,
    dependencies=CSRF,
)
def request_bank_change(
    body: EssBankChangeIn,
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssBankChangeOut:
    view: EssBankChangeView = svc.request_bank_change(
        p, iban=body.iban, holder_name=body.holder_name
    )
    return EssBankChangeOut.model_validate(view)


# --- Schemas: name / work e-mail change (FR-ESS-009) -----------------------------------


class EssProfileChangeIn(BaseModel):
    """Any of the three. A name or an address the person already has is not a change."""

    model_config = ConfigDict(extra="forbid")
    first_name: str | None = Field(None, min_length=1, max_length=80)
    last_name: str | None = Field(None, min_length=1, max_length=80)
    work_email: str | None = Field(None, max_length=254, pattern=_EMAIL)

    @model_validator(mode="after")
    def _no_nulls(self) -> EssProfileChangeIn:
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("A field that is sent cannot be null.")
        return self


class EssProfileChangeOut(_Out):
    id: int
    first_name: str | None
    last_name: str | None
    work_email: str | None
    status: Literal["pending", "approved", "rejected"]
    requested_at: datetime
    decided_at: datetime | None
    note: str | None


class EssProfileChangesOut(_Out):
    pending_change: EssProfileChangeOut | None
    changes: list[EssProfileChangeOut]


class EssProfileChangeQueueOut(_Out):
    change: EssProfileChangeOut
    employee_id: int
    employee_number: str
    current_first_name: str
    current_last_name: str
    current_work_email: str


class EssProfileDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=200)


@router.get("/me/profile-changes", response_model=EssProfileChangesOut)
def my_profile_changes(
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssProfileChangesOut:
    return EssProfileChangesOut.model_validate(svc.profile_changes(p))


@router.post(
    "/me/profile-changes",
    response_model=EssProfileChangeOut,
    status_code=201,
    dependencies=CSRF,
)
def request_profile_change(
    body: EssProfileChangeIn,
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> EssProfileChangeOut:
    view = svc.request_profile_change(
        p, first_name=body.first_name, last_name=body.last_name, work_email=body.work_email
    )
    return EssProfileChangeOut.model_validate(view)


@router.get("/profile-changes", response_model=list[EssProfileChangeQueueOut])
def list_profile_changes(
    status: Literal["pending", "approved", "rejected"] | None = Query("pending"),
    _: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: EssService = Depends(get_ess),
) -> list[EssProfileChangeQueueOut]:
    return [EssProfileChangeQueueOut.model_validate(r) for r in svc.profile_change_queue(status)]


@router.post(
    "/profile-changes/{change_id}/decide",
    response_model=EssProfileChangeQueueOut,
    dependencies=CSRF,
)
def decide_profile_change(
    body: EssProfileDecisionIn,
    change_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EMPLOYEE_WRITE)),
    svc: EssService = Depends(get_ess),
    db: Session = DB,
) -> EssProfileChangeQueueOut:
    row = _committing_denials(
        db,
        lambda: svc.decide_profile_change(
            p, change_id, approve=body.decision == "approve", note=body.note
        ),
    )
    return EssProfileChangeQueueOut.model_validate(row)


# --- Schemas: documents ----------------------------------------------------------------


class EssDocumentOut(_Out):
    id: int
    category: str
    title: str
    filename: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime
    uploaded_by_me: bool
    can_delete: bool


def _document(d: EssDocumentView) -> EssDocumentOut:
    return EssDocumentOut.model_validate(d)


DocumentId = Path(ge=1)


@router.get("/me/documents", response_model=list[EssDocumentOut])
def my_documents(
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
) -> list[EssDocumentOut]:
    return [_document(d) for d in svc.documents(p)]


@router.post("/me/documents", response_model=EssDocumentOut, status_code=201, dependencies=CSRF)
async def upload_my_document(
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
    upload: ParsedUpload = Depends(read_upload),
) -> EssDocumentOut:
    fields = upload.fields
    doc = svc.upload_document(
        p,
        category=fields.get("category", "other"),
        title=fields.get("title", "").strip() or (upload.filename or "Document")[:160],
        filename=upload.filename,
        data=upload.data,
    )
    return _document(doc)


@router.get("/me/documents/{document_id}")
def download_my_document(
    document_id: int = DocumentId,
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
    db: Session = DB,
) -> Response:
    doc = _committing_denials(db, lambda: svc.download_document(p, document_id))
    return Response(
        content=doc.content,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/me/documents/{document_id}", status_code=204, dependencies=CSRF)
def delete_my_document(
    document_id: int = DocumentId,
    p: Principal = Depends(require(Permission.ESS_USE)),
    svc: EssService = Depends(get_ess),
    db: Session = DB,
) -> Response:
    _committing_denials(db, lambda: svc.delete_document(p, document_id))
    return Response(status_code=204)


# --- Schemas: manager view -------------------------------------------------------------


class EssTeamMemberOut(_Out):
    """Basic work fields only. There is no pay, birth date, phone or home city here."""

    id: int
    first_name: str
    last_name: str
    job_title: str
    department_name: str
    location: str
    work_email: str
    direct: bool
    annual_entitled_days: Decimal | None
    annual_remaining_days: Decimal | None
    week_status: str
    week_total_minutes: int
    pending_flex: int


class EssTeamEventOut(_Out):
    employee_id: int
    employee_name: str
    kind: str
    start_date: date
    end_date: date | None
    days: Decimal | None


class EssPendingTimesheetOut(_Out):
    timesheet_id: int
    employee_id: int
    employee_name: str
    week: str
    total_minutes: int
    overtime_minutes: int


class EssPendingFlexOut(_Out):
    id: int
    employee_id: int
    employee_name: str
    kind: str
    weekdays: list[str]
    start_date: date
    end_date: date | None


class EssTeamOut(_Out):
    week: str
    week_start: date
    week_end: date
    window_start: date
    window_end: date
    members: list[EssTeamMemberOut]
    calendar: list[EssTeamEventOut]
    pending_timesheets: list[EssPendingTimesheetOut]
    pending_flex: list[EssPendingFlexOut]


@router.get("/team", response_model=EssTeamOut)
def my_team(
    p: Principal = Depends(require(Permission.EMPLOYEE_READ_TEAM)),
    svc: EssService = Depends(get_ess),
    db: Session = DB,
) -> EssTeamOut:
    view: EssTeamView = _committing_denials(db, lambda: svc.team(p))
    return EssTeamOut.model_validate(view)
