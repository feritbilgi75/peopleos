"""Workflow engine HTTP API (FR-WORKFLOW-001…009)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.experience.deps import get_workflows
from app.modules.experience.support import AuditedDenial, committing_denials
from app.modules.experience.workflows.documents import DocumentRejected, DocumentTooLarge
from app.modules.experience.workflows.service import (
    DefinitionInput,
    DefinitionView,
    DocumentView,
    InboxItem,
    InstanceDetail,
    InstanceView,
    WorkflowService,
)
from app.modules.experience.workflows.state_machine import Action
from app.modules.experience.workflows.upload import ParsedFile, read_file
from app.platform.identity.deps import DB, csrf_protect, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/workflows", tags=["workflows"])


class FieldOut(BaseModel):
    name: str
    label: str
    type: str
    required: bool
    options: list[str] | None = None


class StepOut(BaseModel):
    position: int
    name: str
    assignee: str
    assignee_label: str


class TeamOut(BaseModel):
    code: str
    name: str
    approvers: int


class RequestDocumentFieldOut(BaseModel):
    name: str
    label: str
    value: str


class RequestDocumentOut(BaseModel):
    id: int
    filename: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime
    uploaded_by: str
    kind: str
    kind_label: str
    suggested_kind: str
    matched_keywords: list[str]
    fields: list[RequestDocumentFieldOut]
    suggested_fields: list[RequestDocumentFieldOut]
    review_status: Literal["suggested", "confirmed", "corrected"]
    reviewed_by: str | None
    reviewed_at: datetime | None


class RequestDocumentFieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    value: str = Field(max_length=80)


class RequestDocumentReviewIn(BaseModel):
    kind: Literal["medical_report", "expense_receipt", "contract", "other"]
    fields: list[RequestDocumentFieldIn] = Field(default_factory=list, max_length=12)


class DefinitionOut(BaseModel):
    id: int
    key: str
    version: int
    name: str
    description: str
    category: str
    fields: list[FieldOut]
    steps: list[StepOut]
    fulfilment_group: str | None
    fulfilment_name: str | None


class FieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=80)
    type: Literal["text", "textarea", "date", "number", "select"]
    required: bool = True
    options: list[str] = Field(default_factory=list, max_length=20)


class StepIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    assignee: str = Field(
        pattern=r"^(manager|hr|hr_admin|dept:[A-Z0-9]{2,16})$",
        description="manager, hr, hr_admin, or dept:<department code> for a department's queue.",
    )


class DefinitionIn(BaseModel):
    key: str | None = Field(None, max_length=40, description="Omit to create a new request type.")
    name: str = Field(min_length=3, max_length=80)
    description: str = Field("", max_length=300)
    category: Literal["leave", "document", "onboarding", "general"]
    fields: list[FieldIn] = Field(max_length=20)
    steps: list[StepIn] = Field(min_length=1, max_length=6)
    fulfilment_group: Literal["hr", "hr_admin"] | None = None
    fulfilment_name: str | None = Field(None, max_length=80)


class InstanceOut(BaseModel):
    id: int
    definition_key: str
    definition_name: str
    category: str
    title: str
    state: str
    requester_name: str
    created_at: datetime
    updated_at: datetime
    current_task: str | None


class TaskOut(BaseModel):
    id: int
    kind: str
    position: int
    name: str
    assignee_label: str
    status: str
    decided_by: str | None
    decided_at: datetime | None
    comment: str | None


class HistoryOut(BaseModel):
    from_state: str | None
    to_state: str
    action: str
    actor: str
    comment: str | None
    at: datetime


class InstanceDetailOut(BaseModel):
    instance: InstanceOut
    payload: dict[str, Any]
    fields: list[FieldOut]
    tasks: list[TaskOut]
    history: list[HistoryOut]
    my_task_id: int | None
    can_cancel: bool
    can_view_documents: bool
    can_add_documents: bool
    can_review_documents: bool


class InboxItemOut(BaseModel):
    task_id: int
    task_name: str
    kind: str
    instance: InstanceOut
    waiting_since: datetime


class InstancePage(BaseModel):
    items: list[InstanceOut]
    total: int
    limit: int
    offset: int


class SubmitIn(BaseModel):
    definition_key: str = Field(min_length=1, max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)


class DecisionIn(BaseModel):
    action: Literal["approve", "reject", "complete"]
    comment: str | None = Field(None, max_length=500)


class CancelIn(BaseModel):
    reason: str | None = Field(None, max_length=500)


def _definition(d: DefinitionView) -> DefinitionOut:
    return DefinitionOut(
        id=d.id,
        key=d.key,
        version=d.version,
        name=d.name,
        description=d.description,
        category=d.category,
        fields=[FieldOut(**f) for f in d.fields],
        steps=[StepOut(**s.__dict__) for s in d.steps],
        fulfilment_group=d.fulfilment_group,
        fulfilment_name=d.fulfilment_name,
    )


def _instance(v: InstanceView) -> InstanceOut:
    return InstanceOut(**v.__dict__)


def _detail(d: InstanceDetail) -> InstanceDetailOut:
    return InstanceDetailOut(
        instance=_instance(d.instance),
        payload=d.payload,
        fields=[FieldOut(**f) for f in d.fields],
        tasks=[TaskOut(**t.__dict__) for t in d.tasks],
        history=[HistoryOut(**h.__dict__) for h in d.history],
        my_task_id=d.my_task_id,
        can_cancel=d.can_cancel,
        can_view_documents=d.can_view_documents,
        can_add_documents=d.can_add_documents,
        can_review_documents=d.can_review_documents,
    )


def _document(d: DocumentView) -> RequestDocumentOut:
    return RequestDocumentOut(
        **{
            **d.__dict__,
            "fields": [RequestDocumentFieldOut(**f.__dict__) for f in d.fields],
            "suggested_fields": [RequestDocumentFieldOut(**f.__dict__) for f in d.suggested_fields],
        }
    )


def _committing_rejections[T](db: Session, fn: Callable[[], T]) -> T:
    """Keep the ``access.denied`` or ``workflow.document_rejected`` audit row of a refused
    upload: commit it before the error response (the request would otherwise roll back)."""
    try:
        return fn()
    except (AuditedDenial, DocumentRejected, DocumentTooLarge):
        db.commit()
        raise


def _inbox(i: InboxItem) -> InboxItemOut:
    return InboxItemOut(
        task_id=i.task_id,
        task_name=i.task_name,
        kind=i.kind,
        instance=_instance(i.instance),
        waiting_since=i.waiting_since,
    )


@router.get("/definitions", response_model=list[DefinitionOut])
def list_definitions(
    _: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
) -> list[DefinitionOut]:
    return [_definition(d) for d in svc.definitions()]


@router.post(
    "/definitions",
    response_model=DefinitionOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def save_definition(
    body: DefinitionIn,
    p: Principal = Depends(require(Permission.WORKFLOW_ADMIN)),
    svc: WorkflowService = Depends(get_workflows),
) -> DefinitionOut:
    data = DefinitionInput(
        key=body.key,
        name=body.name,
        description=body.description,
        category=body.category,
        fields=[f.model_dump(exclude_defaults=False) for f in body.fields],
        steps=[s.model_dump() for s in body.steps],
        fulfilment_group=body.fulfilment_group,
        fulfilment_name=body.fulfilment_name,
    )
    return _definition(svc.save_definition(p, data))


@router.delete("/definitions/{key}", status_code=204, dependencies=[Depends(csrf_protect)])
def retire_definition(
    key: str = Path(max_length=40),
    p: Principal = Depends(require(Permission.WORKFLOW_ADMIN)),
    svc: WorkflowService = Depends(get_workflows),
) -> Response:
    svc.deactivate_definition(p, key)
    return Response(status_code=204)


@router.post(
    "/requests",
    response_model=InstanceOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def submit_request(
    body: SubmitIn,
    response: Response,
    idempotency_key: str | None = Header(
        None, alias="Idempotency-Key", min_length=8, max_length=64
    ),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
) -> InstanceOut:
    view, created = svc.submit(p, body.definition_key, body.payload, idempotency_key)
    if not created:
        response.status_code = 200  # replay of an earlier submission with the same key
    return _instance(view)


@router.get("/requests/mine", response_model=list[InstanceOut])
def my_requests(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
) -> list[InstanceOut]:
    return [_instance(v) for v in svc.my_requests(p)]


@router.get("/requests", response_model=InstancePage)
def all_requests(
    state: str | None = Query(None, max_length=24),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    _: Principal = Depends(require(Permission.WORKFLOW_READ_ALL)),
    svc: WorkflowService = Depends(get_workflows),
) -> InstancePage:
    items, total = svc.all_requests(state=state, limit=limit, offset=offset)
    return InstancePage(
        items=[_instance(v) for v in items], total=total, limit=limit, offset=offset
    )


@router.get("/requests/{instance_id}", response_model=InstanceDetailOut)
def request_detail(
    instance_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> InstanceDetailOut:
    return _detail(committing_denials(db, lambda: svc.detail(p, instance_id)))


@router.post(
    "/requests/{instance_id}/cancel",
    response_model=InstanceOut,
    dependencies=[Depends(csrf_protect)],
)
def cancel_request(
    body: CancelIn,
    instance_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> InstanceOut:
    return _instance(committing_denials(db, lambda: svc.cancel(p, instance_id, body.reason)))


@router.get("/teams", response_model=list[TeamOut])
def teams(
    _: Principal = Depends(require(Permission.WORKFLOW_ADMIN)),
    svc: WorkflowService = Depends(get_workflows),
) -> list[TeamOut]:
    """Department queues a builder step can be routed to (FR-WORKFLOW-013)."""
    return [TeamOut(**t.__dict__) for t in svc.teams()]


@router.post(
    "/requests/{instance_id}/documents",
    response_model=RequestDocumentOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
    responses={413: {"description": "File larger than 2 MB"}},
)
async def add_document(
    instance_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
    upload: ParsedFile = Depends(read_file),
) -> RequestDocumentOut:
    """Attach a .txt, .csv or text-based .pdf file (no OCR); PeopleOS suggests its kind and
    key values with fixed rules, and an approver verifies them (FR-WORKFLOW-012)."""
    return _document(
        _committing_rejections(
            db, lambda: svc.add_document(p, instance_id, upload.filename, upload.data)
        )
    )


@router.get("/requests/{instance_id}/documents", response_model=list[RequestDocumentOut])
def list_documents(
    instance_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> list[RequestDocumentOut]:
    return [_document(d) for d in committing_denials(db, lambda: svc.documents(p, instance_id))]


@router.get("/documents/{document_id}/content")
def document_content(
    document_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> Response:
    doc = committing_denials(db, lambda: svc.document_content(p, document_id))
    return Response(
        content=doc.content,
        media_type=(
            doc.content_type
            if doc.content_type == "application/pdf"
            else f"{doc.content_type}; charset=utf-8"
        ),
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/documents/{document_id}/review",
    response_model=RequestDocumentOut,
    dependencies=[Depends(csrf_protect)],
)
def review_document(
    body: RequestDocumentReviewIn,
    document_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.WORKFLOW_APPROVE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> RequestDocumentOut:
    """An approver confirms or corrects the suggested reading."""
    fields = [f.model_dump() for f in body.fields]
    return _document(
        committing_denials(db, lambda: svc.review_document(p, document_id, body.kind, fields))
    )


@router.get("/inbox", response_model=list[InboxItemOut])
def inbox(
    p: Principal = Depends(require(Permission.WORKFLOW_APPROVE)),
    svc: WorkflowService = Depends(get_workflows),
) -> list[InboxItemOut]:
    return [_inbox(i) for i in svc.inbox(p)]


@router.post(
    "/tasks/{task_id}/decision",
    response_model=InstanceOut,
    dependencies=[Depends(csrf_protect)],
)
def decide(
    body: DecisionIn,
    task_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.WORKFLOW_APPROVE)),
    svc: WorkflowService = Depends(get_workflows),
    db: Session = DB,
) -> InstanceOut:
    return _instance(
        committing_denials(db, lambda: svc.decide(p, task_id, Action(body.action), body.comment))
    )
