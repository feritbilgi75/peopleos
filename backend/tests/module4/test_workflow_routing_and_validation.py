"""Regression tests for approver routing, leave-form schemas and idempotency replays."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select, update

from app.core.clock import SystemClock
from app.modules.core_hr.models import HrLeaveBalance
from app.modules.experience.workflows.models import (
    XpWorkflowDefinition,
    XpWorkflowInstance,
    XpWorkflowStep,
)
from app.platform.identity.models import UserAccount
from tests.conftest import EMAILS, Ctx

API = "/api/v1/workflows"
LEAVE = {"leave_type": "annual", "start_date": "2026-12-01", "end_date": "2026-12-02"}


def _set_annual(ctx: Ctx, role: str, entitled: int, used: int) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrLeaveBalance)
            .where(
                HrLeaveBalance.employee_id == ctx.employee_id(role),
                HrLeaveBalance.leave_type == "annual",
            )
            .values(entitled_days=Decimal(entitled), used_days=Decimal(used))
        )


def _submit(ctx: Ctx, c, key: str = "leave_request", payload: dict | None = None, **kw):  # type: ignore[no-untyped-def]
    return ctx.post(
        c, f"{API}/requests", {"definition_key": key, "payload": payload or LEAVE}, **kw
    )


def _instance_count(ctx: Ctx) -> int:
    with ctx.db() as db:
        return int(db.execute(select(func.count()).select_from(XpWorkflowInstance)).scalar_one())


# --- 1. A step is routed to someone who can act on it ---------------------------------


def test_manager_without_account_routes_leave_to_people_team(ctx: Ctx) -> None:
    # Mert's line manager (the head of engineering) has no PeopleOS account.
    _set_annual(ctx, "manager", 14, 0)
    mert = ctx.as_role("manager")
    inst = _submit(ctx, mert).json()
    hr = ctx.as_role("hr_specialist")
    inbox = hr.get(f"{API}/inbox").json()
    assert [i["instance"]["id"] for i in inbox] == [inst["id"]]
    assert ctx.relay() == 1  # the People team is notified
    assert hr.get("/api/v1/notifications").json()["unread"] == 1
    ok = ctx.post(hr, f"{API}/tasks/{inbox[0]['task_id']}/decision", {"action": "approve"})
    assert ok.json()["state"] == "approved"


def test_hr_admin_leave_goes_to_another_hr_member_never_to_self(ctx: Ctx) -> None:
    # Deniz reports to the CEO, who has no account.
    _set_annual(ctx, "hr_admin", 14, 0)
    deniz = ctx.as_role("hr_admin")
    inst = _submit(ctx, deniz).json()
    assert deniz.get(f"{API}/inbox").json() == []
    detail = deniz.get(f"{API}/requests/{inst['id']}").json()
    assert detail["my_task_id"] is None
    task = ctx.as_role("hr_specialist").get(f"{API}/inbox").json()[0]["task_id"]
    own = ctx.post(deniz, f"{API}/tasks/{task}/decision", {"action": "approve"})
    assert own.status_code == 403  # self-approval is still blocked


def test_inactive_manager_account_routes_to_people_team(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    with ctx.db() as db, db.begin():
        db.execute(
            update(UserAccount)
            .where(UserAccount.email == EMAILS["manager"])
            .values(is_active=False)
        )
    inst = _submit(ctx, ctx.as_role("employee")).json()
    inbox = ctx.as_role("hr_specialist").get(f"{API}/inbox").json()
    assert [i["instance"]["id"] for i in inbox] == [inst["id"]]


def test_submit_fails_clearly_when_nobody_can_approve(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    body = {
        "name": "Admin sign-off",
        "category": "general",
        "fields": [{"name": "subject", "label": "Subject", "type": "text"}],
        "steps": [{"name": "HR admin sign-off", "assignee": "hr_admin"}],
    }
    assert ctx.post(admin, f"{API}/definitions", body).status_code == 201
    before = _instance_count(ctx)
    # Deniz is the only HR administrator and may not approve her own request.
    r = _submit(ctx, admin, "admin_sign_off", {"subject": "Laptop"})
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "no_approver"
    assert _instance_count(ctx) == before  # nothing is left waiting forever
    # Anyone else is routed normally.
    ok = _submit(ctx, ctx.as_role("employee"), "admin_sign_off", {"subject": "Laptop"})
    assert ok.status_code == 201


# --- 2. Leave request types must have a usable schema --------------------------------


def _leave_def(**overrides: dict) -> dict:
    fields = {
        "leave_type": {
            "name": "leave_type",
            "label": "Type",
            "type": "select",
            "options": ["annual"],
        },
        "start_date": {"name": "start_date", "label": "From", "type": "date"},
        "end_date": {"name": "end_date", "label": "To", "type": "date"},
    }
    for name, change in overrides.items():
        fields[name] = {**fields[name], **change}
    return {
        "name": "Custom leave",
        "category": "leave",
        "fields": list(fields.values()),
        "steps": [{"name": "Manager", "assignee": "manager"}],
    }


def test_builder_rejects_leave_types_with_unusable_fields(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    bad = [
        _leave_def(start_date={"type": "text"}),
        _leave_def(end_date={"type": "number"}),
        _leave_def(leave_type={"required": False}),
        _leave_def(leave_type={"type": "text", "options": []}),
        _leave_def(start_date={"required": False}),
    ]
    for body in bad:
        r = ctx.post(admin, f"{API}/definitions", body)
        assert r.status_code == 422, (body["fields"], r.text)
    assert ctx.post(admin, f"{API}/definitions", _leave_def()).status_code == 201


def test_submit_against_a_broken_leave_definition_is_422_not_500(ctx: Ctx) -> None:
    # A definition stored before validation existed (or edited outside the builder).
    with ctx.db() as db, db.begin():
        d = XpWorkflowDefinition(
            key="legacy_leave",
            version=1,
            name="Legacy leave",
            description="",
            category="leave",
            fields=[
                {"name": "leave_type", "label": "Type", "type": "text", "required": False},
                {"name": "start_date", "label": "From", "type": "text", "required": True},
                {"name": "end_date", "label": "To", "type": "date", "required": True},
            ],
            is_active=True,
            created_at=SystemClock().now(),
        )
        db.add(d)
        db.flush()
        db.add(XpWorkflowStep(definition_id=d.id, position=1, name="M", assignee="manager"))
    ayla = ctx.as_role("employee")
    r = _submit(ctx, ayla, "legacy_leave", {"start_date": "next week", "end_date": "2026-12-02"})
    assert r.status_code == 422, r.text


# --- 3. Idempotency keys are bound to the request content ---------------------------


def test_reused_idempotency_key_with_different_content_is_rejected(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    key = {"Idempotency-Key": "leave-req-0002"}
    first = _submit(ctx, ayla, headers=key)
    assert first.status_code == 201
    other = _submit(ctx, ayla, payload={**LEAVE, "end_date": "2026-12-04"}, headers=key)
    assert other.status_code == 422, other.text
    assert other.json()["error"]["code"] == "idempotency_key_reused"
    other_type = _submit(
        ctx, ayla, "general_request", {"subject": "x", "details": "y"}, headers=key
    )
    assert other_type.status_code == 422
    # The identical body still replays the original request.
    same = _submit(ctx, ayla, headers=key)
    assert same.status_code == 200 and same.json()["id"] == first.json()["id"]
    assert len(ayla.get(f"{API}/requests/mine").json()) == 1
