"""FastAPI dependencies: the boundary between HTTP and the application services.

``current_principal`` authenticates; ``require(...)`` authorizes coarse permissions;
``csrf_protect`` guards state-changing requests. Resource-level checks happen in the
owning module's policy, never only in the UI (FR-PLAT-003).
"""

from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Callable, Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.container import Container
from app.core.db import session_scope
from app.core.exceptions import NotAuthenticated, PermissionDenied
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Permission, Principal
from app.platform.identity.repository import (
    ActivationRepository,
    SessionRepository,
    UserRepository,
)
from app.platform.identity.service import AuthService


def get_container(request: Request) -> Container:
    return request.app.state.container


def get_db(container: Container = Depends(get_container)) -> Iterator[Session]:
    yield from session_scope(container.session_factory)


# The transaction must commit *before* the response is sent ("function" scope).
# With FastAPI's default "request" scope the commit runs after the client already has
# its 200, so (a) a fast follow-up request may not see the data yet (observed in the
# benchmark: a new session was not yet visible) and (b) a failed commit would be
# silently lost behind a success response. Regression test:
# tests/reliability/test_commit_before_response.py
DB = Depends(get_db, scope="function")


def _client_ip(request: Request) -> str | None:
    """Peer address as resolved by the ASGI server.

    Behind nginx, uvicorn's proxy-headers support resolves it from X-Forwarded-For.
    That is only trustworthy because nginx *overwrites* the header with $remote_addr
    (frontend/nginx.conf) and the backend is not reachable except through nginx.
    Anything that is not a valid IP is discarded rather than stored or rate-keyed.
    """
    raw = request.client.host if request.client else None
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None


def request_meta(request: Request) -> RequestMeta:
    return RequestMeta(
        request_id=getattr(request.state, "request_id", None),
        client_ip=_client_ip(request),
    )


def get_audit(db: Session = DB, container: Container = Depends(get_container)) -> AuditService:
    return AuditService(db, container.clock)


def get_auth_service(
    db: Session = DB,
    container: Container = Depends(get_container),
    audit: AuditService = Depends(get_audit),
) -> AuthService:
    return AuthService(
        UserRepository(db),
        SessionRepository(db),
        container.hasher,
        audit,
        container.clock,
        container.settings,
        ActivationRepository(db),
    )


def current_principal(
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    container: Container = Depends(get_container),
) -> Principal:
    token = request.cookies.get(container.settings.session_cookie_name)
    principal = auth.resolve(token)
    if principal is None:
        raise NotAuthenticated("Sign in to continue.")
    request.state.user_id = principal.user_id
    return principal


def csrf_protect(request: Request, container: Container = Depends(get_container)) -> None:
    """Double-submit check: header must equal the (non-HttpOnly) CSRF cookie."""
    cookie = request.cookies.get(container.settings.csrf_cookie_name, "")
    header = request.headers.get(container.settings.csrf_header_name, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise PermissionDenied("Missing or invalid CSRF token.", code="csrf_failed")


def deny(
    audit: AuditService, principal: Principal, target: str, meta: RequestMeta, reason: str
) -> PermissionDenied:
    """Record an access-denied event and return the exception to raise.

    ``session_scope`` rolls back on any exception, and the audit row must survive the
    403, so callers call ``db.commit()`` before raising the returned exception.
    """
    audit.record(
        AuditEventType.ACCESS_DENIED,
        AuditOutcome.DENIED,
        actor_user_id=principal.user_id,
        actor_label=principal.email,
        target=target,
        meta=meta,
        details={"reason": reason},
    )
    return PermissionDenied("You do not have access to this resource.")


def require(permission: Permission) -> Callable[..., Principal]:
    def _dep(
        principal: Principal = Depends(current_principal),
        audit: AuditService = Depends(get_audit),
        db: Session = DB,
        meta: RequestMeta = Depends(request_meta),
    ) -> Principal:
        if not principal.has(permission):
            err = deny(audit, principal, f"permission:{permission}", meta, "missing_permission")
            db.commit()
            raise err
        return principal

    return _dep
