"""Identity HTTP API (presentation layer): sign in, sign out, current user, closing a sign-in."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.core.exceptions import NotFound, RateLimited
from app.platform.audit.service import RequestMeta
from app.platform.identity.accounts import AccountActor, AccountSelfChangeDenied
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
from app.platform.identity.service import AuthService, LoginStatus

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
    on its own. Repeating the call changes nothing (200, ``changed`` false). There is no
    reopen route: a returning person is hired again in Module 1.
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
