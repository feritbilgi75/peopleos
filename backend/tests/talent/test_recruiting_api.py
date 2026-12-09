"""Module 2 recruitment and applicant tracking: API tests (MODULE2_PLAN.md section 3.1).

Roles: the manager (Mert Kaya) is the hiring manager. HR specialist (Selin) runs the pipeline.
HR admin (Deniz) approves requisitions and can decide. The employee (Ayla) is a panelist.
Every acceptance criterion of slice 2.2.1 has at least one test here.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.talent.recruiting.models import TaCandidate, TaRequisition
from app.platform.audit.models import AuditEventRow
from app.platform.notifications.models import NtfNotification, NtfOutboxEvent
from tests.conftest import Ctx

API = "/api/v1/talent/recruiting"
CV = "Senior engineer. Python and Postgres services, mentoring a team of four."
RATINGS = {"technical": 4, "communication": 5, "collaboration": 4, "motivation": 3}


# --- Helpers ----------------------------------------------------------------------------


def _employee(ctx: Ctx, role: str) -> HrEmployee:
    with ctx.db() as db:
        return db.execute(
            select(HrEmployee).where(HrEmployee.id == ctx.employee_id(role))
        ).scalar_one()


def _other_department_employee(ctx: Ctx, not_dept: int) -> int:
    """Any employee outside a department who does not report to the manager."""
    with ctx.db() as db:
        return db.execute(
            select(HrEmployee.id).where(HrEmployee.department_id != not_dept).limit(1)
        ).scalar_one()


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


def _body(ctx: Ctx, *, manager_role: str = "manager", **over: Any) -> dict[str, Any]:
    e = _employee(ctx, manager_role)
    body: dict[str, Any] = {
        "title": "Senior backend engineer",
        "department_id": e.department_id,
        "hiring_manager_employee_id": e.id,
        "headcount": 1,
        "visibility": "external",
        "skills": [
            {"skill_key": "python", "min_level": 4, "weight": 4, "required": True},
            {"skill_key": "sql", "min_level": 3, "weight": 2, "required": False},
        ],
        "keywords": [{"term": "kubernetes", "weight": 2}],
    }
    body.update(over)
    return body


def _open_requisition(ctx: Ctx, creator: TestClient, approver: TestClient, **over: Any) -> int:
    r = ctx.post(creator, f"{API}/requisitions", _body(ctx, **over))
    assert r.status_code == 201, r.text
    req_id = r.json()["id"]
    assert ctx.post(creator, f"{API}/requisitions/{req_id}/submit").status_code == 200
    ok = ctx.post(approver, f"{API}/requisitions/{req_id}/approve")
    assert ok.status_code == 200, ok.text
    return req_id


def _candidate(
    ctx: Ctx, hr: TestClient, name: str = "Nora Brandt", email: str = "nora.brandt@mail.example"
) -> int:
    r = ctx.post(
        hr, f"{API}/candidates", {"display_name": name, "email": email, "source": "referral"}
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _apply(ctx: Ctx, hr: TestClient, req_id: int, cand_id: int | None = None, cv: str = CV) -> int:
    cand_id = cand_id or _candidate(ctx, hr)
    r = ctx.post(
        hr,
        f"{API}/applications",
        {"candidate_id": cand_id, "requisition_id": req_id, "cv_text": cv},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _move(ctx: Ctx, hr: TestClient, app_id: int, stage: str, reason: str | None = None) -> Any:
    return ctx.post(hr, f"{API}/applications/{app_id}/stage", {"stage": stage, "reason": reason})


def _advance(ctx: Ctx, hr: TestClient, app_id: int, to: str) -> None:
    for stage in ("screening", "interview", "offer"):
        assert _move(ctx, hr, app_id, stage).status_code == 200
        if stage == to:
            return


def _when(ctx: Ctx, days: int = 3) -> str:
    return (ctx.clock.now() + timedelta(days=days)).isoformat()


def _schedule(
    ctx: Ctx, hr: TestClient, app_id: int, panel: list[int], kind: str = "technical"
) -> Any:
    return ctx.post(
        hr,
        f"{API}/applications/{app_id}/interviews",
        {
            "kind": kind,
            "scheduled_at": _when(ctx),
            "duration_min": 60,
            "panelist_employee_ids": panel,
        },
    )


def _decide(
    ctx: Ctx, client: TestClient, app_id: int, outcome: str = "hire", reason: str = "Strong fit."
) -> Any:
    body: dict[str, Any] = {"outcome": outcome, "reason": reason}
    if outcome == "hire":
        body["start_date"] = (ctx.clock.now() + timedelta(days=30)).date().isoformat()
    return ctx.post(client, f"{API}/applications/{app_id}/decision", body)


@pytest.fixture
def req_id(ctx: Ctx, hiring_manager: TestClient, hr_admin: TestClient) -> int:
    """An open requisition for the manager, approved by HR admin."""
    return _open_requisition(ctx, hiring_manager, hr_admin)


# --- Requisitions -----------------------------------------------------------------------


def test_manager_raises_requisition_for_own_team(ctx: Ctx, hiring_manager: TestClient) -> None:
    r = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "draft" and body["created_by_me"] is True
    assert [s["skill_key"] for s in body["skills"]] == ["python", "sql"]
    assert body["keywords"] == [{"term": "kubernetes", "weight": 2}]
    # A direct report may be the hiring manager too.
    ayla = ctx.employee_id("employee")
    again = ctx.post(
        hiring_manager, f"{API}/requisitions", _body(ctx, hiring_manager_employee_id=ayla)
    )
    assert again.status_code == 201, again.text
    assert [e.event_type for e in _audit(ctx, "requisition.created")] == ["requisition.created"] * 2


def test_manager_cannot_raise_for_other_department(ctx: Ctx, hiring_manager: TestClient) -> None:
    mert = _employee(ctx, "manager")
    outsider = _other_department_employee(ctx, mert.department_id)
    with ctx.db() as db:
        other_dept = db.get(HrEmployee, outsider).department_id  # type: ignore[union-attr]
    r = ctx.post(
        hiring_manager,
        f"{API}/requisitions",
        _body(ctx, hiring_manager_employee_id=outsider, department_id=other_dept),
    )
    assert r.status_code == 403
    assert len(_denials(ctx, "hiring_manager_out_of_scope")) == 1
    assert not _audit(ctx, "requisition.created")


def test_creator_cannot_approve_own_requisition(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient
) -> None:
    r = ctx.post(hr, f"{API}/requisitions", _body(ctx))
    req_id = r.json()["id"]
    assert ctx.post(hr, f"{API}/requisitions/{req_id}/submit").status_code == 200
    own = ctx.post(hr, f"{API}/requisitions/{req_id}/approve")
    assert own.status_code == 403
    denial = _denials(ctx, "self_approval")
    assert len(denial) == 1 and denial[0].target == f"requisition:{req_id}"
    shown = hr.get(f"{API}/requisitions/{req_id}").json()
    assert shown["status"] == "pending" and shown["can_approve"] is False
    # Rejecting it is refused for the same reason.
    assert (
        ctx.post(hr, f"{API}/requisitions/{req_id}/reject", {"reason": "Nope."}).status_code == 403
    )
    # A different HR person can approve.
    assert ctx.post(hr_admin, f"{API}/requisitions/{req_id}/approve").status_code == 200


def test_hr_approves_and_requisition_opens(
    ctx: Ctx, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    created = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx)).json()
    sub = ctx.post(hiring_manager, f"{API}/requisitions/{created['id']}/submit").json()
    assert sub["status"] == "pending"
    ok = ctx.post(hr_admin, f"{API}/requisitions/{created['id']}/approve")
    assert ok.status_code == 200
    assert ok.json()["status"] == "open" and ok.json()["opened_at"] is not None
    assert [e.event_type for e in _audit(ctx, "requisition.approved")] == ["requisition.approved"]
    # The creator is told once the worker delivers the outbox.
    ctx.relay()
    with ctx.db() as db:
        titles = [
            n.title
            for n in db.execute(
                select(NtfNotification).where(
                    NtfNotification.recipient_user_id == ctx.user_id("manager")
                )
            ).scalars()
        ]
        approval = (
            db.execute(
                select(NtfOutboxEvent).where(
                    NtfOutboxEvent.event_type == "requisition.approval_requested"
                )
            )
            .scalars()
            .all()
        )
    assert "Your requisition was approved" in titles
    assert len(approval) == 1


def test_rejected_requisition_returns_to_draft_with_reason(
    ctx: Ctx, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    rid = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx)).json()["id"]
    ctx.post(hiring_manager, f"{API}/requisitions/{rid}/submit")
    r = ctx.post(
        hr_admin, f"{API}/requisitions/{rid}/reject", {"reason": "Headcount is not budgeted."}
    )
    assert r.status_code == 200
    assert r.json()["status"] == "draft"
    assert r.json()["rejection_reason"] == "Headcount is not budgeted."
    # The creator edits and sends it again.
    edit = hiring_manager.patch(
        f"{API}/requisitions/{rid}", json=_body(ctx, headcount=2), headers=ctx.csrf(hiring_manager)
    )
    assert edit.status_code == 200 and edit.json()["headcount"] == 2
    assert (
        ctx.post(hiring_manager, f"{API}/requisitions/{rid}/submit").json()["rejection_reason"]
        is None
    )


def test_requisition_visibility_follows_role(
    ctx: Ctx, hiring_manager: TestClient, hr: TestClient, hr_admin: TestClient, employee: TestClient
) -> None:
    before = {r["id"] for r in hiring_manager.get(f"{API}/requisitions").json()}
    mine = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx)).json()["id"]
    # HR raises one for someone else's team: the manager must not see it.
    deniz = ctx.employee_id("hr_admin")
    other = ctx.post(
        hr,
        f"{API}/requisitions",
        _body(ctx, manager_role="hr_admin", hiring_manager_employee_id=deniz),
    ).json()["id"]
    seen = {r["id"] for r in hiring_manager.get(f"{API}/requisitions").json()}
    assert seen == before | {mine}
    everything = {r["id"] for r in hr_admin.get(f"{API}/requisitions").json()}
    assert {mine, other} <= everything and before <= everything
    assert len(everything) > len(seen)  # HR sees requisitions the manager does not
    assert hiring_manager.get(f"{API}/requisitions/{other}").status_code == 404
    assert len(_denials(ctx, "out_of_scope")) == 1
    assert employee.get(f"{API}/requisitions").status_code == 403


def test_employee_cannot_list_requisitions(ctx: Ctx, employee: TestClient) -> None:
    r = employee.get(f"{API}/requisitions")
    assert r.status_code == 403
    assert _audit(ctx, "access.denied")


def test_requisition_status_changes_and_blocks_applications(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    cand = _candidate(ctx, hr)
    hold = ctx.post(hr, f"{API}/requisitions/{req_id}/status", {"status": "on_hold"})
    assert hold.status_code == 200 and hold.json()["status"] == "on_hold"
    blocked = ctx.post(hr, f"{API}/applications", {"candidate_id": cand, "requisition_id": req_id})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "requisition_not_open"
    assert (
        ctx.post(hr, f"{API}/requisitions/{req_id}/status", {"status": "open"}).status_code == 200
    )
    closed = ctx.post(hr, f"{API}/requisitions/{req_id}/status", {"status": "closed"})
    assert closed.json()["status"] == "closed" and closed.json()["closed_at"] is not None
    again = ctx.post(hr, f"{API}/requisitions/{req_id}/status", {"status": "open"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_status_change"
    assert len(_audit(ctx, "requisition.status_changed")) == 3


def test_idempotency_key_replays_the_same_requisition(ctx: Ctx, hiring_manager: TestClient) -> None:
    headers = {"Idempotency-Key": "req-key-0001"}
    first = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx), headers=headers)
    second = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx), headers=headers)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    listed = [r["id"] for r in hiring_manager.get(f"{API}/requisitions").json()]
    assert listed.count(first.json()["id"]) == 1
    other = ctx.post(
        hiring_manager, f"{API}/requisitions", _body(ctx, title="A different role"), headers=headers
    )
    assert other.status_code == 422 and other.json()["error"]["code"] == "idempotency_key_reused"


# --- Candidates and applications --------------------------------------------------------


def test_duplicate_candidate_email_is_409(ctx: Ctx, hr: TestClient) -> None:
    _candidate(ctx, hr, email="same@mail.example")
    dup = ctx.post(
        hr, f"{API}/candidates", {"display_name": "Someone Else", "email": "SAME@mail.example"}
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "candidate_exists"


def test_duplicate_application_is_409(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    cand = _candidate(ctx, hr)
    _apply(ctx, hr, req_id, cand)
    dup = ctx.post(hr, f"{API}/applications", {"candidate_id": cand, "requisition_id": req_id})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "already_applied"
    board = hr.get(f"{API}/requisitions/{req_id}/pipeline").json()
    assert board["columns"][0]["count"] == 1


def test_application_idempotency_key_replays_without_a_second_row(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    cand = _candidate(ctx, hr)
    body = {"candidate_id": cand, "requisition_id": req_id, "cv_text": CV}
    headers = {"Idempotency-Key": "app-key-0001"}
    first = ctx.post(hr, f"{API}/applications", body, headers=headers)
    second = ctx.post(hr, f"{API}/applications", body, headers=headers)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(_audit(ctx, "application.created")) == 1


def test_application_for_unknown_candidate_or_requisition_is_422(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    for body, field in (
        ({"candidate_id": 9999, "requisition_id": req_id}, "candidate_id"),
        ({"candidate_id": _candidate(ctx, hr), "requisition_id": 9999}, "requisition_id"),
    ):
        r = ctx.post(hr, f"{API}/applications", body)
        assert r.status_code == 422
        assert r.json()["error"]["details"]["field"] == field


# --- Screening --------------------------------------------------------------------------


def test_screen_returns_explained_score(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    app_id = _apply(ctx, hr, req_id)
    r = ctx.post(hr, f"{API}/applications/{app_id}/screen")
    assert r.status_code == 200, r.text
    body = r.json()
    # Weights: python 4, sql 2, kubernetes 2. The CV has Python and Postgres (a SQL synonym).
    assert body["matched_weight"] == 6 and body["total_weight"] == 8
    assert body["score"] == 75.0
    terms = {t["label"]: t for t in body["terms"]}
    assert terms["Python"]["matched"] and terms["Python"]["snippets"]
    assert terms["kubernetes"]["matched"] is False and terms["kubernetes"]["snippets"] == []
    assert body["missing_required"] == []
    assert body["rules_version"]
    assert [e.event_type for e in _audit(ctx, "screening.scored")] == ["screening.scored"]
    shown = hr.get(f"{API}/applications/{app_id}").json()["screening"]
    assert shown["score"] == 75.0


def test_missing_required_skill_is_reported_not_rejected(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id, cv="Experienced in SQL and nothing else.")
    body = ctx.post(hr, f"{API}/applications/{app_id}/screen").json()
    assert body["missing_required"] == ["Python"]
    assert hr.get(f"{API}/applications/{app_id}").json()["stage"] == "applied"


def test_empty_cv_scores_zero_and_does_not_fail(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    app_id = _apply(ctx, hr, req_id, cv="")
    r = ctx.post(hr, f"{API}/applications/{app_id}/screen")
    assert r.status_code == 200
    assert r.json()["score"] == 0.0 and r.json()["note"] == "No text to screen."


def test_name_change_does_not_change_score(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    first = _apply(ctx, hr, req_id, _candidate(ctx, hr, "Nora Brandt", "nora@mail.example"))
    second = _apply(ctx, hr, req_id, _candidate(ctx, hr, "Kofi Mensah", "kofi@mail.example"))
    a = ctx.post(hr, f"{API}/applications/{first}/screen").json()
    b = ctx.post(hr, f"{API}/applications/{second}/screen").json()
    assert (a["score"], a["terms"]) == (b["score"], b["terms"])
    # Rename the first candidate straight in the database and score again.
    with ctx.db() as db, db.begin():
        db.execute(update(TaCandidate).values(display_name="Completely Different Name"))
    again = ctx.post(hr, f"{API}/applications/{first}/screen").json()
    assert (again["score"], again["terms"]) == (a["score"], a["terms"])


def test_rescreening_keeps_history_and_is_deterministic(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    runs = [ctx.post(hr, f"{API}/applications/{app_id}/screen").json() for _ in range(2)]
    assert runs[0]["score"] == runs[1]["score"] and runs[0]["terms"] == runs[1]["terms"]
    assert runs[0]["id"] != runs[1]["id"]


# --- Stages -----------------------------------------------------------------------------


def test_stage_move_writes_history_and_audit(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    app_id = _apply(ctx, hr, req_id)
    assert _move(ctx, hr, app_id, "screening").status_code == 200
    assert _move(ctx, hr, app_id, "interview").status_code == 200
    detail = hr.get(f"{API}/applications/{app_id}").json()
    assert [(e["from_stage"], e["to_stage"]) for e in detail["history"]] == [
        (None, "applied"),
        ("applied", "screening"),
        ("screening", "interview"),
    ]
    events = _audit(ctx, "application.stage_changed")
    assert [(e.details["from"], e.details["to"]) for e in events] == [
        ("applied", "screening"),
        ("screening", "interview"),
    ]
    assert all(e.target == f"application:{app_id}" for e in events)
    assert detail["allowed_moves"] == ["offer", "rejected", "withdrawn"]


@pytest.mark.parametrize(
    ("moves", "bad", "code"),
    [
        ([], "offer", "invalid_transition"),  # skipping stages
        (["screening"], "applied", "invalid_transition"),  # going back
        (["screening", "interview", "offer"], "hired", "decision_required"),
        (["screening", "interview", "offer"], "interview", "invalid_transition"),
    ],
)
def test_invalid_stage_move_is_409(
    ctx: Ctx, hr: TestClient, req_id: int, moves: list[str], bad: str, code: str
) -> None:
    app_id = _apply(ctx, hr, req_id)
    for m in moves:
        assert _move(ctx, hr, app_id, m).status_code == 200
    r = _move(ctx, hr, app_id, bad)
    assert r.status_code == 409 and r.json()["error"]["code"] == code
    # Nothing changed and nothing was audited for the refused move.
    assert hr.get(f"{API}/applications/{app_id}").json()["stage"] == (
        moves[-1] if moves else "applied"
    )
    assert len(_audit(ctx, "application.stage_changed")) == len(moves)


def test_ending_an_application_needs_a_reason_and_is_final(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    assert _move(ctx, hr, app_id, "rejected").status_code == 422
    done = _move(ctx, hr, app_id, "rejected", "Not enough Python.")
    assert done.status_code == 200 and done.json()["stage"] == "rejected"
    assert done.json()["allowed_moves"] == []
    after = _move(ctx, hr, app_id, "screening")
    assert after.status_code == 409 and after.json()["error"]["code"] == "invalid_transition"


def test_manager_cannot_move_stages(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    assert _move(ctx, hiring_manager, app_id, "screening").status_code == 403
    assert hr.get(f"{API}/applications/{app_id}").json()["stage"] == "applied"


# --- Interviews and feedback ------------------------------------------------------------


def test_interview_needs_interview_stage_and_a_valid_panel(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    ayla = ctx.employee_id("employee")
    early = _schedule(ctx, hr, app_id, [ayla])
    assert early.status_code == 409 and early.json()["error"]["code"] == "not_at_interview_stage"
    _advance(ctx, hr, app_id, "interview")
    for panel in ([], list(range(1, 7))):
        assert _schedule(ctx, hr, app_id, panel).status_code == 422
    ghost = _schedule(ctx, hr, app_id, [987_654])
    assert (
        ghost.status_code == 422
        and ghost.json()["error"]["details"]["field"] == "panelist_employee_ids"
    )
    past = ctx.post(
        hr,
        f"{API}/applications/{app_id}/interviews",
        {
            "kind": "panel",
            "scheduled_at": (ctx.clock.now() - timedelta(days=1)).isoformat(),
            "panelist_employee_ids": [ayla],
        },
    )
    assert past.status_code == 422
    ok = _schedule(ctx, hr, app_id, [ayla, ayla])  # a repeated person counts once
    assert ok.status_code == 201 and len(ok.json()["panelists"]) == 1
    assert [e.event_type for e in _audit(ctx, "interview.scheduled")] == ["interview.scheduled"]
    ctx.relay()
    with ctx.db() as db:
        got = (
            db.execute(
                select(NtfNotification.title).where(
                    NtfNotification.recipient_user_id == ctx.user_id("employee")
                )
            )
            .scalars()
            .all()
        )
    assert "You are on an interview panel" in got


def test_only_panelist_can_submit_feedback(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, employee: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "interview")
    interview = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()
    body = {"ratings": RATINGS, "recommendation": "yes", "notes": "Clear thinker."}
    outsider = ctx.post(hiring_manager, f"{API}/interviews/{interview['id']}/feedback", body)
    assert outsider.status_code == 403
    denial = _denials(ctx, "not_panelist")
    assert len(denial) == 1 and denial[0].target == f"interview:{interview['id']}"
    ok = ctx.post(employee, f"{API}/interviews/{interview['id']}/feedback", body)
    assert ok.status_code == 201, ok.text
    assert [e.event_type for e in _audit(ctx, "interview.feedback_submitted")] == [
        "interview.feedback_submitted"
    ]
    # Everyone on the panel has answered, so the interview is complete.
    assert hr.get(f"{API}/applications/{app_id}").json()["interviews"][0]["status"] == "completed"


def test_feedback_once_per_panelist(
    ctx: Ctx, hr: TestClient, employee: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()["id"]
    body = {"ratings": RATINGS, "recommendation": "yes", "notes": ""}
    assert ctx.post(employee, f"{API}/interviews/{iid}/feedback", body).status_code == 201
    second = ctx.post(employee, f"{API}/interviews/{iid}/feedback", body)
    assert second.status_code == 409 and second.json()["error"]["code"] == "feedback_exists"
    assert len(_audit(ctx, "interview.feedback_submitted")) == 1


def test_feedback_validation_and_cancelled_interview(
    ctx: Ctx, hr: TestClient, employee: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()["id"]
    url = f"{API}/interviews/{iid}/feedback"
    for bad in (
        {"ratings": {**RATINGS, "technical": 6}, "recommendation": "yes"},
        {"ratings": {"technical": 3}, "recommendation": "yes"},
        {"ratings": {**RATINGS, "charm": 5}, "recommendation": "yes"},
        {"ratings": RATINGS, "recommendation": "maybe"},
        {"ratings": RATINGS, "recommendation": "yes", "notes": "x" * 2001},
    ):
        assert ctx.post(employee, url, bad).status_code == 422, bad
    assert ctx.post(hr, f"{API}/interviews/{iid}/cancel").status_code == 200
    late = ctx.post(employee, url, {"ratings": RATINGS, "recommendation": "yes"})
    assert late.status_code == 409 and late.json()["error"]["code"] == "interview_cancelled"


def test_panelist_cannot_read_others_feedback_before_submitting(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, employee: TestClient, hr_admin: TestClient
) -> None:
    # Deniz is the hiring manager, so the manager (Mert) is only a panelist here.
    rid = _open_requisition(
        ctx,
        hr,
        hr_admin,
        manager_role="hr_admin",
        department_id=_employee(ctx, "hr_admin").department_id,
    )
    app_id = _apply(ctx, hr, rid)
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(
        ctx, hr, app_id, [ctx.employee_id("manager"), ctx.employee_id("employee")], "panel"
    ).json()["id"]
    feedback = f"{API}/applications/{app_id}/feedback"
    body = {"ratings": RATINGS, "recommendation": "strong_yes", "notes": "Hire."}
    assert ctx.post(employee, f"{API}/interviews/{iid}/feedback", body).status_code == 201
    # Mert has not answered: he sees nothing, not even that Ayla did.
    assert hiring_manager.get(feedback).json() == []
    # He cannot open the application itself either.
    assert hiring_manager.get(f"{API}/applications/{app_id}").status_code == 404
    assert (
        ctx.post(
            hiring_manager, f"{API}/interviews/{iid}/feedback", {**body, "notes": "Mine."}
        ).status_code
        == 201
    )
    mine = hiring_manager.get(feedback).json()
    assert [f["notes"] for f in mine] == ["Mine."]
    # HR reads both.
    assert {f["notes"] for f in hr_admin.get(feedback).json()} == {"Hire.", "Mine."}


def test_interviews_mine_shows_a_summary_without_score_or_other_feedback(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id, _candidate(ctx, hr, "Nora Brandt", "nora@mail.example"))
    ctx.post(hr, f"{API}/applications/{app_id}/screen")
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()["id"]
    rows = employee.get(f"{API}/interviews/mine").json()
    row = next(r for r in rows if r["id"] == iid)
    assert row["candidate_name"] == "Nora Brandt" and row["cv_text"] == CV
    assert "Python" in row["required_skills"]
    flat = str(row)
    assert "nora@mail.example" not in flat and "score" not in flat and "referral" not in flat
    assert all(set(r) == set(row) for r in rows)  # every row has the same, short shape
    # Someone who is on no panel for this interview does not see it.
    assert iid not in [r["id"] for r in hr_admin.get(f"{API}/interviews/mine").json()]


# --- Decision ---------------------------------------------------------------------------


def test_hire_decision_requires_offer_stage(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "interview")
    r = _decide(ctx, hiring_manager, app_id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_at_offer"
    assert not _audit(ctx, "hire.decided")


def test_hire_decision_emits_candidate_hired_once(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    calls: list[tuple[int, Any]] = []

    class Spy:
        def on_hired(self, application_id: int, start_date: Any) -> None:
            calls.append((application_id, start_date))

    ctx.client.app.state.container.ports.hire_listener = lambda _db: Spy()
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "offer")
    r = _decide(ctx, hiring_manager, app_id, "hire", "Best candidate by far.")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stage"] == "hired" and body["decision"]["outcome"] == "hire"
    assert body["decision"]["reason"] == "Best candidate by far."
    # A second decision is refused and emits nothing.
    again = _decide(ctx, hiring_manager, app_id)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"
    with ctx.db() as db:
        events = (
            db.execute(select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == "candidate.hired"))
            .scalars()
            .all()
        )
    assert len(events) == 1
    data = events[0].payload["data"]
    assert data["application_id"] == app_id and data["requisition_id"] == req_id
    assert set(data) == {"application_id", "requisition_id", "start_date", "position_id"}
    assert [c[0] for c in calls] == [app_id]
    assert [e.event_type for e in _audit(ctx, "hire.decided")] == ["hire.decided"]


def test_reject_decision_ends_the_application_without_the_hire_event(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "offer")
    r = _decide(ctx, hiring_manager, app_id, "reject", "Salary expectations do not match.")
    assert r.status_code == 200 and r.json()["stage"] == "rejected"
    with ctx.db() as db:
        assert (
            not db.execute(
                select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == "candidate.hired")
            )
            .scalars()
            .all()
        )


def test_requisition_closes_when_headcount_filled(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    rid = _open_requisition(ctx, hiring_manager, hr_admin, headcount=2)
    apps = [
        _apply(ctx, hr, rid, _candidate(ctx, hr, f"Person {i}", f"p{i}@mail.example"))
        for i in range(3)
    ]
    for a in apps:
        _advance(ctx, hr, a, "offer")
    assert _decide(ctx, hiring_manager, apps[0]).status_code == 200
    mid = hr.get(f"{API}/requisitions/{rid}").json()
    assert mid["status"] == "open" and mid["hired_count"] == 1
    assert _decide(ctx, hiring_manager, apps[1]).status_code == 200
    done = hr.get(f"{API}/requisitions/{rid}").json()
    assert done["status"] == "closed" and done["hired_count"] == 2 and done["closed_at"]
    # The third application stays at the offer stage and can no longer move.
    third = hr.get(f"{API}/applications/{apps[2]}").json()
    assert (
        third["stage"] == "offer" and third["allowed_moves"] == [] and third["can_decide"] is False
    )
    late = _decide(ctx, hiring_manager, apps[2])
    assert late.status_code == 409 and late.json()["error"]["code"] == "requisition_not_open"
    closed_events = [
        e for e in _audit(ctx, "requisition.status_changed") if e.details.get("reason") == "filled"
    ]
    assert len(closed_events) == 1


def test_hire_beyond_headcount_is_refused_even_if_the_requisition_still_looks_open(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    """Two hires racing on the last opening: the second one must see the count under the
    requisition lock and stop. SQLite has no row locks, so the test stands in for the race
    by putting the filled requisition back to open, as the late reader would have seen it."""
    rid = _open_requisition(ctx, hiring_manager, hr_admin, headcount=1)
    apps = [
        _apply(ctx, hr, rid, _candidate(ctx, hr, f"Racer {i}", f"racer{i}@mail.example"))
        for i in range(2)
    ]
    for a in apps:
        _advance(ctx, hr, a, "offer")
    assert _decide(ctx, hiring_manager, apps[0]).status_code == 200
    with ctx.db() as db, db.begin():
        db.execute(update(TaRequisition).where(TaRequisition.id == rid).values(status="open"))
    second = _decide(ctx, hiring_manager, apps[1])
    assert second.status_code == 409 and second.json()["error"]["code"] == "requisition_full"
    assert hr.get(f"{API}/requisitions/{rid}").json()["hired_count"] == 1
    assert hr.get(f"{API}/applications/{apps[1]}").json()["stage"] == "offer"


@pytest.mark.skipif(
    "postgresql" not in __import__("os").environ.get("PEOPLEOS_TEST_DATABASE_URL", ""),
    reason="needs PostgreSQL row locking",
)
def test_two_concurrent_hires_do_not_exceed_headcount(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    rid = _open_requisition(ctx, hiring_manager, hr_admin, headcount=1)
    apps = [
        _apply(ctx, hr, rid, _candidate(ctx, hr, f"Racer {i}", f"racer{i}@mail.example"))
        for i in range(2)
    ]
    for a in apps:
        _advance(ctx, hr, a, "offer")
    clients = [ctx.as_role("manager") for _ in apps]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(
            pool.map(
                lambda pair: _decide(ctx, pair[0], pair[1]).status_code,
                zip(clients, apps, strict=True),
            )
        )
    assert codes == [200, 409]
    assert hr.get(f"{API}/requisitions/{rid}").json()["hired_count"] == 1


def test_only_hiring_manager_or_hr_admin_decides(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "offer")
    # The HR specialist has no decide permission at all.
    assert _decide(ctx, hr, app_id).status_code == 403
    # HR admin may decide for any requisition.
    assert (
        _decide(ctx, hr_admin, app_id, "reject", "Withdrew interest in the role.").status_code
        == 200
    )
    # A manager who is not the hiring manager cannot even see the application.
    deniz = ctx.employee_id("hr_admin")
    other = _open_requisition(
        ctx,
        hr,
        hr_admin,
        manager_role="hr_admin",
        hiring_manager_employee_id=deniz,
        department_id=_employee(ctx, "hr_admin").department_id,
    )
    other_app = _apply(ctx, hr, other, _candidate(ctx, hr, "Other Person", "other@mail.example"))
    _advance(ctx, hr, other_app, "offer")
    assert _decide(ctx, hiring_manager, other_app).status_code == 404


def test_decision_validation(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    app_id = _apply(ctx, hr, req_id)
    _advance(ctx, hr, app_id, "offer")
    url = f"{API}/applications/{app_id}/decision"
    today = ctx.clock.now().date()
    assert ctx.post(hiring_manager, url, {"outcome": "hire", "reason": ""}).status_code == 422
    no_date = ctx.post(hiring_manager, url, {"outcome": "hire", "reason": "Good fit."})
    assert (
        no_date.status_code == 422 and no_date.json()["error"]["details"]["field"] == "start_date"
    )
    past = ctx.post(
        hiring_manager,
        url,
        {
            "outcome": "hire",
            "reason": "Good fit.",
            "start_date": (today - timedelta(days=1)).isoformat(),
        },
    )
    assert past.status_code == 422
    assert (
        ctx.post(hiring_manager, url, {"outcome": "maybe", "reason": "Unsure."}).status_code == 422
    )
    assert hr.get(f"{API}/applications/{app_id}").json()["stage"] == "offer"


# --- Scope, privacy and audit -----------------------------------------------------------


def test_out_of_scope_application_is_404_and_audited(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    deniz = ctx.employee_id("hr_admin")
    rid = _open_requisition(
        ctx,
        hr,
        hr_admin,
        manager_role="hr_admin",
        hiring_manager_employee_id=deniz,
        department_id=_employee(ctx, "hr_admin").department_id,
    )
    app_id = _apply(ctx, hr, rid)
    for method, path in (
        ("get", f"{API}/applications/{app_id}"),
        ("get", f"{API}/applications/{app_id}/feedback"),
    ):
        r = getattr(hiring_manager, method)(path)
        assert r.status_code == 404, path
    assert ctx.post(hiring_manager, f"{API}/applications/{app_id}/screen").status_code == 404
    denials = _denials(ctx, "out_of_scope")
    assert len(denials) == 3
    assert {d.target for d in denials} == {f"application:{app_id}"}
    assert all(d.actor_user_id == ctx.user_id("manager") for d in denials)
    # An id that does not exist looks the same to the caller.
    assert hiring_manager.get(f"{API}/applications/99999").status_code == 404


def test_hiring_manager_sees_only_own_candidates(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    mine = _apply(ctx, hr, req_id, _candidate(ctx, hr, "Nora Brandt", "nora@mail.example"))
    deniz = ctx.employee_id("hr_admin")
    rid = _open_requisition(
        ctx,
        hr,
        hr_admin,
        manager_role="hr_admin",
        hiring_manager_employee_id=deniz,
        department_id=_employee(ctx, "hr_admin").department_id,
    )
    foreign_cand = _candidate(ctx, hr, "Kofi Mensah", "kofi@mail.example")
    _apply(ctx, hr, rid, foreign_cand)
    board = hiring_manager.get(f"{API}/requisitions/{req_id}/pipeline").json()
    assert [a["id"] for c in board["columns"] for a in c["applications"]] == [mine]
    # The hiring manager gets the candidate profile, minus the e-mail address.
    own = hiring_manager.get(
        f"{API}/candidates/{hr.get(f'{API}/applications/{mine}').json()['candidate']['id']}"
    )
    assert own.status_code == 200 and own.json()["candidate"]["email"] is None
    assert hiring_manager.get(f"{API}/candidates/{foreign_cand}").status_code == 404
    assert hiring_manager.get(f"{API}/candidates").status_code == 403
    assert (
        hr.get(f"{API}/candidates/{foreign_cand}").json()["candidate"]["email"]
        == "kofi@mail.example"
    )


def test_candidate_data_never_reaches_the_audit_log(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, employee: TestClient, req_id: int
) -> None:
    secret_cv = "Zorblax-ZX-CV-unique-phrase with Python."
    secret_note = "Zorblax-feedback-note"
    cand = _candidate(ctx, hr, "Zorblax Quimby", "zorblax.quimby@mail.example")
    app_id = _apply(ctx, hr, req_id, cand, secret_cv)
    ctx.post(hr, f"{API}/applications/{app_id}/screen")
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()["id"]
    ctx.post(
        employee,
        f"{API}/interviews/{iid}/feedback",
        {"ratings": RATINGS, "recommendation": "yes", "notes": secret_note},
    )
    _move(ctx, hr, app_id, "offer")
    _decide(ctx, hiring_manager, app_id, "hire", "Zorblax-decision-reason")
    with ctx.db() as db:
        dump = " ".join(
            f"{e.event_type} {e.target} {e.details} {e.actor_label}"
            for e in db.execute(select(AuditEventRow)).scalars()
        )
    for needle in ("Zorblax", "zorblax", "Quimby", "mail.example", "Python.", secret_note):
        assert needle not in dump, needle
    assert "hire.decided" in dump and "application.stage_changed" in dump


# --- Permission matrix and validation ---------------------------------------------------

ROUTES_BY_PERMISSION: list[tuple[str, str, str, tuple[str, ...]]] = [
    # method, path, body kind, roles that must get 403
    ("get", "/requisitions", "", ("employee", "system_admin", "auditor")),
    ("post", "/requisitions", "req", ("employee", "system_admin", "auditor")),
    ("get", "/skills", "", ("employee", "system_admin", "auditor")),
    ("get", "/candidates", "", ("employee", "manager", "system_admin", "auditor")),
    ("post", "/candidates", "cand", ("employee", "manager", "system_admin", "auditor")),
    ("post", "/candidates/1/erase", "", ("employee", "manager", "system_admin", "auditor")),
    ("post", "/applications", "app", ("employee", "manager", "system_admin", "auditor")),
    ("post", "/requisitions/1/approve", "", ("employee", "manager", "system_admin", "auditor")),
    (
        "post",
        "/requisitions/1/status",
        "status",
        ("employee", "manager", "system_admin", "auditor"),
    ),
    ("post", "/applications/1/stage", "stage", ("employee", "manager", "system_admin", "auditor")),
    (
        "post",
        "/applications/1/interviews",
        "iv",
        ("employee", "manager", "system_admin", "auditor"),
    ),
    ("get", "/interviews/mine", "", ("system_admin", "auditor")),
    ("post", "/interviews/1/feedback", "fb", ("system_admin", "auditor")),
    (
        "post",
        "/applications/1/decision",
        "dec",
        ("employee", "hr_specialist", "system_admin", "auditor"),
    ),
]


@pytest.mark.parametrize(("method", "path", "kind", "roles"), ROUTES_BY_PERMISSION)
def test_role_without_permission_gets_403(
    ctx: Ctx, method: str, path: str, kind: str, roles: tuple[str, ...]
) -> None:
    bodies: dict[str, Any] = {
        "": None,
        "req": _body(ctx),
        "cand": {"display_name": "Nobody Here", "email": "nobody@mail.example"},
        "app": {"candidate_id": 1, "requisition_id": 1},
        "status": {"status": "closed"},
        "stage": {"stage": "screening"},
        "iv": {"kind": "panel", "scheduled_at": _when(ctx), "panelist_employee_ids": [1]},
        "fb": {"ratings": RATINGS, "recommendation": "yes"},
        "dec": {"outcome": "reject", "reason": "No fit."},
    }
    for role in roles:
        client = ctx.as_role(role)
        before = len(_audit(ctx, "access.denied"))
        r = (
            client.get(f"{API}{path}")
            if method == "get"
            else ctx.post(client, f"{API}{path}", bodies[kind])
        )
        assert r.status_code == 403, (role, path, r.status_code)
        assert len(_audit(ctx, "access.denied")) == before + 1


def test_employee_needs_a_login(ctx: Ctx) -> None:
    anonymous = ctx.new_client()
    assert anonymous.get(f"{API}/requisitions").status_code == 401


def test_writes_need_the_csrf_header(ctx: Ctx, hiring_manager: TestClient) -> None:
    r = hiring_manager.post(f"{API}/requisitions", json=_body(ctx))
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


@pytest.mark.parametrize(
    ("over", "field_hint"),
    [
        ({"headcount": 0}, "headcount"),
        ({"headcount": 51}, "headcount"),
        ({"title": "ab"}, "title"),
        ({"skills": []}, "skills"),
        ({"skills": [{"skill_key": "python", "weight": 6}]}, "weight"),
        ({"skills": [{"skill_key": "python", "min_level": 0}]}, "min_level"),
        ({"visibility": "everyone"}, "visibility"),
        ({"keywords": [{"term": "x", "weight": 2}]}, "term"),
        ({"keywords": [{"term": f"term{i}", "weight": 1} for i in range(21)]}, "keywords"),
    ],
)
def test_requisition_validation_is_422_with_a_field(
    ctx: Ctx, hiring_manager: TestClient, over: dict[str, Any], field_hint: str
) -> None:
    r = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx, **over))
    assert r.status_code == 422, r.text
    assert field_hint in r.text


def test_requisition_with_twelve_plus_one_skills_or_unknown_skill_is_422(
    ctx: Ctx, hiring_manager: TestClient
) -> None:
    keys = [
        "python",
        "typescript",
        "sql",
        "cloud",
        "testing",
        "security",
        "data_analysis",
        "product_discovery",
        "ux_research",
        "financial_modelling",
        "payroll_compliance",
        "employment_law",
        "coaching",
    ]
    many = ctx.post(
        hiring_manager, f"{API}/requisitions", _body(ctx, skills=[{"skill_key": k} for k in keys])
    )
    assert many.status_code == 422
    ghost = ctx.post(
        hiring_manager, f"{API}/requisitions", _body(ctx, skills=[{"skill_key": "juggling"}])
    )
    assert ghost.status_code == 422 and ghost.json()["error"]["details"]["field"] == "skills"
    twice = ctx.post(
        hiring_manager,
        f"{API}/requisitions",
        _body(ctx, skills=[{"skill_key": "python"}, {"skill_key": "python"}]),
    )
    assert twice.status_code == 422
    unknown_dept = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx, department_id=99999))
    assert unknown_dept.status_code == 422
    assert unknown_dept.json()["error"]["details"]["field"] == "department_id"


def test_position_must_belong_to_the_department(
    ctx: Ctx, hiring_manager: TestClient, hr: TestClient
) -> None:
    mert = _employee(ctx, "manager")
    positions = hr.get(f"{API}/positions", params={"department_id": mert.department_id}).json()
    assert positions, "the demo organisation has positions"
    ok = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx, position_id=positions[0]["id"]))
    assert ok.status_code == 201 and ok.json()["position_title"] == positions[0]["title"]
    with ctx.db() as db:
        other_dept = db.execute(
            select(HrDepartment.id).where(HrDepartment.id != mert.department_id).limit(1)
        ).scalar_one()
    foreign = hr.get(f"{API}/positions", params={"department_id": other_dept}).json()
    bad = ctx.post(hiring_manager, f"{API}/requisitions", _body(ctx, position_id=foreign[0]["id"]))
    assert bad.status_code == 422 and bad.json()["error"]["details"]["field"] == "position_id"


def test_candidate_and_cv_validation(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    assert (
        ctx.post(
            hr, f"{API}/candidates", {"display_name": "Bad Mail", "email": "not-an-email"}
        ).status_code
        == 422
    )
    assert (
        ctx.post(
            hr, f"{API}/candidates", {"display_name": "A", "email": "a@mail.example"}
        ).status_code
        == 422
    )
    assert (
        ctx.post(
            hr,
            f"{API}/candidates",
            {"display_name": "Odd Source", "email": "o@mail.example", "source": "tv"},
        ).status_code
        == 422
    )
    cand = _candidate(ctx, hr)
    too_long = ctx.post(
        hr,
        f"{API}/applications",
        {"candidate_id": cand, "requisition_id": req_id, "cv_text": "x" * 20_001},
    )
    assert too_long.status_code == 422
    exact = ctx.post(
        hr,
        f"{API}/applications",
        {"candidate_id": cand, "requisition_id": req_id, "cv_text": "x" * 20_000},
    )
    assert exact.status_code == 201


def test_candidate_list_searches_and_pages(ctx: Ctx, hr: TestClient) -> None:
    before = hr.get(f"{API}/candidates", params={"limit": 1}).json()["total"]
    for i in range(3):
        _candidate(ctx, hr, f"Person Number{i}", f"person{i}@mail.example")
    _candidate(ctx, hr, "Zed Unique", "zed@mail.example")
    page = hr.get(f"{API}/candidates", params={"limit": 2}).json()
    assert page["total"] == before + 4 and len(page["items"]) == 2
    hit = hr.get(f"{API}/candidates", params={"q": "zed"}).json()
    assert [c["display_name"] for c in hit["items"]] == ["Zed Unique"]
    # The percent sign is a literal, not a wildcard.
    assert hr.get(f"{API}/candidates", params={"q": "%"}).json()["total"] == 0
