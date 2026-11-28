"""Workflow engine over HTTP (FR-WORKFLOW-001…009, PDF §4.2.2)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select, update

from app.modules.core_hr.models import HrLeaveBalance
from app.platform.audit.models import AuditEventRow
from app.platform.notifications.models import NtfNotification
from tests.conftest import Ctx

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


def _annual_used(ctx: Ctx, role: str) -> Decimal:
    with ctx.db() as db:
        return db.execute(
            select(HrLeaveBalance.used_days).where(
                HrLeaveBalance.employee_id == ctx.employee_id(role),
                HrLeaveBalance.leave_type == "annual",
            )
        ).scalar_one()


def _submit(ctx: Ctx, c, key: str = "leave_request", payload: dict | None = None, **kw):  # type: ignore[no-untyped-def]
    return ctx.post(
        c, f"{API}/requests", {"definition_key": key, "payload": payload or LEAVE}, **kw
    )


def _denials(ctx: Ctx) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "access.denied")
            ).scalars()
        )


def test_definitions_are_data(ctx: Ctx) -> None:
    c = ctx.as_role("employee")
    defs = {d["key"]: d for d in c.get(f"{API}/definitions").json()}
    assert {"leave_request", "document_approval", "onboarding", "general_request"} <= set(defs)
    assert [s["assignee"] for s in defs["document_approval"]["steps"]] == ["manager", "hr"]
    assert defs["onboarding"]["fulfilment_group"] == "hr"


def test_leave_request_end_to_end(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 3)
    ayla = ctx.as_role("employee")
    r = _submit(ctx, ayla, payload={**LEAVE, "reason": "Family visit"})
    assert r.status_code == 201, r.text
    inst = r.json()
    assert inst["state"] == "pending_approval" and inst["current_task"] == "Line manager approval"
    assert "2 working days" in inst["title"]

    # The manager (and only the manager) sees it in the approval inbox.
    mert = ctx.as_role("manager")
    inbox = mert.get(f"{API}/inbox").json()
    assert [i["instance"]["id"] for i in inbox] == [inst["id"]]
    assert ctx.as_role("hr_specialist").get(f"{API}/inbox").json() == []

    # Notification is delivered asynchronously through the outbox.
    assert ctx.relay() == 1
    note = mert.get("/api/v1/notifications").json()
    assert note["unread"] == 1 and "New request to review" in note["items"][0]["title"]

    task_id = inbox[0]["task_id"]
    ok = ctx.post(mert, f"{API}/tasks/{task_id}/decision", {"action": "approve"})
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    assert _annual_used(ctx, "employee") == Decimal(5)  # balance booked in the same transaction

    detail = ayla.get(f"{API}/requests/{inst['id']}").json()
    assert [(h["from_state"], h["to_state"]) for h in detail["history"]] == [
        ("draft", "submitted"),
        ("submitted", "pending_approval"),
        ("pending_approval", "approved"),
    ]
    assert detail["tasks"][0]["decided_by"] == "Mert Kaya"
    ctx.relay()
    assert ayla.get("/api/v1/notifications").json()["items"][0]["title"].startswith("Approved")

    # Deciding again is an invalid transition, not a second booking.
    again = ctx.post(mert, f"{API}/tasks/{task_id}/decision", {"action": "approve"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"
    assert _annual_used(ctx, "employee") == Decimal(5)


def test_leave_validation_uses_balance_and_pending_requests(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 11)  # 3 days left
    ayla = ctx.as_role("employee")
    assert _submit(ctx, ayla).status_code == 201  # 2 days
    second = _submit(ctx, ayla)  # 2 more, but only 1 is not already requested
    assert second.status_code == 422 and second.json()["error"]["details"]["field"] == "end_date"
    past = _submit(ctx, ayla, payload={**LEAVE, "start_date": "2026-11-02"})
    assert past.status_code == 422
    weekend = _submit(
        ctx, ayla, payload={**LEAVE, "start_date": "2026-11-28", "end_date": "2026-11-29"}
    )
    assert "no working days" in weekend.json()["error"]["message"]
    missing = _submit(ctx, ayla, payload={"leave_type": "annual"})
    assert (
        missing.status_code == 422 and missing.json()["error"]["details"]["field"] == "start_date"
    )
    bad_choice = _submit(ctx, ayla, payload={**LEAVE, "leave_type": "sabbatical"})
    assert bad_choice.status_code == 422


def test_reject_needs_reason_and_notifies_requester(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    inst = _submit(ctx, ayla).json()
    mert = ctx.as_role("manager")
    task = mert.get(f"{API}/inbox").json()[0]["task_id"]
    no_reason = ctx.post(mert, f"{API}/tasks/{task}/decision", {"action": "reject"})
    assert no_reason.status_code == 422
    r = ctx.post(
        mert, f"{API}/tasks/{task}/decision", {"action": "reject", "comment": "Release week"}
    )
    assert r.json()["state"] == "rejected"
    assert _annual_used(ctx, "employee") == Decimal(0)
    ctx.relay()
    body = ayla.get("/api/v1/notifications").json()["items"][0]["body"]
    assert "Release week" in body
    detail = ayla.get(f"{API}/requests/{inst['id']}").json()
    assert detail["history"][-1]["comment"] == "Release week"


def test_only_the_assignee_can_decide_and_denials_are_audited(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    _submit(ctx, ayla)
    task = ctx.as_role("manager").get(f"{API}/inbox").json()[0]["task_id"]

    # Employees lack the permission entirely.
    assert ctx.post(ayla, f"{API}/tasks/{task}/decision", {"action": "approve"}).status_code == 403
    # HR has the permission but is not the assignee of a line-manager step.
    hr = ctx.as_role("hr_specialist")
    denied = ctx.post(hr, f"{API}/tasks/{task}/decision", {"action": "approve"})
    assert denied.status_code == 403
    reasons = [e.details.get("reason") for e in _denials(ctx)]
    assert "missing_permission" in reasons and "not_assignee" in reasons
    # Nothing changed.
    assert ctx.as_role("manager").get(f"{API}/inbox").json()[0]["task_id"] == task


def test_nobody_approves_their_own_request(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    r = _submit(ctx, hr, "general_request", {"subject": "Desk move", "details": "Floor 3"})
    inst = r.json()
    assert hr.get(f"{API}/inbox").json() == []  # own request hidden from own inbox
    task = ctx.as_role("hr_admin").get(f"{API}/inbox").json()[0]["task_id"]
    own = ctx.post(hr, f"{API}/tasks/{task}/decision", {"action": "approve"})
    assert own.status_code == 403
    assert "own_request" in [e.details.get("reason") for e in _denials(ctx)]
    other = ctx.post(ctx.as_role("hr_admin"), f"{API}/tasks/{task}/decision", {"action": "approve"})
    assert other.json()["state"] == "approved"
    assert hr.get(f"{API}/requests/{inst['id']}").json()["instance"]["state"] == "approved"


def test_two_step_document_approval(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    payload = {
        "document_title": "Hybrid exception",
        "document_type": "Policy exception",
        "details": "Three remote days during relocation",
    }
    inst = _submit(ctx, ayla, "document_approval", payload).json()
    assert inst["title"] == "Document approval: Hybrid exception"
    mert = ctx.as_role("manager")
    t1 = mert.get(f"{API}/inbox").json()[0]["task_id"]
    step1 = ctx.post(mert, f"{API}/tasks/{t1}/decision", {"action": "approve"}).json()
    assert step1["state"] == "pending_approval" and step1["current_task"] == "People team review"
    hr = ctx.as_role("hr_specialist")
    t2 = hr.get(f"{API}/inbox").json()[0]["task_id"]
    assert ctx.post(hr, f"{API}/tasks/{t2}/decision", {"action": "approve"}).json()["state"] == (
        "approved"
    )


def test_onboarding_fulfilment_runs_to_completed(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    payload = {
        "starter_name": "Lena Hoffmann",
        "start_date": "2026-12-14",
        "role_title": "Software Engineer",
        "equipment": "Developer laptop",
    }
    inst = _submit(ctx, mert, "onboarding", payload).json()
    hr = ctx.as_role("hr_specialist")
    approval = hr.get(f"{API}/inbox").json()[0]
    approved = ctx.post(hr, f"{API}/tasks/{approval['task_id']}/decision", {"action": "approve"})
    assert approved.json()["state"] == "in_progress"
    follow_up = hr.get(f"{API}/inbox").json()[0]
    assert follow_up["kind"] == "fulfilment" and follow_up["task_name"] == "Prepare first day"
    # An approval action does not apply to a fulfilment task, and vice versa.
    wrong = ctx.post(hr, f"{API}/tasks/{follow_up['task_id']}/decision", {"action": "approve"})
    assert wrong.status_code == 422
    done = ctx.post(hr, f"{API}/tasks/{follow_up['task_id']}/decision", {"action": "complete"})
    assert done.json()["state"] == "completed"
    states = [h["to_state"] for h in mert.get(f"{API}/requests/{inst['id']}").json()["history"]]
    assert states == ["submitted", "pending_approval", "approved", "in_progress", "completed"]


def test_idempotency_key_returns_the_same_instance(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    first = _submit(ctx, ayla, headers={"Idempotency-Key": "leave-req-0001"})
    replay = _submit(ctx, ayla, headers={"Idempotency-Key": "leave-req-0001"})
    assert first.status_code == 201 and replay.status_code == 200
    assert first.json()["id"] == replay.json()["id"]
    assert len(ayla.get(f"{API}/requests/mine").json()) == 1
    # Keys are per user: the same key from someone else is a different request.
    other = _submit(
        ctx,
        ctx.as_role("manager"),
        "general_request",
        {"subject": "x", "details": "y"},
        headers={"Idempotency-Key": "leave-req-0001"},
    )
    assert other.status_code == 201 and other.json()["id"] != first.json()["id"]


def test_cancel_by_requester_and_visibility(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    inst = _submit(ctx, ayla).json()
    # A colleague without a relationship cannot read or cancel it.
    stranger = ctx.as_role("hr_admin")
    assert stranger.get(f"{API}/requests/{inst['id']}").status_code == 200  # HR reads all
    peer = ctx.as_role("system_admin")
    assert peer.get(f"{API}/requests/{inst['id']}").status_code == 403  # no experience access
    # The manager sees it as the assignee.
    assert ctx.as_role("manager").get(f"{API}/requests/{inst['id']}").json()["my_task_id"]

    r = ctx.post(ayla, f"{API}/requests/{inst['id']}/cancel", {"reason": "Plans changed"})
    assert r.json()["state"] == "cancelled"
    assert ctx.as_role("manager").get(f"{API}/inbox").json() == []
    again = ctx.post(ayla, f"{API}/requests/{inst['id']}/cancel", {})
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_transition"


def test_requests_are_private_to_participants(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    inst = _submit(ctx, mert, "general_request", {"subject": "Parking", "details": "Spot"}).json()
    ayla = ctx.as_role("employee")
    assert ayla.get(f"{API}/requests/{inst['id']}").status_code == 403
    assert ctx.post(ayla, f"{API}/requests/{inst['id']}/cancel", {}).status_code == 403
    assert "not_participant" in [e.details.get("reason") for e in _denials(ctx)]
    assert ayla.get(f"{API}/requests").status_code == 403  # HR-only list


def test_hr_lists_all_requests(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    _submit(ctx, ctx.as_role("employee"))
    page = ctx.as_role("hr_specialist").get(f"{API}/requests", params={"state": "pending_approval"})
    assert page.json()["total"] == 1


def test_builder_creates_a_versioned_definition_that_executes(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    body = {
        "name": "Equipment request",
        "description": "Ask for a monitor, chair or headset.",
        "category": "general",
        "fields": [
            {"name": "item", "label": "Item", "type": "select", "options": ["Monitor", "Chair"]},
            {"name": "why", "label": "Why", "type": "textarea", "required": False},
        ],
        "steps": [
            {"name": "Manager check", "assignee": "manager"},
            {"name": "HR admin sign-off", "assignee": "hr_admin"},
        ],
    }
    created = ctx.post(admin, f"{API}/definitions", body)
    assert created.status_code == 201, created.text
    d = created.json()
    assert d["key"] == "equipment_request" and d["version"] == 1
    # HR specialists may not edit definitions.
    assert ctx.post(ctx.as_role("hr_specialist"), f"{API}/definitions", body).status_code == 403

    ayla = ctx.as_role("employee")
    inst = _submit(ctx, ayla, "equipment_request", {"item": "Monitor"}).json()
    mert = ctx.as_role("manager")

    # A new version applies to new requests; a request still running keeps its own definition.
    # Version 2 is saved while the first request waits for its first decision, and version 2
    # has one step only: if the running request followed it, the manager's approval would end it.
    v2 = ctx.post(
        admin,
        f"{API}/definitions",
        {**body, "key": "equipment_request", "steps": body["steps"][:1]},
    )
    assert v2.json()["version"] == 2
    assert ayla.get(f"{API}/requests/{inst['id']}").json()["instance"]["state"] == (
        "pending_approval"
    )
    t = mert.get(f"{API}/inbox").json()[0]["task_id"]
    after_manager = ctx.post(mert, f"{API}/tasks/{t}/decision", {"action": "approve"}).json()
    assert after_manager["state"] == "pending_approval"
    running = ayla.get(f"{API}/requests/{inst['id']}").json()
    assert running["instance"]["state"] == "pending_approval"
    assert running["instance"]["current_task"] == "HR admin sign-off"
    assert [x["name"] for x in running["tasks"]] == ["Manager check", "HR admin sign-off"]
    t2 = admin.get(f"{API}/inbox").json()[0]["task_id"]
    assert ctx.post(admin, f"{API}/tasks/{t2}/decision", {"action": "approve"}).json()["state"] == (
        "approved"
    )
    assert ayla.get(f"{API}/requests/{inst['id']}").json()["instance"]["state"] == "approved"

    # A request opened after the new version follows it: one step, approved by the manager alone.
    fresh = _submit(ctx, ayla, "equipment_request", {"item": "Chair"}).json()
    assert fresh["current_task"] == "Manager check"
    t3 = mert.get(f"{API}/inbox").json()[0]["task_id"]
    done = ctx.post(mert, f"{API}/tasks/{t3}/decision", {"action": "approve"}).json()
    assert done["state"] == "approved"
    assert [x["name"] for x in ayla.get(f"{API}/requests/{fresh['id']}").json()["tasks"]] == [
        "Manager check"
    ]
    keys = [x["key"] for x in ayla.get(f"{API}/definitions").json()]
    assert keys.count("equipment_request") == 1

    # Retiring hides it from new requests.
    assert (
        admin.delete(f"{API}/definitions/equipment_request", headers=ctx.csrf(admin)).status_code
        == 204
    )
    assert _submit(ctx, ayla, "equipment_request", {"item": "Chair"}).status_code == 404


def test_builder_validation(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    base = {
        "name": "Thing",
        "category": "general",
        "fields": [{"name": "a", "label": "A", "type": "text"}],
        "steps": [{"name": "S", "assignee": "hr"}],
    }
    dup = {**base, "fields": [base["fields"][0], base["fields"][0]]}
    assert ctx.post(admin, f"{API}/definitions", dup).status_code == 422
    no_opts = {**base, "fields": [{"name": "a", "label": "A", "type": "select"}]}
    assert ctx.post(admin, f"{API}/definitions", no_opts).status_code == 422
    leave_without_dates = {**base, "category": "leave"}
    assert ctx.post(admin, f"{API}/definitions", leave_without_dates).status_code == 422
    bad_step = {**base, "steps": [{"name": "S", "assignee": "anyone"}]}
    assert ctx.post(admin, f"{API}/definitions", bad_step).status_code == 422
    no_steps = {**base, "steps": []}
    assert ctx.post(admin, f"{API}/definitions", no_steps).status_code == 422


def test_transitions_notifications_and_audit_commit_together(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    _submit(ctx, ayla)
    with ctx.db() as db:
        events = [
            e.event_type
            for e in db.execute(select(AuditEventRow).order_by(AuditEventRow.id)).scalars()
        ]
        assert "workflow.submitted" in events
        assert db.execute(select(NtfNotification)).first() is None  # not sent yet
    ctx.relay()
    ctx.relay()  # a second pass delivers nothing new
    with ctx.db() as db:
        assert len(db.execute(select(NtfNotification)).all()) == 1


def test_summary_counts(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 0)
    ayla = ctx.as_role("employee")
    _submit(ctx, ayla)
    assert ayla.get("/api/v1/experience/summary").json()["open_requests"] == 1
    assert (
        ctx.as_role("manager").get("/api/v1/experience/summary").json()["awaiting_my_decision"] == 1
    )
