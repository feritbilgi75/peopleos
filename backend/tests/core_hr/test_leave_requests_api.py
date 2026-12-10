"""FR-TIME-009: Module 1 leave-request endpoints over the real Module 4 engine adapter.

No fakes: the ``LeaveRequests`` port is the container's ``WorkflowLeaveRequests``, so each
test runs the workflow engine, its approval policy, the balance check and the ledger booking.
The frozen clock is 2026-11-24 and the test seed has no demo requests.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select, update

from app.modules.core_hr.models import HrLeaveBalance
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/hr/leave"
BODY = {"leave_type": "annual", "start_date": "2026-12-01", "end_date": "2026-12-02"}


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


def _create(ctx: Ctx, c, body: dict | None = None, key: str = "leave-key-0001"):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/requests", body or BODY, headers={"Idempotency-Key": key})


def _denial_reasons(ctx: Ctx) -> list[str]:
    with ctx.db() as db:
        rows = db.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "access.denied")
        ).scalars()
        return [r.details.get("reason") for r in rows]


def test_request_then_manager_approval_books_the_ledger_once(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 3)
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    r = _create(ctx, ayla, {**BODY, "note": "Family visit"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "pending_approval" and req["status_label"] == "Waiting for approval"
    assert req["days"] == "2" or Decimal(str(req["days"])) == 2
    assert req["note"] == "Family visit" and req["can_cancel"] is True

    mine = ayla.get(f"{API}/requests").json()
    assert req["id"] in [m["id"] for m in mine]

    queue = mert.get(f"{API}/approvals").json()
    row = next(q for q in queue if q["id"] == req["id"])
    assert row["can_decide"] is True and row["employee_name"] == "Ayla Demir"

    ok = ctx.post(mert, f"{API}/requests/{req['id']}/decide", {"decision": "approve"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "approved" and ok.json()["status_label"] == "Approved"
    assert _annual_used(ctx, "employee") == Decimal(5)  # booked by the engine's ledger port

    # Same engine: Module 4 shows the same request as approved, and a second decision
    # is refused instead of booking again.
    detail = ayla.get(f"/api/v1/workflows/requests/{req['id']}").json()
    assert detail["instance"]["state"] == "approved"
    again = ctx.post(mert, f"{API}/requests/{req['id']}/decide", {"decision": "approve"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"
    assert _annual_used(ctx, "employee") == Decimal(5)
    ledger = ayla.get(f"{API}/{ctx.employee_id('employee')}/ledger").json()
    assert sum(1 for e in ledger["entries"] if e["source"] == "workflow") == 1


def test_rejection_keeps_the_balance_and_needs_a_note(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 3)
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    req = _create(ctx, ayla).json()
    bare = ctx.post(mert, f"{API}/requests/{req['id']}/decide", {"decision": "reject"})
    assert bare.status_code == 422
    no = ctx.post(
        mert, f"{API}/requests/{req['id']}/decide", {"decision": "reject", "note": "Release week"}
    )
    assert no.status_code == 200, no.text
    assert no.json()["status"] == "rejected" and no.json()["decision_note"] == "Release week"
    assert _annual_used(ctx, "employee") == Decimal(3)


def test_cancel_own_request_only(ctx: Ctx) -> None:
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    req = _create(ctx, ayla).json()
    other = ctx.post(mert, f"{API}/requests/{req['id']}/cancel", {})
    assert other.status_code == 403
    assert "not_owner" in _denial_reasons(ctx)  # committed before the 403
    done = ctx.post(ayla, f"{API}/requests/{req['id']}/cancel", {"reason": "Plans changed"})
    assert done.status_code == 200 and done.json()["status"] == "cancelled"
    assert done.json()["can_cancel"] is False
    twice = ctx.post(ayla, f"{API}/requests/{req['id']}/cancel", {})
    assert twice.status_code == 409
    assert req["id"] not in [q["id"] for q in mert.get(f"{API}/approvals").json()]


def test_insufficient_balance_at_request_and_at_approval(ctx: Ctx) -> None:
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    _set_annual(ctx, "employee", 14, 13)  # 1 day left, the request needs 2
    short = _create(ctx, ayla)
    assert short.status_code == 422 and short.json()["error"]["details"]["field"] == "end_date"

    _set_annual(ctx, "employee", 14, 3)
    req = _create(ctx, ayla, key="leave-key-0002").json()
    _set_annual(ctx, "employee", 14, 14)  # balance used up before the decision
    late = ctx.post(mert, f"{API}/requests/{req['id']}/decide", {"decision": "approve"})
    assert late.status_code == 409 and late.json()["error"]["code"] == "insufficient_balance"
    assert _annual_used(ctx, "employee") == Decimal(14)


def test_overlapping_leave_is_refused_and_nothing_is_saved(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 30, 0)
    ayla = ctx.as_role("employee")
    first = _create(ctx, ayla, {**BODY, "start_date": "2026-12-14", "end_date": "2026-12-15"})
    assert first.status_code == 201, first.text
    clash = _create(
        ctx,
        ayla,
        {**BODY, "start_date": "2026-12-15", "end_date": "2026-12-16"},
        key="leave-key-0002",
    )
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "leave_overlap"
    assert len(ayla.get(f"{API}/requests").json()) == 1  # rolled back, nothing saved
    assert _create(ctx, ayla, key="leave-key-0003").status_code == 201  # 1-2 Dec is free
    # Once cancelled, the days are free again.
    ctx.post(ayla, f"{API}/requests/{first.json()['id']}/cancel", {})
    again = _create(
        ctx,
        ayla,
        {**BODY, "start_date": "2026-12-15", "end_date": "2026-12-16"},
        key="leave-key-0004",
    )
    assert again.status_code == 201, again.text


def test_self_approval_is_refused_with_audit(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    req = _create(ctx, mert)
    assert req.status_code == 201, req.text
    own = ctx.post(mert, f"{API}/requests/{req.json()['id']}/decide", {"decision": "approve"})
    assert own.status_code == 403 and own.json()["error"]["code"] == "self_approval"
    assert "self_approval" in _denial_reasons(ctx)
    assert req.json()["id"] not in [q["id"] for q in mert.get(f"{API}/approvals").json()]


def test_out_of_scope_decisions_are_refused(ctx: Ctx) -> None:
    selin, mert = ctx.as_role("hr_specialist"), ctx.as_role("manager")
    req = _create(ctx, selin)
    assert req.status_code == 201, req.text
    outside = ctx.post(mert, f"{API}/requests/{req.json()['id']}/decide", {"decision": "approve"})
    assert outside.status_code == 403
    assert "not_in_scope" in _denial_reasons(ctx)
    assert req.json()["id"] not in [q["id"] for q in mert.get(f"{API}/approvals").json()]
    # An employee has no approval queue at all.
    assert ctx.as_role("employee").get(f"{API}/approvals").status_code == 403


def test_hr_sees_every_request_but_the_engine_keeps_the_routing(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    _set_annual(ctx, "employee", 14, 3)
    req = _create(ctx, ayla).json()
    selin = ctx.as_role("hr_specialist")
    row = next(q for q in selin.get(f"{API}/approvals").json() if q["id"] == req["id"])
    assert row["can_decide"] is False  # the step is the line manager's
    refused = ctx.post(selin, f"{API}/requests/{req['id']}/decide", {"decision": "approve"})
    assert refused.status_code == 403
    assert "not_assignee" in _denial_reasons(ctx)  # written by the engine, kept on 403
    assert _annual_used(ctx, "employee") == Decimal(3)


def test_idempotent_replay_and_key_rules(ctx: Ctx) -> None:
    _set_annual(ctx, "employee", 14, 3)
    ayla = ctx.as_role("employee")
    first = _create(ctx, ayla, key="leave-key-same")
    replay = _create(ctx, ayla, key="leave-key-same")
    assert first.status_code == 201 and replay.status_code == 200
    assert first.json()["id"] == replay.json()["id"]
    assert sum(1 for r in ayla.get(f"{API}/requests").json() if r["id"] == first.json()["id"]) == 1
    reused = _create(ctx, ayla, {**BODY, "end_date": "2026-12-03"}, key="leave-key-same")
    assert reused.status_code == 422
    assert reused.json()["error"]["code"] == "idempotency_key_reused"
    missing = ctx.post(ayla, f"{API}/requests", BODY)
    assert missing.status_code == 422


def test_writes_need_the_csrf_header(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = ayla.post(f"{API}/requests", json=BODY, headers={"Idempotency-Key": "leave-key-csrf"})
    assert r.status_code == 403
    req = _create(ctx, ayla).json()
    assert ayla.post(f"{API}/requests/{req['id']}/cancel", json={}).status_code == 403
    mert = ctx.as_role("manager")
    decide = mert.post(f"{API}/requests/{req['id']}/decide", json={"decision": "approve"})
    assert decide.status_code == 403
