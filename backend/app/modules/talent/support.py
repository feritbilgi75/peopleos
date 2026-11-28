"""talent: deny and record helpers (same shape as experience/support.py).

Module 2 may not import Module 4, so the helpers are repeated here. Slices use them
to write ``access.denied`` evidence and success events to the audit log.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import PermissionDenied
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal


class AuditedDenial(PermissionDenied):
    """Raised after an ``access.denied`` audit row was written. The API layer commits
    before the 403 is returned, so the evidence survives the request's rollback."""


def deny(
    audit: AuditService, meta: RequestMeta, p: Principal, target: str, reason: str
) -> AuditedDenial:
    audit.record(
        AuditEventType.ACCESS_DENIED,
        AuditOutcome.DENIED,
        actor_user_id=p.user_id,
        actor_label=p.email,
        target=target,
        meta=meta,
        details={"reason": reason},
    )
    return AuditedDenial("You do not have access to this resource.")


def record(
    audit: AuditService,
    meta: RequestMeta,
    p: Principal | None,
    event: str,
    target: str,
    details: dict[str, Any] | None = None,
) -> None:
    audit.record(
        event,
        AuditOutcome.SUCCESS,
        actor_user_id=p.user_id if p else None,
        actor_label=p.email if p else "system",
        target=target,
        meta=meta,
        details=details or {},
    )


def committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AuditedDenial:
        db.commit()
        raise
