"""PDF §2.2.2 access management for a joiner's PeopleOS sign-in (FR-LIFE-012, FR-LIFE-013).

HR creates the sign-in from an approved onboarding case. The account starts inactive with no
password, and HR gets a one-time activation link (72 hours) to hand over: there is no e-mail.
The person sets their own password with it; only then does sign-in work. A closed sign-in is
reopened by an HR admin and also needs a new link. Real adapters and the HTTP stack, no fakes.
"""

from __future__ import annotations

import io
import json
import logging
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.logging import JsonFormatter
from app.modules.core_hr.models import HrEmployee
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import AccountActivation, UserAccount
from app.platform.identity.service import ACTIVATION_FAILURE, hash_token
from tests.conftest import EMAILS, PASSWORD, Ctx
from tests.talent.test_lifecycle_api import API, _active_case, _cid, _free_employee

ACCOUNTS = "/api/v1/accounts/by-employee"
ACTIVATE = "/api/v1/auth/activate"
NEW_PASSWORD = "Lantern-Orbit-7319"


def _audit(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def _denials(ctx: Ctx, reason: str) -> list[AuditEventRow]:
    return [e for e in _audit(ctx, "access.denied") if (e.details or {}).get("reason") == reason]


def _work_email(ctx: Ctx, employee_id: int) -> str:
    with ctx.db() as db:
        return db.execute(
            select(HrEmployee.work_email).where(HrEmployee.id == employee_id)
        ).scalar_one()


def _account(ctx: Ctx, employee_id: int) -> UserAccount | None:
    with ctx.db() as db:
        return db.execute(
            select(UserAccount).where(UserAccount.employee_id == employee_id)
        ).scalar_one_or_none()


def _activate(ctx: Ctx, token: str, password: str = NEW_PASSWORD) -> Any:
    # A fresh client with no cookies: the person has no session yet.
    return ctx.new_client().post(ACTIVATE, json={"token": token, "password": password})


def _login(ctx: Ctx, email: str, password: str = NEW_PASSWORD) -> int:
    r = ctx.new_client().post("/api/v1/auth/login", json={"email": email, "password": password})
    return r.status_code


@pytest.fixture
def joiner(ctx: Ctx, hr: TestClient, hr_admin: TestClient) -> tuple[int, int]:
    """(employee id, case id) of an approved onboarding case for someone with no sign-in."""
    person = _free_employee(ctx)
    view = _active_case(ctx, hr, hr_admin, person, kind="onboarding")
    assert view["sign_in"] == {
        "status": "none",
        "link_expires_at": None,
        "link_expired": False,
        "can_issue": True,
    }
    return person, _cid(view)


def _issue(ctx: Ctx, hr: TestClient, case_id: int) -> dict[str, Any]:
    r = ctx.post(hr, f"{API}/cases/{case_id}/sign-in")
    assert r.status_code == 200, r.text
    return r.json()


# --- invite -> activate -> sign in -----------------------------------------------------------


def test_invite_activate_then_sign_in(ctx: Ctx, hr: TestClient, joiner: tuple[int, int]) -> None:
    person, case_id = joiner
    email = _work_email(ctx, person)
    link = _issue(ctx, hr, case_id)
    assert link["account_created"] is True and link["status"] == "invited"
    token = link["activation_token"]
    assert len(token) >= 43  # 32 random bytes, URL-safe base64
    assert link["activation_path"] == f"/activate#token={token}"  # fragment: never sent on
    # The account exists but cannot sign in yet, with any password: the generic 401.
    account = _account(ctx, person)
    assert account is not None and account.is_active is False
    assert account.email == email and account.role == "employee"
    assert _login(ctx, email) == 401
    assert _login(ctx, email, "!") == 401
    view = hr.get(f"{API}/cases/{case_id}").json()
    assert view["sign_in"]["status"] == "invited" and view["sign_in"]["can_issue"] is True
    # Only the SHA-256 of the token is stored; the token itself is nowhere in the database.
    with ctx.db() as db:
        (row,) = db.execute(select(AccountActivation)).scalars().all()
        assert row.token_hash == hash_token(token) and token not in json.dumps(
            [str(v) for v in row.__dict__.values()]
        )
        audit_text = json.dumps(
            [
                [e.event_type, e.target, e.details]
                for e in db.execute(select(AuditEventRow)).scalars()
            ]
        )
    assert token not in audit_text and row.token_hash not in audit_text
    assert email not in json.dumps([e.details for e in _audit(ctx, "identity.account.invited")])

    r = _activate(ctx, token)
    assert r.status_code == 204, r.text
    assert _login(ctx, email) == 200
    after = _account(ctx, person)
    assert after is not None and after.is_active and after.password_hash.startswith("scrypt$")
    view = hr.get(f"{API}/cases/{case_id}").json()
    assert view["sign_in"]["status"] == "active" and view["sign_in"]["can_issue"] is False
    (event,) = _audit(ctx, "identity.account.activated")
    assert event.target == f"account:{after.id}" and event.actor_user_id == after.id


def test_a_link_works_once(ctx: Ctx, hr: TestClient, joiner: tuple[int, int]) -> None:
    _, case_id = joiner
    token = _issue(ctx, hr, case_id)["activation_token"]
    assert _activate(ctx, token).status_code == 204
    again = _activate(ctx, token, "Another-Passphrase-42")
    assert again.status_code == 400
    assert again.json()["error"] == {
        "code": "activation_invalid",
        "message": ACTIVATION_FAILURE,
        "request_id": again.json()["error"]["request_id"],
    }
    reasons = [(e.details or {}).get("reason") for e in _audit(ctx, "identity.activation.failed")]
    assert reasons == ["used"]


def test_unknown_used_expired_and_replaced_links_get_the_same_answer(
    ctx: Ctx, hr: TestClient, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    old = _issue(ctx, hr, case_id)["activation_token"]
    new_link = _issue(ctx, hr, case_id)  # a new link: the old one stops working
    assert new_link["account_created"] is False
    replaced = _activate(ctx, old)
    unknown = _activate(ctx, "x" * 43)
    assert replaced.status_code == unknown.status_code == 400
    assert replaced.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert replaced.json()["error"]["code"] == unknown.json()["error"]["code"]
    # The new link expires after 72 hours.
    ctx.clock.advance(timedelta(hours=72, seconds=1))
    expired = _activate(ctx, new_link["activation_token"])
    assert expired.status_code == 400
    assert expired.json()["error"]["message"] == unknown.json()["error"]["message"]
    reasons = [(e.details or {}).get("reason") for e in _audit(ctx, "identity.activation.failed")]
    assert reasons == ["revoked", "unknown", "expired"]
    account = _account(ctx, person)
    assert account is not None and account.is_active is False
    ctx.login("hr_specialist", hr)  # the HR session timed out meanwhile
    view = hr.get(f"{API}/cases/{case_id}").json()
    assert view["sign_in"]["status"] == "invited" and view["sign_in"]["link_expired"] is True
    # HR makes a fresh link and it works.
    fresh = _issue(ctx, hr, case_id)["activation_token"]
    assert _activate(ctx, fresh).status_code == 204


@pytest.mark.parametrize(
    "password", ["short-1", "aaaaaaaaaaaaaaaa", "ababababababab", " " * 14, "x" * 129]
)
def test_a_weak_password_is_422_and_the_link_stays_usable(
    ctx: Ctx, hr: TestClient, joiner: tuple[int, int], password: str
) -> None:
    _, case_id = joiner
    token = _issue(ctx, hr, case_id)["activation_token"]
    r = _activate(ctx, token, password)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "weak_password"
    assert _activate(ctx, token).status_code == 204


def test_the_password_may_not_contain_the_email_name(
    ctx: Ctx, hr: TestClient, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    local = _work_email(ctx, person).split("@")[0]
    token = _issue(ctx, hr, case_id)["activation_token"]
    r = _activate(ctx, token, f"{local}-2026-Zq")
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"


def test_activation_is_rate_limited_per_address(ctx: Ctx) -> None:
    limit = ctx.settings.login_rate_limit_per_minute
    codes = [_activate(ctx, f"guess-{i:040d}").status_code for i in range(limit + 1)]
    assert codes[:limit] == [400] * limit and codes[-1] == 429


def test_the_token_never_reaches_the_logs(
    ctx: Ctx, hr: TestClient, joiner: tuple[int, int]
) -> None:
    _, case_id = joiner
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("peopleos")
    logger.addHandler(handler)
    old_level = logger.level
    logger.setLevel(logging.DEBUG)
    try:
        token = _issue(ctx, hr, case_id)["activation_token"]
        assert _activate(ctx, token).status_code == 204
        _activate(ctx, token)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
    out = stream.getvalue()
    assert '"path": "/api/v1/auth/activate"' in out  # logging did happen
    for secret in (token, hash_token(token), NEW_PASSWORD):
        assert secret not in out


# --- who may create a sign-in -----------------------------------------------------------------


@pytest.mark.parametrize("role", ["manager", "employee", "system_admin"])
def test_creating_a_sign_in_needs_lifecycle_manage(
    ctx: Ctx, role: str, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    before = len(_audit(ctx, "access.denied"))
    r = ctx.post(ctx.as_role(role), f"{API}/cases/{case_id}/sign-in")
    assert r.status_code == 403
    assert len(_audit(ctx, "access.denied")) == before + 1  # committed before the 403
    assert _account(ctx, person) is None


def test_an_active_or_closed_sign_in_is_not_reissued_from_the_case(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    assert _activate(ctx, _issue(ctx, hr, case_id)["activation_token"]).status_code == 204
    r = ctx.post(hr, f"{API}/cases/{case_id}/sign-in")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_active"
    assert ctx.post(hr_admin, f"{ACCOUNTS}/{person}/deactivate").status_code == 200
    r = ctx.post(hr, f"{API}/cases/{case_id}/sign-in")
    assert r.status_code == 409 and r.json()["error"]["code"] == "sign_in_closed"


def test_a_work_email_already_used_to_sign_in_is_409(
    ctx: Ctx, hr: TestClient, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    with ctx.db() as db:
        other = db.execute(
            select(UserAccount).where(UserAccount.email == EMAILS["manager"])
        ).scalar_one()
        other.email = _work_email(ctx, person)
        db.commit()
    r = ctx.post(hr, f"{API}/cases/{case_id}/sign-in")
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    assert _account(ctx, person) is None


def test_an_invited_joiner_who_leaves_cannot_activate(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, joiner: tuple[int, int]
) -> None:
    person, case_id = joiner
    token = _issue(ctx, hr, case_id)["activation_token"]
    r = ctx.post(
        hr_admin,
        f"/api/v1/hr/employees/{person}/terminate",
        {"termination_date": ctx.clock.now().date().isoformat(), "reason": "resignation"},
    )
    assert r.status_code == 200, r.text
    assert _activate(ctx, token).status_code == 400
    assert len(_audit(ctx, "identity.activation.revoked")) == 1


# --- reopening a closed sign-in: POST /accounts/by-employee/{id}/reactivate --------------------


def test_reopening_needs_a_new_activation_and_old_sessions_stay_closed(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    ayla_client = ctx.as_role("employee")
    assert ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/deactivate").status_code == 200
    assert hr_admin.get(f"{ACCOUNTS}/{ayla}").json()["status"] == "revoked"

    r = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/reactivate")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["changed"] is True and body["status"] == "invited"
    assert body["activation_path"] == f"/activate#token={body['activation_token']}"
    # Not open yet: the old password no longer works and the old session stays revoked.
    assert _login(ctx, EMAILS["employee"], PASSWORD) == 401
    assert ayla_client.get("/api/v1/me").status_code == 401
    state = hr_admin.get(f"{ACCOUNTS}/{ayla}").json()
    assert state["status"] == "invited" and state["link_expires_at"] is not None

    assert _activate(ctx, body["activation_token"]).status_code == 204
    assert _login(ctx, EMAILS["employee"]) == 200
    assert _login(ctx, EMAILS["employee"], PASSWORD) == 401  # the old password is gone
    assert ayla_client.get("/api/v1/me").status_code == 401  # old sessions never come back
    # Repeat on an open sign-in: nothing changes, no link.
    again = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/reactivate").json()
    assert again["changed"] is False and again["activation_token"] is None
    assert hr_admin.get(f"{ACCOUNTS}/{ayla}").json()["status"] == "active"


def test_a_second_reopen_replaces_the_link(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    assert ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/deactivate").status_code == 200
    first = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/reactivate").json()["activation_token"]
    second = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/reactivate").json()["activation_token"]
    assert first != second
    assert _activate(ctx, first).status_code == 400
    assert _activate(ctx, second).status_code == 204


def test_nobody_reopens_their_own_sign_in(ctx: Ctx, hr_admin: TestClient) -> None:
    deniz = ctx.employee_id("hr_admin")
    r = ctx.post(hr_admin, f"{ACCOUNTS}/{deniz}/reactivate")
    assert r.status_code == 403
    assert len(_denials(ctx, "self_reactivation")) == 1  # committed before the 403


@pytest.mark.parametrize("role", ["hr_specialist", "manager", "system_admin"])
def test_reopening_needs_employee_terminate(ctx: Ctx, hr_admin: TestClient, role: str) -> None:
    ayla = ctx.employee_id("employee")
    assert ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/deactivate").status_code == 200
    c = ctx.as_role(role)
    r = ctx.post(c, f"{ACCOUNTS}/{ayla}/reactivate")
    assert r.status_code == 403
    assert _denials(ctx, "missing_permission")
    assert hr_admin.get(f"{ACCOUNTS}/{ayla}").json()["status"] == "revoked"
    assert c.get(f"{ACCOUNTS}/{ayla}").status_code == 403


def test_a_leaver_is_not_reopened(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    r = ctx.post(
        hr_admin,
        f"/api/v1/hr/employees/{ayla}/terminate",
        {"termination_date": ctx.clock.now().date().isoformat(), "reason": "resignation"},
    )
    assert r.status_code == 200, r.text
    r = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/reactivate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "employee_not_active"
    assert not _audit(ctx, "identity.activation.issued")
