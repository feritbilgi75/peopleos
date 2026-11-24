"""Engagement HTTP API (FR-ENGAGE-001…006)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.experience.deps import get_engagement
from app.modules.experience.engagement.service import (
    EngagementService,
    GroupResult,
    SurveyView,
)
from app.modules.experience.support import committing_denials
from app.platform.identity.deps import DB, csrf_protect, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/engagement", tags=["engagement"])


class QuestionOut(BaseModel):
    id: int
    ordinal: int
    kind: str
    prompt: str


class SurveyOut(BaseModel):
    id: int
    title: str
    description: str
    anonymous: bool
    status: str
    audience: str
    questions: list[QuestionOut]
    responded: bool
    responses: int | None
    opened_at: datetime | None
    closed_at: datetime | None


class QuestionIn(BaseModel):
    kind: Literal["scale", "text"]
    prompt: str = Field(min_length=3, max_length=300)


class SurveyIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field("", max_length=500)
    anonymous: bool = True
    audience_department_id: int | None = Field(None, ge=1)
    questions: list[QuestionIn] = Field(min_length=1, max_length=15)


class StatusIn(BaseModel):
    status: Literal["open", "closed"]


class ResponseIn(BaseModel):
    """Question id → answer (1–5 for scale questions, text for written ones)."""

    answers: dict[int, int | str] = Field(max_length=15)


class GroupOut(BaseModel):
    label: str
    responses: int | None
    suppressed: bool
    questions: list[dict[str, Any]]


class ResultsOut(BaseModel):
    survey: SurveyOut
    min_group_size: int
    overall: GroupOut
    departments: list[GroupOut]


class FeedbackOut(BaseModel):
    survey_title: str
    question: str
    text: str
    sentiment: str


class RecognitionIn(BaseModel):
    to_employee_id: int = Field(ge=1)
    value: Literal["teamwork", "customer_focus", "ownership", "learning", "integrity"]
    message: str = Field(min_length=3, max_length=500)


class RecognitionOut(BaseModel):
    id: int
    from_name: str
    to_employee_id: int
    to_name: str
    value: str
    message: str
    created_at: datetime


def _survey(v: SurveyView) -> SurveyOut:
    return SurveyOut(
        **{**v.__dict__, "questions": [QuestionOut(**q.__dict__) for q in v.questions]}
    )


def _group(g: GroupResult) -> GroupOut:
    return GroupOut(**g.__dict__)


@router.get("/surveys", response_model=list[SurveyOut])
def surveys(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: EngagementService = Depends(get_engagement),
) -> list[SurveyOut]:
    return [_survey(s) for s in svc.surveys(p)]


@router.get("/surveys/{survey_id}", response_model=SurveyOut)
def survey(
    survey_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: EngagementService = Depends(get_engagement),
) -> SurveyOut:
    return _survey(svc.survey(p, survey_id))


@router.post(
    "/surveys", response_model=SurveyOut, status_code=201, dependencies=[Depends(csrf_protect)]
)
def create_survey(
    body: SurveyIn,
    p: Principal = Depends(require(Permission.ENGAGEMENT_MANAGE)),
    svc: EngagementService = Depends(get_engagement),
) -> SurveyOut:
    return _survey(
        svc.create_survey_view(
            p,
            title=body.title,
            description=body.description,
            anonymous=body.anonymous,
            audience_department_id=body.audience_department_id,
            questions=[q.model_dump() for q in body.questions],
        )
    )


@router.post(
    "/surveys/{survey_id}/status", response_model=SurveyOut, dependencies=[Depends(csrf_protect)]
)
def set_status(
    body: StatusIn,
    survey_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ENGAGEMENT_MANAGE)),
    svc: EngagementService = Depends(get_engagement),
) -> SurveyOut:
    return _survey(svc.set_status_view(p, survey_id, body.status))


@router.post(
    "/surveys/{survey_id}/responses", status_code=204, dependencies=[Depends(csrf_protect)]
)
def respond(
    body: ResponseIn,
    survey_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: EngagementService = Depends(get_engagement),
) -> None:
    svc.respond(p, survey_id, dict(body.answers))


@router.get("/surveys/{survey_id}/results", response_model=ResultsOut)
def results(
    survey_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.ENGAGEMENT_REPORT)),
    svc: EngagementService = Depends(get_engagement),
    db: Session = DB,
) -> ResultsOut:
    r = committing_denials(db, lambda: svc.results(p, survey_id))
    return ResultsOut(
        survey=_survey(r.survey),
        min_group_size=r.min_group_size,
        overall=_group(r.overall),
        departments=[_group(g) for g in r.departments],
    )


@router.get("/feedback", response_model=list[FeedbackOut])
def feedback(
    survey_id: int | None = Query(None, ge=1),
    _: Principal = Depends(require(Permission.ENGAGEMENT_MANAGE)),
    svc: EngagementService = Depends(get_engagement),
) -> list[FeedbackOut]:
    return [FeedbackOut(**f.__dict__) for f in svc.feedback(survey_id)]


@router.get("/recognition", response_model=list[RecognitionOut])
def recognition_feed(
    _: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: EngagementService = Depends(get_engagement),
) -> list[RecognitionOut]:
    return [RecognitionOut(**r.__dict__) for r in svc.recognition_feed()]


@router.post(
    "/recognition",
    response_model=RecognitionOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def recognise(
    body: RecognitionIn,
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: EngagementService = Depends(get_engagement),
) -> RecognitionOut:
    return RecognitionOut(
        **svc.recognise(p, body.to_employee_id, body.value, body.message).__dict__
    )
