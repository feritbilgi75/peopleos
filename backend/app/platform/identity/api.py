"""Identity HTTP API (presentation layer): sign in, sign out, current user, account activation,
closing and reopening a sign-in."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.core.exceptions import Conflict, NotFound, RateLimited
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import (
    AccountActor,
    AccountSelfChangeDenied,
    SignInStatus,
    activation_path,
)
from app.platform.identity.deps import (
    DB,
    csrf_protect,
    current_principal,
    get_auth_service,
    get_container,
    request_meta,
    require,
)
from app.platform.identity.permissions import Permission, Principal
from app.platform.identity.service import ActivationStatus, AuthService, LoginStatus

router = APIRouter(tags=["identity"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MeResponse(BaseModel):
    id: int
    email: str
    display_name: str
    role: str
    employee_id: int | None
    permissions: list[str]


def _me(p: Principal) -> MeResponse:
    return MeResponse(
        id=p.user_id,
        email=p.email,
        display_name=p.display_name,
        role=p.role.value,
        employee_id=p.employee_id,
        permissions=sorted(perm.value for perm in p.permissions),
    )


@router.post(
    "/auth/login",
    response_model=MeResponse,
    responses={401: {"description": "Invalid credentials or locked account"}},
)
def login(
    body: LoginRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
):
    if not container.login_limiter.allow(meta.client_ip or "unknown"):
        raise RateLimited("Too many sign-in attempts. Wait a minute and try again.")

    result = auth.login(body.email, body.password, meta)
    if result.status is not LoginStatus.OK or result.principal is None:
        # Returned (not raised) so the failed-attempt counter and audit row commit.
        # Locked and invalid look identical to the client (no account enumeration);
        # the audit log records which one it was.
        return JSONResponse(
            {
                "error": {
                    "code": LoginStatus.INVALID.value,
                    "message": result.message,
                    "request_id": meta.request_id,
                }
            },
            status_code=401,
        )

    s = container.settings
    response = JSONResponse(_me(result.principal).model_dump())
    response.set_cookie(
        s.session_cookie_name,
        result.token or "",
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        max_age=int(s.session_absolute_timeout.total_seconds()),
        path="/",
    )
    response.set_cookie(
        s.csrf_cookie_name,
        result.csrf_token or "",
        httponly=False,
        secure=s.cookie_secure,
        samesite="strict",
        max_age=int(s.session_absolute_timeout.total_seconds()),
        path="/",
    )
    return response


class ActivateRequest(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


@router.post(
    "/auth/activate",
    status_code=204,
    responses={
        400: {"description": "activation_invalid: unknown, used, expired or replaced link"},
        422: {"description": "weak_password: the password breaks the password rule"},
        429: {"description": "Too many attempts from this address"},
    },
)
def activate(
    body: ActivateRequest,
    auth: AuthService = Depends(get_auth_service),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> Response:
    """Set your own password with a one-time activation link from HR; the sign-in opens.

    No session exists yet, so there is no CSRF token to check (same as ``/auth/login``): the
    one-time token in the body is the proof. Rate limited per address like sign-in. Every
    failing link gets the same 400. It does not sign you in: sign in next with the new password.
    """
    if not container.login_limiter.allow(f"activate:{meta.client_ip or 'unknown'}"):
        raise RateLimited("Too many attempts. Wait a minute and try again.")
    result = auth.activate(body.token, body.password, meta)
    if result.status is ActivationStatus.OK:
        return Response(status_code=204)
    # Returned, not raised, so the audit row of the failed try commits.
    status = 422 if result.status is ActivationStatus.WEAK_PASSWORD else 400
    error: dict[str, object] = {
        "code": result.status.value,
        "message": result.message,
        "request_id": meta.request_id,
    }
    if status == 422:
        error["details"] = {"field": "password"}
    return JSONResponse({"error": error}, status_code=status)


@router.post("/auth/logout", status_code=204, dependencies=[Depends(csrf_protect)])
def logout(
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> Response:
    s = container.settings
    auth.logout(request.cookies.get(s.session_cookie_name), meta)
    response = Response(status_code=204)
    response.delete_cookie(s.session_cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")
    return response


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(current_principal)) -> MeResponse:
    return _me(principal)


class AccountStatusOut(BaseModel):
    user_id: int
    employee_id: int
    is_active: bool
    changed: bool
    sessions_revoked: int


@router.post(
    "/accounts/by-employee/{employee_id}/deactivate",
    response_model=AccountStatusOut,
    dependencies=[Depends(csrf_protect)],
    responses={
        403: {"description": "Own sign-in, or missing employee:terminate"},
        404: {"description": "The employee has no PeopleOS sign-in"},
        409: {"description": "last_admin: the last active administrator sign-in"},
    },
)
def deactivate_account(
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EMPLOYEE_TERMINATE)),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
    db: Session = DB,
) -> AccountStatusOut:
    """Close a person's PeopleOS sign-in now and revoke their sessions (HR admin).

    For a leaver whose last day is still ahead. Ending the job in Module 1 closes the sign-in
    on its own. Repeating the call changes nothing (200, ``changed`` false). To open it again
    use ``/reactivate``, which needs a new activation link.
    """
    accounts = container.ports.account_admin(db, container.clock)
    account = accounts.account_of_employee(employee_id)
    if account is None:
        raise NotFound("This person has no PeopleOS sign-in.", code="account_not_found")
    try:
        change = accounts.set_active(
            account.user_id, False, actor=AccountActor(p.user_id, p.email), meta=meta
        )
    except AccountSelfChangeDenied:
        db.commit()  # nothing else was written: keep the access.denied row, then 403
        raise
    return AccountStatusOut(
        user_id=change.user_id,
        employee_id=employee_id,
        is_active=change.is_active,
        changed=change.changed,
        sessions_revoked=change.sessions_revoked,
    )


class SignInStateOut(BaseModel):
    employee_id: int
    status: str  # none | invited | active | revoked
    link_expires_at: datetime | None
    link_expired: bool


class ReactivateOut(BaseModel):
    """``activation_token`` is present once, when a new link was made. HR hands the link to
    the person; it is not stored anywhere in readable form and cannot be fetched again."""

    user_id: int
    employee_id: int
    status: str
    changed: bool
    activation_token: str | None
    activation_path: str | None
    expires_at: datetime | None


@router.get(
    "/accounts/by-employee/{employee_id}",
    response_model=SignInStateOut,
    responses={403: {"description": "Missing employee:terminate"}},
)
def sign_in_state(
    employee_id: int = Path(ge=1),
    _p: Principal = Depends(require(Permission.EMPLOYEE_TERMINATE)),
    container: Container = Depends(get_container),
    db: Session = DB,
) -> SignInStateOut:
    """Whether a person has a PeopleOS sign-in: none, invited (link not used yet), active or
    revoked. No e-mail and no link come back."""
    state = container.ports.account_admin(db, container.clock).sign_in_state(employee_id)
    return SignInStateOut(
        employee_id=employee_id,
        status=state.status.value,
        link_expires_at=state.link_expires_at,
        link_expired=state.link_expired,
    )


def _still_employed(container: Container, db: Session, employee_id: int) -> bool:
    """Leavers are kept by id but left out of the directory search (same check as Module 2).

    Read through the ``core_hr`` port the composition root hands out, so this platform package
    imports no business module."""
    people = container.ports.core_hr(db)
    e = people.get(employee_id)
    if e is None:
        return False
    rows, _ = people.search(
        query=f"{e.first_name} {e.last_name}", department_id=e.department_id, limit=200, offset=0
    )
    return any(r.id == e.id for r in rows)


@router.post(
    "/accounts/by-employee/{employee_id}/reactivate",
    response_model=ReactivateOut,
    dependencies=[Depends(csrf_protect)],
    responses={
        403: {"description": "Own sign-in, or missing employee:terminate"},
        404: {"description": "The employee has no PeopleOS sign-in"},
        409: {"description": "employee_not_active: the person has left"},
    },
)
def reactivate_account(
    employee_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.EMPLOYEE_TERMINATE)),
    container: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
    db: Session = DB,
) -> ReactivateOut:
    """Reopen a closed PeopleOS sign-in (HR admin), for example after an early close.

    The account does not open at once: the old password is wiped and a new one-time activation
    link (72 hours) comes back. The person sets a new password with it, and only then can sign
    in. Old sessions stay revoked. An active sign-in is left alone (200, ``changed`` false, no
    link). Calling it again for a closed sign-in gives a new link and the previous one stops
    working. Refused for your own sign-in and for someone who has left.
    """
    accounts = container.ports.account_admin(db, container.clock)
    account = accounts.account_of_employee(employee_id)
    if account is None:
        raise NotFound("This person has no PeopleOS sign-in.", code="account_not_found")
    if account.user_id == p.user_id or p.employee_id == employee_id:
        audit = AuditService(db, container.clock)
        audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=f"account:{account.user_id}",
            meta=meta,
            details={"reason": "self_reactivation"},
        )
        db.commit()  # nothing else was written: keep the access.denied row, then 403
        raise AccountSelfChangeDenied("You cannot reopen your own sign-in.")
    if account.is_active:
        return ReactivateOut(
            user_id=account.user_id,
            employee_id=employee_id,
            status=SignInStatus.ACTIVE.value,
            changed=False,
            activation_token=None,
            activation_path=None,
            expires_at=None,
        )
    if not _still_employed(container, db, employee_id):
        raise Conflict(
            "This person has left. Hire them again before opening a sign-in.",
            code="employee_not_active",
        )
    link = accounts.issue_activation(
        account.user_id, actor=AccountActor(p.user_id, p.email), meta=meta
    )
    return ReactivateOut(
        user_id=account.user_id,
        employee_id=employee_id,
        status=SignInStatus.INVITED.value,
        changed=True,
        activation_token=link.token,
        activation_path=activation_path(link.token),
        expires_at=link.expires_at,
    )
