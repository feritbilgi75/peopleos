"""PDF §2.2.2 access management for PeopleOS's own sign-in (FR-LIFE-010, FR-LIFE-011).

When Module 1 ends someone's job (offboarding approval or close, or an HR termination) the
identity ``AccountAdmin`` port closes their sign-in and revokes every open session, in the same
transaction. The offboarding case shows it as an access row revoked automatically. Real
adapters and the real HTTP stack all the way: no fakes. Roles as in ``test_lifecycle_api.py``.
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.models import HrEmployee
from app.modules.talent.lifecycle.models import TaLifecycleCase
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount, UserSession
from tests.conftest import EMAILS, PASSWORD, Ctx
from tests.talent.test_lifecycle_api import (
    API,
    _active_case,
    _cid,
    _finish_all,
    _new_case,
    _send,
)

ACCOUNTS = "/api/v1/accounts/by-employee"


def _audit(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def _account(ctx: Ctx, employee_id: int) -> UserAccount:
    with ctx.db() as db:
        return db.execute(
            select(UserAccount).where(UserAccount.employee_id == employee_id)
        ).scalar_one()


def _open_sessions(ctx: Ctx, user_id: int) -> int:
    with ctx.db() as db:
        return len(
            db.execute(
                select(UserSession.id).where(
                    UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
                )
            ).all()
        )


def _login(ctx: Ctx, role: str) -> int:
    r = ctx.new_client().post(
        "/api/v1/auth/login", json={"email": EMAILS[role], "password": PASSWORD}
    )
    return r.status_code


@pytest.fixture
def ayla(ctx: Ctx) -> int:
    return ctx.employee_id("employee")


def test_offboarding_approval_closes_the_sign_in_and_revokes_sessions(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    ayla_client = ctx.as_role("employee")  # an open session before the approval
    assert ayla_client.get("/api/v1/me").status_code == 200
    user_id = _account(ctx, ayla).id
    view = _active_case(ctx, hr, hr_admin, ayla)
    assert view["termination_applied"] is True
    # Account closed, every session revoked, the old session and a new sign-in both refused.
    assert _account(ctx, ayla).is_active is False
    assert _open_sessions(ctx, user_id) == 0
    assert ayla_client.get("/api/v1/me").status_code == 401
    assert _login(ctx, "employee") == 401
    # The case shows it as an access row closed by the system.
    (row,) = [a for a in view["access"] if a["system_key"] == "peopleos"]
    assert row["status"] == "revoked" and row["automatic"] is True
    assert row["system_name"] == "PeopleOS sign-in" and row["revoked_at"] is not None
    others = [a for a in view["access"] if a["system_key"] != "peopleos"]
    assert others and not any(a["automatic"] for a in others)  # still records, by hand
    # Audit: the account event holds the id and a count, never the e-mail or name.
    (event,) = _audit(ctx, "identity.account.deactivated")
    assert event.target == f"account:{user_id}"
    assert event.details == {"sessions_revoked": 1}
    assert EMAILS["employee"] not in json.dumps(event.details)
    # The sign-in system is not a template choice.
    options = hr.get(f"{API}/options").json()
    assert "peopleos" not in {s["key"] for s in options["systems"]}


def test_a_future_exit_keeps_the_sign_in_until_the_case_closes(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    when = (ctx.clock.now() + timedelta(days=1)).date().isoformat()
    view = _active_case(ctx, hr, hr_admin, ayla, when=when)
    assert _account(ctx, ayla).is_active is True
    assert not [a for a in view["access"] if a["system_key"] == "peopleos"]
    _finish_all(ctx, hr, _cid(view))
    ctx.clock.advance(timedelta(days=1))
    ctx.login("hr_specialist", hr)
    done = ctx.post(hr, f"{API}/cases/{_cid(view)}/complete")
    assert done.status_code == 200, done.text
    assert _account(ctx, ayla).is_active is False
    (row,) = [a for a in done.json()["access"] if a["system_key"] == "peopleos"]
    assert row["status"] == "revoked" and row["automatic"] is True


def test_hr_termination_in_module_1_closes_the_sign_in(
    ctx: Ctx, hr_admin: TestClient, ayla: int
) -> None:
    ayla_client = ctx.as_role("employee")
    r = ctx.post(
        hr_admin,
        f"/api/v1/hr/employees/{ayla}/terminate",
        {"termination_date": ctx.clock.now().date().isoformat(), "reason": "resignation"},
    )
    assert r.status_code == 200, r.text
    assert _account(ctx, ayla).is_active is False
    assert ayla_client.get("/api/v1/me").status_code == 401
    assert _login(ctx, "employee") == 401


def test_nobody_approves_their_own_offboarding(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient
) -> None:
    deniz = ctx.employee_id("hr_admin")
    case = _new_case(ctx, hr, deniz, "offboarding", None)
    _send(ctx, hr, _cid(case))
    r = ctx.post(hr_admin, f"{API}/cases/{_cid(case)}/approve")
    assert r.status_code == 403
    reasons = [(e.details or {}).get("reason") for e in _audit(ctx, "access.denied")]
    assert "self_offboarding" in reasons  # committed before the 403
    with ctx.db() as db:
        row = db.get(TaLifecycleCase, _cid(case))
        assert row is not None and row.status == "pending_approval"
        emp = db.get(HrEmployee, deniz)
        assert emp is not None and emp.status == "active"
    assert _account(ctx, deniz).is_active is True


# --- Closing a sign-in by hand: POST /accounts/by-employee/{id}/deactivate --------------


def test_hr_admin_closes_a_sign_in_and_a_repeat_changes_nothing(
    ctx: Ctx, hr_admin: TestClient, ayla: int
) -> None:
    ayla_client = ctx.as_role("employee")
    first = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/deactivate")
    assert first.status_code == 200, first.text
    assert first.json()["changed"] is True and first.json()["is_active"] is False
    assert first.json()["sessions_revoked"] == 1
    assert ayla_client.get("/api/v1/me").status_code == 401
    assert _login(ctx, "employee") == 401
    again = ctx.post(hr_admin, f"{ACCOUNTS}/{ayla}/deactivate")
    assert again.status_code == 200
    assert again.json()["changed"] is False and again.json()["sessions_revoked"] == 0
    assert len(_audit(ctx, "identity.account.deactivated")) == 1  # the repeat writes nothing


def test_hr_admin_cannot_close_their_own_sign_in(ctx: Ctx, hr_admin: TestClient) -> None:
    deniz = ctx.employee_id("hr_admin")
    r = ctx.post(hr_admin, f"{ACCOUNTS}/{deniz}/deactivate")
    assert r.status_code == 403
    denied = [
        e
        for e in _audit(ctx, "access.denied")
        if (e.details or {}).get("reason") == "self_deactivation"
    ]
    assert len(denied) == 1  # committed before the 403
    assert _account(ctx, deniz).is_active is True
    assert hr_admin.get("/api/v1/me").status_code == 200


def test_the_last_active_admin_sign_in_cannot_be_closed(ctx: Ctx, hr_admin: TestClient) -> None:
    ops = ctx.employee_id("system_admin")  # the only system_admin account
    r = ctx.post(hr_admin, f"{ACCOUNTS}/{ops}/deactivate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_admin"
    assert _account(ctx, ops).is_active is True
    assert not _audit(ctx, "identity.account.deactivated")


def test_the_last_admin_rule_also_stops_a_termination(ctx: Ctx, hr_admin: TestClient) -> None:
    """Ending the job of the only system admin rolls back: job and sign-in both stay."""
    ops = ctx.employee_id("system_admin")
    r = ctx.post(
        hr_admin,
        f"/api/v1/hr/employees/{ops}/terminate",
        {"termination_date": ctx.clock.now().date().isoformat(), "reason": "resignation"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_admin"
    with ctx.db() as db:
        emp = db.get(HrEmployee, ops)
        assert emp is not None and emp.status == "active"
    assert _account(ctx, ops).is_active is True


@pytest.mark.parametrize("role", ["hr_specialist", "manager", "employee", "system_admin"])
def test_closing_a_sign_in_needs_employee_terminate(ctx: Ctx, role: str, ayla: int) -> None:
    c = ctx.as_role(role)
    r = ctx.post(c, f"{ACCOUNTS}/{ayla}/deactivate")
    assert r.status_code == 403
    assert _account(ctx, ayla).is_active is True


def test_no_sign_in_is_404(ctx: Ctx, hr_admin: TestClient) -> None:
    with ctx.db() as db:
        linked = set(db.execute(select(UserAccount.employee_id)).scalars())
        other = (
            db.execute(select(HrEmployee.id).where(HrEmployee.id.not_in([i for i in linked if i])))
            .scalars()
            .first()
        )
    assert other is not None
    r = ctx.post(hr_admin, f"{ACCOUNTS}/{other}/deactivate")
    assert r.status_code == 404
