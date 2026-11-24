"""HR Copilot and policy knowledge-base HTTP API (FR-AI-001…006)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.core.exceptions import RateLimited
from app.modules.experience.copilot.service import CopilotService, MessageView, PolicyView
from app.modules.experience.deps import get_copilot
from app.modules.experience.support import committing_denials
from app.platform.identity.deps import DB, csrf_protect, get_container, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(tags=["copilot"])


class CitationOut(BaseModel):
    ref: int
    chunk_id: int
    document_key: str
    document_title: str
    heading: str
    version: int


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    intent: str | None
    provider: str | None
    citations: list[CitationOut]
    refused: bool
    fallback: bool
    created_at: datetime


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    conversation_id: int | None = Field(None, ge=1)


class AskOut(BaseModel):
    conversation_id: int
    message: MessageOut


class ConversationOut(BaseModel):
    id: int
    title: str
    updated_at: datetime


class PolicyOut(BaseModel):
    key: str
    version: int
    title: str
    category: str
    visibility: str
    summary: str
    published_at: datetime
    body: str | None = None


class PolicyIn(BaseModel):
    key: str = Field(min_length=2, max_length=60)
    title: str = Field(min_length=3, max_length=120)
    category: Literal[
        "leave", "payroll", "benefits", "workplace", "onboarding", "conduct", "management"
    ]
    visibility: Literal["all", "managers", "hr"]
    summary: str = Field("", max_length=300)
    body: str = Field(min_length=20, max_length=20_000)


def _msg(m: MessageView) -> MessageOut:
    return MessageOut(**{**m.__dict__, "citations": [CitationOut(**c) for c in m.citations]})


def _policy(v: PolicyView) -> PolicyOut:
    return PolicyOut(**v.__dict__)


@router.post("/copilot/ask", response_model=AskOut, dependencies=[Depends(csrf_protect)])
def ask(
    body: AskIn,
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: CopilotService = Depends(get_copilot),
    c: Container = Depends(get_container),
) -> AskOut:
    if not c.copilot_limiter.allow(f"user:{p.user_id}"):
        raise RateLimited("You are asking very quickly. Wait a minute and try again.")
    conv_id, msg = svc.ask(p, body.question, body.conversation_id)
    return AskOut(conversation_id=conv_id, message=_msg(msg))


@router.get("/copilot/conversations", response_model=list[ConversationOut])
def conversations(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: CopilotService = Depends(get_copilot),
) -> list[ConversationOut]:
    return [ConversationOut(**c.__dict__) for c in svc.conversations(p)]


@router.get("/copilot/conversations/{conversation_id}", response_model=list[MessageOut])
def conversation(
    conversation_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: CopilotService = Depends(get_copilot),
) -> list[MessageOut]:
    return [_msg(m) for m in svc.messages(p, conversation_id)]


@router.get("/policies", response_model=list[PolicyOut])
def policies(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: CopilotService = Depends(get_copilot),
) -> list[PolicyOut]:
    return [_policy(v) for v in svc.policies(p)]


@router.get("/policies/{key}", response_model=PolicyOut)
def policy(
    key: str = Path(max_length=60),
    version: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    svc: CopilotService = Depends(get_copilot),
    db: Session = DB,
) -> PolicyOut:
    return _policy(committing_denials(db, lambda: svc.policy(p, key, version)))


@router.get("/policies/{key}/versions", response_model=list[PolicyOut])
def policy_versions(
    key: str = Path(max_length=60),
    _: Principal = Depends(require(Permission.POLICY_MANAGE)),
    svc: CopilotService = Depends(get_copilot),
) -> list[PolicyOut]:
    return [_policy(v) for v in svc.versions(key)]


@router.post(
    "/policies", response_model=PolicyOut, status_code=201, dependencies=[Depends(csrf_protect)]
)
def publish_policy(
    body: PolicyIn,
    p: Principal = Depends(require(Permission.POLICY_MANAGE)),
    svc: CopilotService = Depends(get_copilot),
) -> PolicyOut:
    return _policy(svc.publish_policy(p, **body.model_dump()))
