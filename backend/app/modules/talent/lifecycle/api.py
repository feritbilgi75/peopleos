"""Module 2 onboarding and offboarding: HTTP API (presentation). Routes sit under /api/v1/talent.

Each route checks the coarse permission with ``require(...)``. The service then applies the
resource rule (HR, manager, the person, the assignee) and writes the audit events. Writes need
the CSRF header. A denial is committed before the 403 or 404 goes out, so its audit row survives.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.lifecycle.adapters import build_access_provisioner
from app.modules.talent.lifecycle.repository import LifecycleRepository
from app.modules.talent.lifecycle.service import (
    AuditedMiss,
    LifecycleAccessView,
    LifecycleCasePage,
    LifecycleCaseView,
    LifecycleDocumentView,
    LifecycleFileView,
    LifecycleItemInput,
    LifecycleMyTaskView,
    LifecycleOptionsView,
    LifecycleOverdueResult,
    LifecycleService,
    LifecycleSignInLink,
    LifecycleTaskView,
    LifecycleTemplateView,
)
from app.modules.talent.lifecycle.upload import LifecycleUpload, read_file_upload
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

router = APIRouter(prefix="/lifecycle", tags=["talent-lifecycle"])
CSRF = [Depends(csrf_protect)]
IDEMPOTENCY = Header(None, alias="Idempotency-Key", min_length=8, max_length=64)

READ = Permission.LIFECYCLE_READ
TASK = Permission.LIFECYCLE_TASK
MANAGE = Permission.LIFECYCLE_MANAGE

Kind = Literal["onboarding", "offboarding"]
Category = Literal["task", "document", "access_grant", "access_revoke"]
OwnerKind = Literal["hr", "manager", "self", "department"]
CaseStatus = Literal["draft", "pending_approval", "active", "completed", "cancelled", "rejected"]


def get_lifecycle(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> LifecycleService:
    return LifecycleService(
        LifecycleRepository(db),
        c.ports.core_hr(db),
        c.ports.employee_lifecycle(db),
        AccountDirectory(db),
        EventPublisher(db, c.clock),
        audit,
        c.clock,
        meta,
        sign_in=c.ports.account_admin(db, c.clock),
        provisioner=build_access_provisioner(c.settings, c.clock),
        max_attempts=c.settings.access_webhook_max_attempts,
    )


def _committing[T](db: Session, fn: Callable[[], T]) -> T:
    """Keep the ``access.denied`` audit row when the request ends with 403 or 404."""
    try:
        return fn()
    except (AuditedDenial, AuditedMiss):
        db.commit()
        raise


# --- Request bodies ---------------------------------------------------------------------


class LifecycleItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    category: Category = "task"
    owner_kind: OwnerKind = "hr"
    owner_department_id: int | None = Field(None, ge=1)
    offset_days: int = Field(0, ge=-90, le=365)
    system_key: str | None = Field(None, max_length=40)
    document_type: str | None = Field(None, max_length=40)

    def to_input(self) -> LifecycleItemInput:
        return LifecycleItemInput(
            self.title,
            self.category,
            self.owner_kind,
            self.owner_department_id,
            self.offset_days,
            self.system_key,
            self.document_type,
        )


class LifecycleTemplateCreateIn(BaseModel):
    kind: Kind
    name: str = Field(min_length=2, max_length=80)
    department_id: int | None = Field(None, ge=1)
    items: list[LifecycleItemIn] = Field(max_length=60)


class LifecycleTemplateUpdateIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    items: list[LifecycleItemIn] = Field(max_length=60)


class LifecycleCaseIn(BaseModel):
    kind: Kind
    employee_id: int = Field(ge=1)
    effective_date: date
    exit_reason: str | None = Field(None, max_length=20)


class LifecycleReasonIn(BaseModel):
    reason: str = Field(max_length=500)


class LifecycleTaskStatusIn(BaseModel):
    status: Literal["open", "done", "blocked", "skipped"]
    note: str = Field("", max_length=500)


class LifecycleAssignIn(BaseModel):
    """``assignee_employee_id`` null sends the task to the HR group."""

    assignee_employee_id: int | None = Field(None, ge=1)


class LifecycleDocumentStatusIn(BaseModel):
    status: Literal["missing", "received", "verified", "waived"]
    note: str = Field("", max_length=300)


# --- Options and templates ---------------------------------------------------------------


@router.get("/options", response_model=LifecycleOptionsView)
def options(
    _p: Principal = Depends(require(MANAGE)), svc: LifecycleService = Depends(get_lifecycle)
) -> LifecycleOptionsView:
    return svc.options()


@router.get("/templates", response_model=list[LifecycleTemplateView])
def list_templates(
    include_inactive: bool = Query(False),
    _p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> list[LifecycleTemplateView]:
    return svc.list_templates(include_inactive)


@router.post("/templates", response_model=LifecycleTemplateView, status_code=201, dependencies=CSRF)
def create_template(
    body: LifecycleTemplateCreateIn,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleTemplateView:
    return svc.create_template(
        p, body.kind, body.name, body.department_id, [i.to_input() for i in body.items]
    )


@router.put("/templates/{template_id}", response_model=LifecycleTemplateView, dependencies=CSRF)
def update_template(
    template_id: int,
    body: LifecycleTemplateUpdateIn,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleTemplateView:
    return svc.update_template(p, template_id, body.name, [i.to_input() for i in body.items])


# --- Cases ------------------------------------------------------------------------------


@router.get("/cases", response_model=LifecycleCasePage)
def list_cases(
    kind: Kind | None = None,
    status: CaseStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(READ)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCasePage:
    return svc.list_cases(p, kind, status, limit, offset)


@router.post("/cases", response_model=LifecycleCaseView, status_code=201, dependencies=CSRF)
def create_case(
    body: LifecycleCaseIn,
    response: Response,
    idempotency_key: str | None = IDEMPOTENCY,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    view, created = svc.create_case(
        p, body.kind, body.employee_id, body.effective_date, body.exit_reason, idempotency_key
    )
    if not created:
        response.status_code = 200
    return view


@router.get("/cases/{case_id}", response_model=LifecycleCaseView)
def get_case(
    case_id: int,
    db: Session = DB,
    p: Principal = Depends(require(READ)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    return _committing(db, lambda: svc.get_case(p, case_id))


@router.post("/cases/{case_id}/submit", response_model=LifecycleCaseView, dependencies=CSRF)
def submit_case(
    case_id: int,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    return svc.submit(p, case_id)


@router.post("/cases/{case_id}/approve", response_model=LifecycleCaseView, dependencies=CSRF)
def approve_case(
    case_id: int,
    db: Session = DB,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    """Approve (second HR user). In webhook mode the access requests are committed first, then
    sent (outbox): a crash in between leaves them for the worker or HR's retry."""
    view = _committing(db, lambda: svc.approve(p, case_id))
    db.commit()
    if svc.deliver_due(case_id=case_id):
        view = svc.get_case(p, case_id)
    return view


@router.post("/cases/{case_id}/reject", response_model=LifecycleCaseView, dependencies=CSRF)
def reject_case(
    case_id: int,
    body: LifecycleReasonIn,
    db: Session = DB,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    return _committing(db, lambda: svc.reject(p, case_id, body.reason))


@router.post("/cases/{case_id}/cancel", response_model=LifecycleCaseView, dependencies=CSRF)
def cancel_case(
    case_id: int,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    return svc.cancel(p, case_id)


@router.post("/cases/{case_id}/complete", response_model=LifecycleCaseView, dependencies=CSRF)
def complete_case(
    case_id: int,
    db: Session = DB,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleCaseView:
    return _committing(db, lambda: svc.complete(p, case_id))


@router.post(
    "/cases/{case_id}/sign-in",
    response_model=LifecycleSignInLink,
    dependencies=CSRF,
    responses={
        403: {"description": "Own case, or not HR"},
        409: {
            "description": "invalid_state, already_active, sign_in_closed, "
            "employee_not_active, account_exists or email_taken"
        },
    },
)
def issue_sign_in(
    case_id: int,
    db: Session = DB,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleSignInLink:
    """Create the joiner's PeopleOS sign-in, or a new activation link for it (HR).

    The sign-in starts inactive. The answer holds a one-time activation link (72 hours) that
    HR hands to the person; it is shown once and cannot be fetched again. A new link makes the
    previous one stop working.
    """
    return _committing(db, lambda: svc.issue_sign_in(p, case_id))


# --- Tasks, documents, access -----------------------------------------------------------


@router.get("/tasks/mine", response_model=list[LifecycleMyTaskView])
def my_tasks(
    include_closed: bool = Query(False),
    p: Principal = Depends(require(TASK)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> list[LifecycleMyTaskView]:
    return svc.my_tasks(p, include_closed)


@router.post("/tasks/{task_id}/status", response_model=LifecycleTaskView, dependencies=CSRF)
def set_task_status(
    task_id: int,
    body: LifecycleTaskStatusIn,
    db: Session = DB,
    p: Principal = Depends(require(TASK)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleTaskView:
    return _committing(db, lambda: svc.set_task_status(p, task_id, body.status, body.note))


@router.post("/tasks/{task_id}/assign", response_model=LifecycleTaskView, dependencies=CSRF)
def assign_task(
    task_id: int,
    body: LifecycleAssignIn,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleTaskView:
    return svc.assign_task(p, task_id, body.assignee_employee_id)


@router.post(
    "/documents/{document_id}/status", response_model=LifecycleDocumentView, dependencies=CSRF
)
def set_document_status(
    document_id: int,
    body: LifecycleDocumentStatusIn,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleDocumentView:
    return svc.set_document_status(p, document_id, body.status, body.note)


@router.post(
    "/access-requests/{request_id}/retry",
    response_model=LifecycleTaskView,
    dependencies=CSRF,
    responses={409: {"description": "case_not_active, not_retryable or not_due"}},
)
def retry_access_request(
    request_id: int,
    p: Principal = Depends(require(MANAGE)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> LifecycleTaskView:
    """HR sends a failed webhook access request again (same idempotency key). The body is
    empty: the address is the operator's configured URL, never one from a request."""
    return svc.retry_access(p, request_id)


FILE_RESPONSES: dict[int | str, dict[str, Any]] = {
    403: {"description": "Not the task holder, HR or the person's manager"},
    404: {"description": "Unknown item, or a case the caller cannot see"},
    409: {"description": "case_not_active or too_many_files"},
    413: {"description": "file_too_large (over 2 MB)"},
    422: {"description": "file_type, file_content, file_empty or multipart_required"},
}


@router.post(
    "/tasks/{task_id}/files",
    response_model=LifecycleFileView,
    status_code=201,
    dependencies=CSRF,
    responses=FILE_RESPONSES,
)
async def add_task_file(
    task_id: int,
    db: Session = DB,
    p: Principal = Depends(require(TASK)),
    svc: LifecycleService = Depends(get_lifecycle),
    upload: LifecycleUpload = Depends(read_file_upload),
) -> LifecycleFileView:
    """Attach a PDF, TXT, PNG or JPG file (2 MB at most) as ``multipart/form-data`` field
    ``file``. The type is checked from the first bytes, not from the name or header."""
    return _committing(
        db,
        lambda: svc.add_file(p, task_id=task_id, filename=upload.filename, data=upload.data),
    )


@router.post(
    "/documents/{document_id}/files",
    response_model=LifecycleFileView,
    status_code=201,
    dependencies=CSRF,
    responses=FILE_RESPONSES,
)
async def add_document_file(
    document_id: int,
    db: Session = DB,
    p: Principal = Depends(require(TASK)),
    svc: LifecycleService = Depends(get_lifecycle),
    upload: LifecycleUpload = Depends(read_file_upload),
) -> LifecycleFileView:
    """Attach a file to a document row. A missing document then counts as received."""
    return _committing(
        db,
        lambda: svc.add_file(
            p, document_id=document_id, filename=upload.filename, data=upload.data
        ),
    )


@router.get(
    "/files/{file_id}",
    response_class=Response,
    responses={200: {"description": "The file bytes"}, 403: {}, 404: {}},
)
def download_file(
    file_id: int,
    db: Session = DB,
    p: Principal = Depends(require(READ)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> Response:
    f = _committing(db, lambda: svc.read_file(p, file_id))
    return Response(
        content=f.content,
        media_type=f.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{f.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/files/{file_id}", status_code=204, dependencies=CSRF)
def delete_file(
    file_id: int,
    db: Session = DB,
    p: Principal = Depends(require(TASK)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> Response:
    _committing(db, lambda: svc.delete_file(p, file_id))
    return Response(status_code=204)


@router.get("/access", response_model=list[LifecycleAccessView])
def list_access(
    employee_id: int = Query(ge=1),
    db: Session = DB,
    p: Principal = Depends(require(READ)),
    svc: LifecycleService = Depends(get_lifecycle),
) -> list[LifecycleAccessView]:
    return _committing(db, lambda: svc.access_of(p, employee_id))


@router.post("/overdue/notify", response_model=LifecycleOverdueResult, dependencies=CSRF)
def notify_overdue(
    p: Principal = Depends(require(MANAGE)), svc: LifecycleService = Depends(get_lifecycle)
) -> LifecycleOverdueResult:
    return svc.notify_overdue(p)
