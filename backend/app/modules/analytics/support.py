"""Audit helpers shared by the Module 3 slices (application layer, no FastAPI).

Module 4 has the same helpers in ``experience/support.py``; module boundaries forbid
importing them, so Module 3 keeps its own small copy.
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
    """Raised after an ``access.denied`` row was written. The API layer commits before the
    403 goes out, so the audit row survives the request's rollback."""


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
    p: Principal,
    event: str,
    target: str,
    details: dict[str, Any] | None = None,
) -> None:
    audit.record(
        event,
        AuditOutcome.SUCCESS,
        actor_user_id=p.user_id,
        actor_label=p.email,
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
