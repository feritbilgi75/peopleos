"""In-app notification inbox (FR-WORKFLOW-005). Users only ever see their own rows."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.platform.identity.deps import DB, csrf_protect, current_principal, get_container
from app.platform.identity.permissions import Principal
from app.platform.notifications.service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


def get_notifications(
    db: Session = DB, container: Container = Depends(get_container)
) -> NotificationService:
    return NotificationService(db, container.clock)


class NotificationOut(BaseModel):
    id: int
    title: str
    body: str
    link: str | None
    created_at: datetime
    read: bool


class NotificationInbox(BaseModel):
    items: list[NotificationOut]
    unread: int


class MarkRead(BaseModel):
    ids: list[int] | None = Field(None, max_length=100, description="Omit to mark all as read.")


@router.get("", response_model=NotificationInbox)
def list_notifications(
    principal: Principal = Depends(current_principal),
    svc: NotificationService = Depends(get_notifications),
) -> NotificationInbox:
    items = svc.list_for(principal.user_id)
    return NotificationInbox(
        items=[NotificationOut(**n.__dict__) for n in items],
        unread=svc.unread_count(principal.user_id),
    )


@router.post("/read", dependencies=[Depends(csrf_protect)])
def mark_read(
    body: MarkRead,
    principal: Principal = Depends(current_principal),
    svc: NotificationService = Depends(get_notifications),
) -> dict[str, int]:
    return {"updated": svc.mark_read(principal.user_id, body.ids)}
