"""Audit HTTP API — read-only, auditor role (FR-PLAT-004).

Kept outside the `audit` package: `identity` depends on `audit` (to record events), and
this router depends on `identity` (to authenticate), so placing it inside `audit` would
create a package cycle (caught by tests/architecture)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.platform.audit.service import AuditService
from app.platform.identity.deps import get_audit, require
from app.platform.identity.permissions import Permission

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditEventOut(BaseModel):
    id: int
    occurred_at: datetime
    event_type: str
    outcome: str
    actor_user_id: int | None
    actor_label: str | None
    target: str | None
    request_id: str | None
    details: dict


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int


class ChainVerificationOut(BaseModel):
    valid: bool
    checked: int
    broken_at_event_id: int | None


@router.get("/events", response_model=AuditPage)
def list_events(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    event_type: str | None = Query(None, max_length=64),
    actor_user_id: int | None = None,
    since: datetime | None = None,
    _=Depends(require(Permission.AUDIT_READ)),
    audit: AuditService = Depends(get_audit),
) -> AuditPage:
    rows, total = audit.list(
        limit=limit,
        offset=offset,
        event_type=event_type,
        actor_user_id=actor_user_id,
        since=since,
    )
    return AuditPage(
        items=[AuditEventOut.model_validate(r, from_attributes=True) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/verify", response_model=ChainVerificationOut)
def verify(
    _=Depends(require(Permission.AUDIT_READ)), audit: AuditService = Depends(get_audit)
) -> ChainVerificationOut:
    v = audit.verify_chain()
    return ChainVerificationOut(
        valid=v.valid, checked=v.checked, broken_at_event_id=v.broken_at_event_id
    )
