"""FR-ESS-009: a name or work e-mail change that HR approves.

Same four-eyes shape as the bank change: the employee asks, HR decides, nobody decides their
own request. On approval the HRIS record and the sign-in account change together. Roles as
in ``test_ess_api.py`` (employee = Ayla, hr_specialist = Selin, hr_admin = Deniz).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.exceptions import Conflict
from app.modules.core_hr import events
from app.modules.core_hr.ess.models import HrProfileChange
from app.modules.core_hr.models import HrEmployee
from app.platform.audit.models import AuditEventRow
from app.platform.identity.accounts import SqlAccountAdmin
from app.platform.identity.models import UserAccount
from tests.conftest import EMAILS, PASSWORD, Ctx

API = "/api/v1/hr"
NEW_EMAIL = "ayla.yilmaz@peopleos.example"


@pytest.fixture
def ayla_id(ctx: Ctx) -> int:
    return ctx.employee_id("employee")  # looked up by work e-mail, so take it before a change


@pytest.fixture
def deniz_id(ctx: Ctx) -> int:
    return ctx.employee_id("hr_admin")


def code(response) -> str:  # type: ignore[no-untyped-def]
    return response.json()["error"]["code"]


def ask(ctx: Ctx, c: TestClient, **body: str):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/me/profile-changes", body)


def decide(ctx: Ctx, c: TestClient, change_id: int, decision: str = "approve", **extra: str):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/profile-changes/{change_id}/decide", {"decision": decision, **extra})


def audit_rows(ctx: Ctx, event_type: str | None = None) -> list[AuditEventRow]:
    with ctx.db() as db:
        q = select(AuditEventRow).order_by(AuditEventRow.id)
        if event_type:
            q = q.where(AuditEventRow.event_type == event_type)
        return list(db.execute(q).scalars())


def employee_row(ctx: Ctx, employee_id: int) -> tuple[str, str, str]:
    with ctx.db() as db:
        e = db.get(HrEmployee, employee_id)
        assert e is not None
        return e.first_name, e.last_name, e.work_email


def test_name_change_waits_for_hr_then_applies(
    ctx: Ctx, ayla_id: int, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    before = employee_row(ctx, ayla_id)
    r = ask(ctx, ayla, last_name="Yilmaz")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    assert (body["first_name"], body["last_name"], body["work_email"]) == (None, "Yilmaz", None)
    assert employee_row(ctx, ayla_id) == before  # nothing changes before approval
    mine = ayla.get(f"{API}/me/profile-changes").json()
    assert mine["pending_change"]["id"] == body["id"]
    queue = hr_specialist.get(f"{API}/profile-changes").json()
    (row,) = [q for q in queue if q["change"]["id"] == body["id"]]
    assert row["current_last_name"] == before[1]
    assert row["change"]["last_name"] == "Yilmaz"

    ok = decide(ctx, hr_specialist, body["id"], note="Marriage certificate seen")
    assert ok.status_code == 200, ok.text
    assert ok.json()["change"]["status"] == "approved"
    assert employee_row(ctx, ayla_id) == (before[0], "Yilmaz", before[2])
    assert ayla.get(f"{API}/me").json()["profile"]["last_name"] == "Yilmaz"
    done = ayla.get(f"{API}/me/profile-changes").json()
    assert done["pending_change"] is None and done["changes"][0]["status"] == "approved"
    # Audit rows hold the change id and field names, never the new name.
    for event in (events.PROFILE_CHANGE_REQUESTED, events.PROFILE_CHANGE_APPROVED):
        (a,) = audit_rows(ctx, event)
        assert a.details == {"change_id": body["id"], "fields": ["last_name"]}
    assert "Yilmaz" not in json.dumps([a.details for a in audit_rows(ctx)])


def test_email_change_moves_the_sign_in_to_the_new_address(
    ctx: Ctx, ayla_id: int, hr_admin: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    r = ask(ctx, ayla, work_email="Ayla.Yilmaz@PeopleOS.example")
    assert r.status_code == 201, r.text
    assert r.json()["work_email"] == NEW_EMAIL  # lower-cased
    assert decide(ctx, hr_admin, r.json()["id"]).status_code == 200
    assert employee_row(ctx, ayla_id)[2] == NEW_EMAIL
    # The sign-in account moved in the same transaction.
    with ctx.db() as db:
        login = db.execute(
            select(UserAccount.email).where(UserAccount.employee_id == ayla_id)
        ).scalar_one()
    assert login == NEW_EMAIL
    # Ayla's open session ended with the address change; the approver's session stays.
    assert ayla.get(f"{API}/me").status_code == 401
    assert hr_admin.get("/api/v1/me").status_code == 200
    # The new address signs in, the old one no longer does.
    fresh = ctx.new_client()
    ok = fresh.post("/api/v1/auth/login", json={"email": NEW_EMAIL, "password": PASSWORD})
    assert ok.status_code == 200, ok.text
    assert fresh.get(f"{API}/me").json()["profile"]["work_email"] == NEW_EMAIL
    old = ctx.new_client().post(
        "/api/v1/auth/login", json={"email": EMAILS["employee"], "password": PASSWORD}
    )
    assert old.status_code == 401
    (a,) = audit_rows(ctx, events.PROFILE_CHANGE_APPROVED)
    assert a.details["fields"] == ["work_email"]
    (moved,) = audit_rows(ctx, "identity.account.updated")
    assert moved.details["fields"] == ["email"] and moved.details["sessions_revoked"] >= 1
    assert NEW_EMAIL not in json.dumps([x.details for x in audit_rows(ctx)])


def test_name_change_updates_the_display_name_and_keeps_sessions(
    ctx: Ctx, ayla_id: int, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    r = ask(ctx, ayla, last_name="Yilmaz")
    assert decide(ctx, hr_specialist, r.json()["id"]).status_code == 200
    me = ayla.get("/api/v1/me")
    assert me.status_code == 200  # a name change does not end the session
    assert me.json()["display_name"].endswith(" Yilmaz")
    assert me.json()["email"] == EMAILS["employee"]
    (moved,) = audit_rows(ctx, "identity.account.updated")
    assert moved.details == {"fields": ["display_name"], "sessions_revoked": 0}


def test_a_failing_sign_in_update_rolls_back_the_hr_record(
    ctx: Ctx, ayla_id: int, hr_specialist: TestClient
) -> None:
    """HRIS and the sign-in change in one transaction: if the account refuses, nothing moves."""
    ayla = ctx.as_role("employee")
    before = employee_row(ctx, ayla_id)
    r = ask(ctx, ayla, work_email=NEW_EMAIL)
    assert r.status_code == 201
    ports = ctx.client.app.state.container.ports
    real = ports.account_admin

    class Refusing(SqlAccountAdmin):
        def update_profile(self, *a, **kw):  # type: ignore[no-untyped-def]
            raise Conflict("refused", code="email_taken")

    ports.account_admin = Refusing
    try:
        refused = decide(ctx, hr_specialist, r.json()["id"])
    finally:
        ports.account_admin = real
    assert refused.status_code == 409
    assert employee_row(ctx, ayla_id) == before
    with ctx.db() as db:
        change = db.get(HrProfileChange, r.json()["id"])
        assert change is not None and change.status == "pending"
    assert not audit_rows(ctx, events.PROFILE_CHANGE_APPROVED)


def test_an_address_held_only_by_a_sign_in_account_is_409(
    ctx: Ctx, ayla_id: int, hr_specialist: TestClient
) -> None:
    """An e-mail no employee has, but a sign-in account (no employee record) uses."""
    ayla = ctx.as_role("employee")
    r = ask(ctx, ayla, work_email=NEW_EMAIL)
    assert r.status_code == 201
    with ctx.db() as db, db.begin():
        src = db.execute(select(UserAccount).where(UserAccount.employee_id == ayla_id)).scalar_one()
        db.add(
            UserAccount(
                email=NEW_EMAIL,
                display_name="Service account",
                password_hash=src.password_hash,
                role="system_admin",
                employee_id=None,
                is_active=True,
                failed_attempts=0,
                created_at=ctx.clock.now(),
            )
        )
    taken = decide(ctx, hr_specialist, r.json()["id"])
    assert taken.status_code == 409 and code(taken) == "email_taken"
    assert employee_row(ctx, ayla_id)[2] == EMAILS["employee"]
    again = ask(ctx, ctx.as_role("hr_specialist"), work_email=NEW_EMAIL)
    assert again.status_code == 409


def test_work_email_already_in_use_is_409(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = ask(ctx, ayla, work_email=EMAILS["manager"].upper())
    assert r.status_code == 409 and code(r) == "email_taken"
    with ctx.db() as db:
        assert db.execute(select(HrProfileChange)).first() is None


def test_email_taken_after_the_request_blocks_the_approval(
    ctx: Ctx, ayla_id: int, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    asked = ask(ctx, ayla, work_email=NEW_EMAIL).json()
    with ctx.db() as db, db.begin():  # somebody else got the address in the meantime
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == ctx.employee_id("manager"))
            .values(work_email=NEW_EMAIL)
        )
    r = decide(ctx, hr_specialist, asked["id"])
    assert r.status_code == 409 and code(r) == "email_taken"
    assert employee_row(ctx, ayla_id)[2] == EMAILS["employee"]
    with ctx.db() as db:
        assert db.get(HrProfileChange, asked["id"]).status == "pending"  # type: ignore[union-attr]


def test_employee_cannot_decide_their_own_change(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    change = ask(ctx, ayla, first_name="Aylin").json()
    r = decide(ctx, ayla, change["id"])
    assert r.status_code == 403  # no employee:write permission at all
    with ctx.db() as db:
        assert db.get(HrProfileChange, change["id"]).status == "pending"  # type: ignore[union-attr]


def test_hr_cannot_approve_their_own_change(
    ctx: Ctx, deniz_id: int, hr_admin: TestClient, hr_specialist: TestClient
) -> None:
    asked = ask(ctx, hr_admin, first_name="Deniz Ali")
    assert asked.status_code == 201, asked.text
    denied = decide(ctx, hr_admin, asked.json()["id"])
    assert denied.status_code == 403
    last = audit_rows(ctx)[-1]
    assert last.event_type == "access.denied" and last.details == {"reason": "self_decision"}
    assert employee_row(ctx, deniz_id)[0] == "Deniz"
    ok = decide(ctx, hr_specialist, asked.json()["id"])
    assert ok.status_code == 200, ok.text
    assert employee_row(ctx, deniz_id)[0] == "Deniz Ali"


def test_rejected_change_is_visible_and_a_new_one_is_possible(
    ctx: Ctx, ayla_id: int, hr_admin: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    change = ask(ctx, ayla, first_name="Aylin").json()
    assert ask(ctx, ayla, first_name="Ayse").status_code == 409  # one open request at a time
    r = decide(ctx, hr_admin, change["id"], "reject", note="Please bring the ID card")
    assert r.status_code == 200 and r.json()["change"]["status"] == "rejected"
    assert employee_row(ctx, ayla_id)[0] == "Ayla"
    mine = ayla.get(f"{API}/me/profile-changes").json()
    assert mine["pending_change"] is None
    assert mine["changes"][0]["note"] == "Please bring the ID card"
    assert ask(ctx, ayla, first_name="Aylin").status_code == 201
    assert decide(ctx, hr_admin, change["id"]).status_code == 409  # already decided


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ({}, 422, "empty_request"),
        ({"work_email": "not-an-address"}, 422, None),
        ({"first_name": "A1ice"}, 422, None),
        ({"first_name": "   "}, 422, None),
        ({"first_name": "x" * 81}, 422, None),
        ({"first_name": None}, 422, None),
        ({"job_title": "Director"}, 422, None),  # only name and e-mail are accepted here
        ({"first_name": "Ayla"}, 422, "no_change"),  # same as today: not a change
    ],
)
def test_validation(ctx: Ctx, body: dict, status: int, error: str | None) -> None:  # type: ignore[type-arg]
    ayla = ctx.as_role("employee")
    r = ctx.post(ayla, f"{API}/me/profile-changes", body)
    assert r.status_code == status, r.text
    if error:
        assert code(r) == error
    with ctx.db() as db:
        assert db.execute(select(HrProfileChange)).first() is None


def test_queue_and_decision_need_hr_permission(ctx: Ctx, manager: TestClient) -> None:
    ayla = ctx.as_role("employee")
    change = ask(ctx, ayla, first_name="Aylin").json()
    for c in (ayla, manager):
        assert c.get(f"{API}/profile-changes").status_code == 403
        assert decide(ctx, c, change["id"]).status_code == 403
    assert ctx.client.get(f"{API}/me/profile-changes").status_code in (401, 403)
    assert ctx.client.get(f"{API}/profile-changes").status_code in (401, 403)


def test_write_needs_the_csrf_header(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = ayla.post(f"{API}/me/profile-changes", json={"first_name": "Aylin"})
    assert r.status_code == 403
