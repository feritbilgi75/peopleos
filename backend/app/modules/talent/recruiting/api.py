"""Module 2 recruitment and applicant tracking: HTTP API (presentation).

Routes sit under /api/v1/talent/recruiting. Each route checks the coarse permission with
``require(...)``. The service then applies the resource rule (HR, hiring manager, panelist).
Writes need the CSRF header. Create routes accept an ``Idempotency-Key`` header.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from email import policy as email_policy
from email.parser import BytesParser
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.talent.recruiting.repository import RecruitingRepository
from app.modules.talent.recruiting.screening import (
    MAX_CV_FILE_BYTES,
    CvFileRejected,
    CvFileTooLarge,
)
from app.modules.talent.recruiting.service import (
    ApplicationView,
    AuditedMiss,
    CandidateDetailView,
    CandidatePage,
    CandidateView,
    FeedbackView,
    InterviewMineView,
    InterviewView,
    KeywordInput,
    PipelineView,
    PositionOption,
    RecruitingService,
    RequisitionInput,
    RequisitionSummaryView,
    RequisitionView,
    ScreeningView,
    SkillInput,
    SkillOption,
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

router = APIRouter(prefix="/recruiting", tags=["talent-recruiting"])
T = TypeVar("T")

CSRF = [Depends(csrf_protect)]
IDEMPOTENCY = Header(None, alias="Idempotency-Key", min_length=8, max_length=64)
Stage = Literal["applied", "screening", "interview", "offer", "hired", "rejected", "withdrawn"]


def get_recruiting(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> RecruitingService:
    return RecruitingService(
        RecruitingRepository(db),
        c.ports.core_hr(db),
        c.ports.org(db),
        AccountDirectory(db),
        EventPublisher(db, c.clock),
        c.ports.hire_listener(db),
        audit,
        c.clock,
        meta,
    )


def _committing[T](db: Session, fn: Callable[[], T]) -> T:
    """Keep the ``access.denied`` audit row when the request ends with 403 or 404, and the
    ``application.cv_rejected`` row when a CV file is refused (422 or 413)."""
    try:
        return fn()
    except (AuditedDenial, AuditedMiss, CvFileRejected, CvFileTooLarge):
        db.commit()
        raise


# --- CV upload (multipart, standard library) ----------------------------------------------
# ``python-multipart`` is not a project dependency, so FastAPI's ``UploadFile`` is not
# available. The body is read with a hard size cap, then the one file part is taken out
# (same approach as the HRIS and workflow uploads; modules do not share code).

MAX_CV_BODY_BYTES = MAX_CV_FILE_BYTES + 16 * 1024  # boundaries and part headers


@dataclass
class CvUpload:
    filename: str | None
    data: bytes


async def read_cv_upload(request: Request) -> CvUpload:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise CvFileRejected("Send the file as multipart/form-data.", code="multipart_required")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_CV_BODY_BYTES:
        raise CvFileTooLarge("The file is larger than 2 MB.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_CV_BODY_BYTES:
            raise CvFileTooLarge("The file is larger than 2 MB.")
        chunks.append(chunk)
    head = b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode("latin-1", "replace")
    message = BytesParser(policy=email_policy.HTTP).parsebytes(
        head + b"\r\n\r\n" + b"".join(chunks)
    )
    if not message.is_multipart():
        raise CvFileRejected("The upload is not valid multipart data.", code="multipart_invalid")
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        if filename is not None or name == "file":
            raw = part.get_payload(decode=True)
            return CvUpload(filename, raw if isinstance(raw, bytes) else b"")
    raise CvFileRejected("Choose a file to upload.", code="file_missing")


# --- Request bodies ---------------------------------------------------------------------


class SkillIn(BaseModel):
    skill_key: str = Field(min_length=1, max_length=40)
    min_level: int = Field(1, ge=1, le=5)
    weight: int = Field(3, ge=1, le=5)
    required: bool = False


class KeywordIn(BaseModel):
    term: str = Field(min_length=2, max_length=60)
    weight: int = Field(2, ge=1, le=5)


class RequisitionIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    department_id: int = Field(ge=1)
    position_id: int | None = Field(None, ge=1)
    hiring_manager_employee_id: int = Field(ge=1)
    headcount: int = Field(ge=1, le=50)
    visibility: Literal["external", "internal", "both"] = "external"
    skills: list[SkillIn] = Field(min_length=1, max_length=12)
    keywords: list[KeywordIn] = Field(default_factory=list, max_length=20)

    def to_input(self) -> RequisitionInput:
        return RequisitionInput(
            title=self.title,
            department_id=self.department_id,
            hiring_manager_employee_id=self.hiring_manager_employee_id,
            headcount=self.headcount,
            skills=[
                SkillInput(s.skill_key, s.min_level, s.weight, s.required) for s in self.skills
            ],
            keywords=[KeywordInput(k.term, k.weight) for k in self.keywords],
            position_id=self.position_id,
            visibility=self.visibility,
        )


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class StatusIn(BaseModel):
    status: Literal["open", "on_hold", "closed", "cancelled"]


class CandidateIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    source: Literal["referral", "job_board", "agency", "internal", "other"] = "other"


class ApplicationIn(BaseModel):
    candidate_id: int = Field(ge=1)
    requisition_id: int = Field(ge=1)
    cv_text: str = Field(
        "",
        max_length=20_000,
        description="Plain text. A CV file can be uploaded afterwards to /applications/{id}/cv.",
    )


class CvTextIn(BaseModel):
    cv_text: str = Field(max_length=20_000)


class StageIn(BaseModel):
    stage: Stage
    reason: str | None = Field(None, max_length=500)


class InterviewIn(BaseModel):
    kind: Literal["screening_call", "technical", "panel", "culture"]
    scheduled_at: datetime
    duration_min: int = Field(45, ge=15, le=240)
    panelist_employee_ids: list[int] = Field(min_length=1, max_length=5)


class FeedbackIn(BaseModel):
    ratings: dict[str, int] = Field(
        description="technical, communication, collaboration and motivation, each 1 to 5."
    )
    recommendation: Literal["strong_yes", "yes", "no", "strong_no"]
    notes: str = Field("", max_length=2000)


class DecisionIn(BaseModel):
    outcome: Literal["hire", "reject"]
    reason: str = Field(min_length=3, max_length=1000)
    start_date: date | None = None


# --- Lookups ----------------------------------------------------------------------------


@router.get("/skills", response_model=list[SkillOption])
def skills(
    _: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
) -> list[SkillOption]:
    return svc.skill_options()


@router.get("/positions", response_model=list[PositionOption])
def positions(
    department_id: int | None = Query(None, ge=1),
    _: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
) -> list[PositionOption]:
    return svc.position_options(department_id)


# --- Requisitions -----------------------------------------------------------------------


@router.get("/requisitions", response_model=list[RequisitionSummaryView])
def list_requisitions(
    status: str | None = Query(None, max_length=12),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
) -> list[RequisitionSummaryView]:
    return svc.list_requisitions(p, status)


@router.post("/requisitions", response_model=RequisitionView, status_code=201, dependencies=CSRF)
def create_requisition(
    body: RequisitionIn,
    response: Response,
    idempotency_key: str | None = IDEMPOTENCY,
    p: Principal = Depends(require(Permission.RECRUIT_REQUISITION_CREATE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    view, created = _committing(
        db, lambda: svc.create_requisition(p, body.to_input(), idempotency_key)
    )
    if not created:
        response.status_code = 200
    return view


@router.get("/requisitions/{req_id}", response_model=RequisitionView)
def get_requisition(
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.get_requisition(p, req_id))


@router.patch("/requisitions/{req_id}", response_model=RequisitionView, dependencies=CSRF)
def update_requisition(
    body: RequisitionIn,
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_REQUISITION_CREATE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.update_requisition(p, req_id, body.to_input()))


@router.post("/requisitions/{req_id}/submit", response_model=RequisitionView, dependencies=CSRF)
def submit_requisition(
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_REQUISITION_CREATE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.submit_requisition(p, req_id))


@router.post("/requisitions/{req_id}/approve", response_model=RequisitionView, dependencies=CSRF)
def approve_requisition(
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.approve_requisition(p, req_id))


@router.post("/requisitions/{req_id}/reject", response_model=RequisitionView, dependencies=CSRF)
def reject_requisition(
    body: ReasonIn,
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.reject_requisition(p, req_id, body.reason))


@router.post("/requisitions/{req_id}/status", response_model=RequisitionView, dependencies=CSRF)
def set_status(
    body: StatusIn,
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> RequisitionView:
    return _committing(db, lambda: svc.set_requisition_status(p, req_id, body.status))


@router.get("/requisitions/{req_id}/pipeline", response_model=PipelineView)
def pipeline(
    req_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> PipelineView:
    return _committing(db, lambda: svc.pipeline_board(p, req_id))


# --- Candidates -------------------------------------------------------------------------


@router.get("/candidates", response_model=CandidatePage)
def list_candidates(
    q: str | None = Query(None, max_length=100),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    retention: Literal["ended"] | None = Query(
        None, description="'ended': only candidates past their retention date, not erased."
    ),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
) -> CandidatePage:
    return svc.list_candidates(p, q, limit, offset, retention_ended=retention == "ended")


@router.post("/candidates", response_model=CandidateView, status_code=201, dependencies=CSRF)
def create_candidate(
    body: CandidateIn,
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
) -> CandidateView:
    return svc.create_candidate(p, body.display_name, body.email, body.source)


@router.get("/candidates/{candidate_id}", response_model=CandidateDetailView)
def get_candidate(
    candidate_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> CandidateDetailView:
    return _committing(db, lambda: svc.get_candidate(p, candidate_id))


@router.post(
    "/candidates/{candidate_id}/erase", response_model=CandidateDetailView, dependencies=CSRF
)
def erase_candidate(
    candidate_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> CandidateDetailView:
    """Erase the candidate's personal data. Cannot be undone. Hired candidates get 409."""
    return _committing(db, lambda: svc.erase_candidate(p, candidate_id))


# --- Applications -----------------------------------------------------------------------


@router.post("/applications", response_model=ApplicationView, status_code=201, dependencies=CSRF)
def create_application(
    body: ApplicationIn,
    response: Response,
    idempotency_key: str | None = IDEMPOTENCY,
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
) -> ApplicationView:
    view, created = svc.create_application(
        p, body.candidate_id, body.requisition_id, body.cv_text, idempotency_key
    )
    if not created:
        response.status_code = 200
    return view


@router.get("/applications/{app_id}", response_model=ApplicationView)
def get_application(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ApplicationView:
    return _committing(db, lambda: svc.get_application(p, app_id))


@router.post("/applications/{app_id}/screen", response_model=ScreeningView, dependencies=CSRF)
def screen_application(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ScreeningView:
    return _committing(db, lambda: svc.screen(p, app_id))


@router.post(
    "/applications/{app_id}/cv",
    response_model=ApplicationView,
    status_code=201,
    dependencies=CSRF,
    responses={413: {"description": "File larger than 2 MB"}},
)
def upload_cv(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
    upload: CvUpload = Depends(read_cv_upload),
) -> ApplicationView:
    """Upload a .txt or text-based .pdf CV (2 MB, 20 pages, no OCR). HR or the requisition's
    hiring manager. The extracted text replaces ``cv_text``; screen again to score it."""
    return _committing(db, lambda: svc.upload_cv(p, app_id, upload.filename, upload.data))


@router.get(
    "/applications/{app_id}/cv",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, "text/plain": {}}}},
)
def download_cv(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> Response:
    f = _committing(db, lambda: svc.download_cv(p, app_id))
    return Response(
        content=f.data,
        media_type=f.content_type if f.content_type == "application/pdf" else "text/plain",
        headers={
            "Content-Disposition": f'attachment; filename="{f.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/applications/{app_id}/cv", response_model=ApplicationView, dependencies=CSRF)
def delete_cv(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ApplicationView:
    """Delete the stored CV file. The text stays until it is corrected or cleared."""
    return _committing(db, lambda: svc.delete_cv(p, app_id))


@router.put("/applications/{app_id}/cv-text", response_model=ApplicationView, dependencies=CSRF)
def update_cv_text(
    body: CvTextIn,
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ApplicationView:
    """Correct the CV text (for example after extraction). Screen again to rescore."""
    return _committing(db, lambda: svc.update_cv_text(p, app_id, body.cv_text))


@router.post("/applications/{app_id}/stage", response_model=ApplicationView, dependencies=CSRF)
def move_stage(
    body: StageIn,
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ApplicationView:
    return _committing(db, lambda: svc.move_stage(p, app_id, body.stage, body.reason))


@router.post(
    "/applications/{app_id}/interviews",
    response_model=InterviewView,
    status_code=201,
    dependencies=CSRF,
)
def schedule_interview(
    body: InterviewIn,
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> InterviewView:
    return _committing(
        db,
        lambda: svc.schedule_interview(
            p, app_id, body.kind, body.scheduled_at, body.duration_min, body.panelist_employee_ids
        ),
    )


@router.get("/applications/{app_id}/feedback", response_model=list[FeedbackView])
def application_feedback(
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_READ)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> list[FeedbackView]:
    return _committing(db, lambda: svc.list_feedback(p, app_id))


@router.post("/applications/{app_id}/decision", response_model=ApplicationView, dependencies=CSRF)
def decide(
    body: DecisionIn,
    app_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_DECIDE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> ApplicationView:
    return _committing(
        db, lambda: svc.decide(p, app_id, body.outcome, body.reason, body.start_date)
    )


# --- Interviews -------------------------------------------------------------------------


@router.get("/interviews/mine", response_model=list[InterviewMineView])
def my_interviews(
    p: Principal = Depends(require(Permission.RECRUIT_INTERVIEW)),
    svc: RecruitingService = Depends(get_recruiting),
) -> list[InterviewMineView]:
    return svc.my_interviews(p)


@router.post(
    "/interviews/{interview_id}/feedback",
    response_model=FeedbackView,
    status_code=201,
    dependencies=CSRF,
)
def submit_feedback(
    body: FeedbackIn,
    interview_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_INTERVIEW)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> FeedbackView:
    return _committing(
        db,
        lambda: svc.submit_feedback(p, interview_id, body.ratings, body.recommendation, body.notes),
    )


@router.post("/interviews/{interview_id}/cancel", response_model=InterviewView, dependencies=CSRF)
def cancel_interview(
    interview_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.RECRUIT_MANAGE)),
    svc: RecruitingService = Depends(get_recruiting),
    db: Session = DB,
) -> InterviewView:
    return _committing(db, lambda: svc.cancel_interview(p, interview_id))
