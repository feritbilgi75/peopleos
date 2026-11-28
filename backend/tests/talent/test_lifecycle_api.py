"""Module 2 onboarding and offboarding: API tests (MODULE2_PLAN.md section 3.2).

Roles: the manager (Mert Kaya) is the hiring manager and the line manager of the employee (Ayla
Demir). HR specialist (Selin) opens cases. HR admin (Deniz) approves them. Approval is one step
inside Module 2, and the person who opened a case cannot approve it. Every acceptance criterion
of slice 2.2.2 has at least one test here.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.exceptions import Conflict
from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.talent.lifecycle.models import (
    TaAccessGrant,
    TaChecklistTemplate,
    TaLifecycleCase,
    TaLifecycleDocument,
    TaLifecycleTask,
)
from app.platform.audit.models import AuditEventRow
from app.platform.notifications.models import NtfOutboxEvent
from tests.conftest import Ctx

API = "/api/v1/talent/lifecycle"
REC = "/api/v1/talent/recruiting"
CV = "Senior engineer. Python and Postgres services, mentoring a team of four."
EVIDENCE = "Done and checked in the admin console."
OPEN = ("draft", "pending_approval", "active")


# --- Helpers ----------------------------------------------------------------------------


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


def _today(ctx: Ctx) -> str:
    return ctx.clock.now().date().isoformat()


def _in_days(ctx: Ctx, days: int) -> str:
    return (ctx.clock.now() + timedelta(days=days)).date().isoformat()


def _free_employee(ctx: Ctx, *, not_dept: int | None = None, dept: int | None = None) -> int:
    """An employee with no demo login and no open case (the seed opens some)."""
    with ctx.db() as db:
        busy = select(TaLifecycleCase.employee_id).where(
            TaLifecycleCase.employee_id.is_not(None), TaLifecycleCase.status.in_(OPEN)
        )
        demo = [ctx.employee_id(r) for r in ("employee", "manager", "hr_specialist", "hr_admin")]
        q = select(HrEmployee.id).where(
            HrEmployee.id.not_in(busy), HrEmployee.id.not_in(demo), HrEmployee.status == "active"
        )
        if not_dept is not None:
            q = q.where(HrEmployee.department_id != not_dept)
        if dept is not None:
            q = q.where(HrEmployee.department_id == dept)
        return db.execute(q.order_by(HrEmployee.id).limit(1)).scalar_one()


def _dept_of(ctx: Ctx, role: str) -> int:
    with ctx.db() as db:
        return db.execute(
            select(HrEmployee.department_id).where(HrEmployee.id == ctx.employee_id(role))
        ).scalar_one()


def _new_case(
    ctx: Ctx,
    hr: TestClient,
    employee_id: int,
    kind: str = "offboarding",
    when: str | None = None,
    reason: str | None = "resignation",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": kind,
        "employee_id": employee_id,
        "effective_date": when or _today(ctx),
        "exit_reason": reason if kind == "offboarding" else None,
    }
    r = ctx.post(hr, f"{API}/cases", body)
    assert r.status_code == 201, r.text
    return r.json()


def _cid(view: dict[str, Any]) -> int:
    return int(view["summary"]["id"])


def _get(ctx: Ctx, c: TestClient, case_id: int) -> dict[str, Any]:
    r = c.get(f"{API}/cases/{case_id}")
    assert r.status_code == 200, r.text
    return r.json()


def _send(ctx: Ctx, hr: TestClient, case_id: int) -> dict[str, Any]:
    r = ctx.post(hr, f"{API}/cases/{case_id}/submit")
    assert r.status_code == 200, r.text
    return r.json()


def _approve(ctx: Ctx, approver: TestClient, case_id: int) -> dict[str, Any]:
    r = ctx.post(approver, f"{API}/cases/{case_id}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def _active_case(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    employee_id: int,
    kind: str = "offboarding",
    when: str | None = None,
) -> dict[str, Any]:
    case = _new_case(ctx, hr, employee_id, kind, when)
    _send(ctx, hr, _cid(case))
    return _approve(ctx, hr_admin, _cid(case))


def _task(view: dict[str, Any], title_part: str) -> dict[str, Any]:
    found = [t for t in view["tasks"] if title_part.lower() in t["title"].lower()]
    assert found, f"no task like {title_part!r}: {[t['title'] for t in view['tasks']]}"
    return found[0]


def _set(ctx: Ctx, c: TestClient, task_id: int, status: str, note: str = "") -> Any:
    return ctx.post(c, f"{API}/tasks/{task_id}/status", {"status": status, "note": note})


def _finish_all(ctx: Ctx, hr: TestClient, case_id: int, *, skip_access: bool = False) -> None:
    """HR closes every task and verifies every document. Optionally skips access tasks."""
    view = _get(ctx, hr, case_id)
    for t in view["tasks"]:
        if t["status"] in ("done", "skipped"):
            continue
        if skip_access and t["category"] == "access_revoke":
            assert _set(ctx, hr, t["id"], "skipped", "Handled elsewhere").status_code == 200
            continue
        assert _set(ctx, hr, t["id"], "done", EVIDENCE).status_code == 200
    for d in view["documents"]:
        if d["status"] not in ("verified", "waived"):
            r = ctx.post(hr, f"{API}/documents/{d['id']}/status", {"status": "verified"})
            assert r.status_code == 200, r.text


def _hire(ctx: Ctx, mgr: TestClient, admin: TestClient, hr: TestClient, name: str) -> int:
    """Full recruiting path to a hire decision. Returns the application id."""
    with ctx.db() as db:
        mert = db.get(HrEmployee, ctx.employee_id("manager"))
        assert mert is not None
    body = {
        "title": "Senior backend engineer",
        "department_id": mert.department_id,
        "hiring_manager_employee_id": mert.id,
        "headcount": 1,
        "visibility": "external",
        "skills": [{"skill_key": "python", "min_level": 4, "weight": 4, "required": True}],
        "keywords": [],
    }
    r = ctx.post(mgr, f"{REC}/requisitions", body)
    assert r.status_code == 201, r.text
    req = r.json()["id"]
    assert ctx.post(mgr, f"{REC}/requisitions/{req}/submit").status_code == 200
    assert ctx.post(admin, f"{REC}/requisitions/{req}/approve").status_code == 200
    email = name.lower().replace(" ", ".") + "@mail.example"
    cand = ctx.post(
        hr, f"{REC}/candidates", {"display_name": name, "email": email, "source": "other"}
    )
    assert cand.status_code == 201, cand.text
    app = ctx.post(
        hr,
        f"{REC}/applications",
        {"candidate_id": cand.json()["id"], "requisition_id": req, "cv_text": CV},
    )
    assert app.status_code == 201, app.text
    app_id = int(app.json()["id"])
    for stage in ("screening", "interview", "offer"):
        r = ctx.post(hr, f"{REC}/applications/{app_id}/stage", {"stage": stage, "reason": None})
        assert r.status_code == 200, r.text
    decision = ctx.post(
        mgr,
        f"{REC}/applications/{app_id}/decision",
        {"outcome": "hire", "reason": "Best candidate by far.", "start_date": _in_days(ctx, 30)},
    )
    assert decision.status_code == 200, decision.text
    return app_id


def _case_of_application(ctx: Ctx, app_id: int) -> TaLifecycleCase | None:
    with ctx.db() as db:
        rows = list(
            db.execute(
                select(TaLifecycleCase).where(TaLifecycleCase.application_id == app_id)
            ).scalars()
        )
    assert len(rows) <= 1
    return rows[0] if rows else None


@pytest.fixture
def mert(ctx: Ctx) -> int:
    return ctx.employee_id("manager")


@pytest.fixture
def ayla(ctx: Ctx) -> int:
    return ctx.employee_id("employee")


# --- Hire: the case opens by itself ------------------------------------------------------


def test_hire_creates_draft_onboarding_case(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient, mert: int
) -> None:
    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    row = _case_of_application(ctx, app_id)
    assert row is not None and row.kind == "onboarding" and row.status == "draft"
    assert row.employee_id is None  # the record comes with the approval
    assert row.manager_employee_id == mert and row.effective_date.isoformat() == _in_days(ctx, 30)
    assert row.created_by_user_id == ctx.user_id("manager")  # the person who decided the hire
    assert row.template_id is not None and row.template_version == 1
    view = _get(ctx, hr, row.id)
    assert view["summary"]["person_name"] == "Nora Brandt"
    assert view["summary"]["template_name"] == "Onboarding: Engineering"
    assert view["tasks"] == [] and len(view["planned"]) >= 10  # the list is shown before approval
    assert view["can_submit"] is True and view["can_approve"] is False
    created = [
        e for e in _audit(ctx, "lifecycle.case_created") if e.target == f"lifecycle_case:{row.id}"
    ]
    assert len(created) == 1 and created[0].details["source"] == "hire"
    ctx.relay()
    with ctx.db() as db:
        kinds = set(db.execute(select(NtfOutboxEvent.event_type)).scalars())
    assert "lifecycle.onboarding_opened" in kinds


def test_hire_trigger_is_idempotent(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    first = _case_of_application(ctx, app_id)
    assert first is not None
    with ctx.db() as db, db.begin():
        listener = ctx.client.app.state.container.ports.hire_listener(db)
        listener.on_hired(app_id, ctx.clock.now().date() + timedelta(days=30))
        listener.on_hired(app_id, ctx.clock.now().date() + timedelta(days=45))
    again = _case_of_application(ctx, app_id)
    assert again is not None and again.id == first.id
    assert again.effective_date == first.effective_date
    with ctx.db() as db:
        total = db.execute(
            select(func.count())
            .select_from(TaLifecycleCase)
            .where(TaLifecycleCase.application_id == app_id)
        ).scalar_one()
    assert total == 1


def test_hire_decision_to_active_onboarding_end_to_end(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    hiring_manager: TestClient,
    mert: int,
) -> None:
    """Decision -> draft case -> HR sends -> second HR approves -> employee, tasks, access."""
    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    row = _case_of_application(ctx, app_id)
    assert row is not None
    _send(ctx, hr, row.id)
    view = _approve(ctx, hr_admin, row.id)
    assert view["summary"]["status"] == "active" and view["summary"]["employee_id"] is not None
    new_id = view["summary"]["employee_id"]
    with ctx.db() as db:
        emp = db.get(HrEmployee, new_id)
        assert emp is not None
        assert (emp.first_name, emp.last_name) == ("Nora", "Brandt")
        assert emp.manager_id == mert and emp.status == "active"
        assert emp.work_email == "nora.brandt@corvane.example"
        assert emp.hire_date.isoformat() == _in_days(ctx, 30)
        counts = db.execute(
            select(TaLifecycleTask.assignee_employee_id, TaLifecycleTask.assignee_role).where(
                TaLifecycleTask.case_id == row.id
            )
        ).all()
        docs = db.execute(
            select(func.count())
            .select_from(TaLifecycleDocument)
            .where(TaLifecycleDocument.case_id == row.id)
        ).scalar_one()
        grants = list(
            db.execute(select(TaAccessGrant).where(TaAccessGrant.case_id == row.id)).scalars()
        )
    assigned = {c[0] for c in counts if c[0] is not None}
    assert mert in assigned and new_id in assigned  # manager and the person
    assert any(c[1] == "hr" for c in counts)  # the HR group
    assert docs == 5 and view["summary"]["progress_text"] == f"0 of {len(counts) + docs} done"
    assert {g.system_key for g in grants} == {
        "email",
        "vpn",
        "hris",
        "building_badge",
        "code_repo",
    }
    assert all(g.status == "requested" for g in grants)
    # The manager sees the new starter's case and own tasks in "my tasks".
    mine = hiring_manager.get(f"{API}/tasks/mine").json()
    assert any(t["case_id"] == row.id for t in mine)
    activated = _audit(ctx, "lifecycle.case_activated")
    assert activated and activated[-1].details["tasks"] == len(counts)


def test_rejection_marks_case_rejected_and_creates_no_tasks(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    cid = _cid(case)
    _send(ctx, hr, cid)
    r = ctx.post(hr_admin, f"{API}/cases/{cid}/reject", {"reason": "Start date is wrong."})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        body["summary"]["status"] == "rejected"
        and body["rejection_reason"] == "Start date is wrong."
    )
    assert body["tasks"] == [] and body["documents"] == []
    with ctx.db() as db:
        n = db.execute(
            select(func.count()).select_from(TaLifecycleTask).where(TaLifecycleTask.case_id == cid)
        ).scalar_one()
    assert n == 0
    again = ctx.post(hr_admin, f"{API}/cases/{cid}/approve")
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_state"
    short = ctx.post(hr_admin, f"{API}/cases/{cid}/reject", {"reason": "no"})
    assert short.status_code in (409, 422)


def test_reject_needs_a_real_reason(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    _send(ctx, hr, _cid(case))
    r = ctx.post(hr_admin, f"{API}/cases/{_cid(case)}/reject", {"reason": "no"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "reason"


# --- Four eyes ---------------------------------------------------------------------------


def test_creator_cannot_approve_own_case(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla)
    cid = _cid(case)
    _send(ctx, hr, cid)
    r = ctx.post(hr, f"{API}/cases/{cid}/approve")
    assert r.status_code == 403
    rj = ctx.post(hr, f"{API}/cases/{cid}/reject", {"reason": "I changed my mind."})
    assert rj.status_code == 403
    # The denial rows were committed before the 403 went out.
    assert len(_denials(ctx, "self_approval")) == 2
    assert _get(ctx, hr, cid)["summary"]["status"] == "pending_approval"
    ok = ctx.post(hr_admin, f"{API}/cases/{cid}/approve")
    assert ok.status_code == 200, ok.text
    assert _get(ctx, hr, cid)["summary"]["status"] == "active"


def test_hiring_manager_is_not_an_approver(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    _send(ctx, hr, _cid(case))
    assert ctx.post(hiring_manager, f"{API}/cases/{_cid(case)}/approve").status_code == 403


def test_approval_needs_pending_state(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    r = ctx.post(hr_admin, f"{API}/cases/{_cid(case)}/approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_state"


# --- Offboarding: terminate through the port ---------------------------------------------


def test_offboarding_approval_terminates_and_search_skips_the_person(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, mert: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla)
    assert view["termination_applied"] is True
    with ctx.db() as db:
        emp = db.get(HrEmployee, ayla)
        assert emp is not None and emp.status == "terminated"
        assert emp.termination_reason == "resignation"
        assert emp.termination_date is not None and emp.termination_date.isoformat() == _today(ctx)
        directory = ctx.client.app.state.container.ports.core_hr(db)
        found, _ = directory.search(query="Ayla Demir", department_id=None, limit=50, offset=0)
        assert ayla not in {e.id for e in found}  # search skips leavers
        assert directory.get(ayla) is not None  # get still answers
    assert [e.details["kind"] for e in _audit(ctx, "lifecycle.case_activated")] == ["offboarding"]
    assert _audit(ctx, "hr.employee.terminated"), "the HRIS audit event is written in the same run"
    # The line manager of the leaver still gets the manager tasks (snapshot at creation).
    assert _task(view, "handover")["assignee_employee_id"] == mert
    assert view["can_cancel"] is False  # already terminated


def test_offboarding_with_a_future_date_ends_the_job_when_the_case_closes(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla, when=_in_days(ctx, 1))
    cid = _cid(view)
    assert view["termination_applied"] is False
    with ctx.db() as db:
        assert db.get(HrEmployee, ayla).status == "active"  # type: ignore[union-attr]
    _finish_all(ctx, hr, cid)
    early = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert early.status_code == 409 and early.json()["error"]["code"] == "exit_date_not_reached"
    # One day only: the HRIS port reads the system clock, which is later than the test clock.
    ctx.clock.advance(timedelta(days=1))
    ctx.login("hr_specialist", hr)  # the session may expire while the clock jumps
    done = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert done.status_code == 200, done.text
    assert done.json()["summary"]["status"] == "completed" and done.json()["termination_applied"]
    with ctx.db() as db:
        emp = db.get(HrEmployee, ayla)
        assert emp is not None and emp.status == "terminated"
        assert emp.termination_date is not None and emp.termination_date.isoformat() == _today(ctx)
    ctx.relay()
    with ctx.db() as db:
        kinds = set(db.execute(select(NtfOutboxEvent.event_type)).scalars())
    assert "offboarding.completed" in kinds


def test_failed_termination_rolls_back_the_approval(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    """test_activation_rollback_leaves_no_tasks: one transaction for approval and terminate."""

    class Broken:
        def hire(self, cmd: Any, *, actor_user_id: int) -> Any:
            raise AssertionError("not used")

        def terminate(self, *args: Any, **kwargs: Any) -> None:
            raise Conflict("The HR system refused.", code="hris_refused")

    case = _new_case(ctx, hr, ayla)
    cid = _cid(case)
    _send(ctx, hr, cid)
    ctx.client.app.state.container.ports.employee_lifecycle = lambda _db: Broken()
    r = ctx.post(hr_admin, f"{API}/cases/{cid}/approve")
    assert r.status_code == 409 and r.json()["error"]["code"] == "hris_refused"
    with ctx.db() as db:
        row = db.get(TaLifecycleCase, cid)
        assert row is not None and row.status == "pending_approval" and not row.termination_applied
        tasks = db.execute(
            select(func.count()).select_from(TaLifecycleTask).where(TaLifecycleTask.case_id == cid)
        ).scalar_one()
        assert tasks == 0
        assert db.get(HrEmployee, ayla).status == "active"  # type: ignore[union-attr]
    assert not [
        e for e in _audit(ctx, "lifecycle.case_activated") if e.target == f"lifecycle_case:{cid}"
    ]


def test_failed_hire_rolls_back_the_onboarding_approval(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    class Broken:
        def hire(self, cmd: Any, *, actor_user_id: int) -> Any:
            raise Conflict("The HR system refused.", code="hris_refused")

        def terminate(self, *args: Any, **kwargs: Any) -> None:
            raise AssertionError("not used")

    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    row = _case_of_application(ctx, app_id)
    assert row is not None
    _send(ctx, hr, row.id)
    ctx.client.app.state.container.ports.employee_lifecycle = lambda _db: Broken()
    r = ctx.post(hr_admin, f"{API}/cases/{row.id}/approve")
    assert r.status_code == 409
    with ctx.db() as db:
        again = db.get(TaLifecycleCase, row.id)
        assert (
            again is not None and again.status == "pending_approval" and again.employee_id is None
        )


def test_work_email_clash_gets_a_numbered_address(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    first = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    second = _hire(
        ctx, hiring_manager, hr_admin, hr, "Nora Brandt Two"
    )  # other candidate, same address start
    with ctx.db() as db:
        rows = [_case_of_application(ctx, a) for a in (first, second)]
        for r in rows:
            assert r is not None
            db.get(TaLifecycleCase, r.id).person_name = "Nora Brandt"  # type: ignore[union-attr]
        db.commit()
    for r in rows:
        assert r is not None
        _send(ctx, hr, r.id)
        _approve(ctx, hr_admin, r.id)
    with ctx.db() as db:
        mails = set(
            db.execute(
                select(HrEmployee.work_email).where(HrEmployee.last_name == "Brandt")
            ).scalars()
        )
    assert mails == {"nora.brandt@corvane.example", "nora.brandt2@corvane.example"}


def test_offboarding_generates_revoke_task_per_active_grant_and_closing_waits(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    """A grant the template does not list still gets its revoke task. Closing needs all revoked."""
    with ctx.db() as db, db.begin():
        db.add(TaAccessGrant(employee_id=ayla, system_key="finance_tool", status="active"))
    view = _active_case(ctx, hr, hr_admin, ayla)
    cid = _cid(view)
    revokes = [t for t in view["tasks"] if t["category"] == "access_revoke"]
    systems = {t["system_key"] for t in revokes}
    assert systems == {"building_badge", "email", "vpn", "hris", "finance_tool"}
    finance = next(t for t in revokes if t["system_key"] == "finance_tool")
    assert finance["title"] == "Revoke access to Finance tool"
    access = hr.get(f"{API}/access", params={"employee_id": ayla}).json()
    assert {a["system_key"] for a in access if a["status"] == "active"} == systems
    # Everything else is finished, but access is still live: closing is refused with the list.
    for t in view["tasks"]:
        if t["category"] != "access_revoke":
            assert _set(ctx, hr, t["id"], "done", EVIDENCE).status_code == 200
    for d in view["documents"]:
        ctx.post(hr, f"{API}/documents/{d['id']}/status", {"status": "verified"})
    refused = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert refused.status_code == 409
    err = refused.json()["error"]
    assert err["code"] == "access_still_active"
    assert "Finance tool" in err["message"] and "VPN" in err["message"]
    assert _get(ctx, hr, cid)["blocker_code"] == "access_still_active"
    # Each revoke task needs evidence, then flips its grant to revoked.
    bare = _set(ctx, hr, finance["id"], "done", "ok")
    assert bare.status_code == 422 and bare.json()["error"]["code"] == "evidence_required"
    for t in revokes:
        assert _set(ctx, hr, t["id"], "done", "Ticket closed, access gone.").status_code == 200
    assert len(_audit(ctx, "access.revoked")) == 5
    after = hr.get(f"{API}/access", params={"employee_id": ayla}).json()
    assert {a["status"] for a in after} == {"revoked"}
    closed = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert closed.status_code == 200 and closed.json()["summary"]["status"] == "completed"


def test_skipped_revoke_task_keeps_the_case_open(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla)
    cid = _cid(view)
    _finish_all(ctx, hr, cid, skip_access=True)
    r = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert r.status_code == 409 and r.json()["error"]["code"] == "access_still_active"


def test_closing_needs_every_task_and_document(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla, kind="onboarding", when=_today(ctx))
    cid = _cid(view)
    r = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert r.status_code == 409 and r.json()["error"]["code"] == "tasks_open"
    for t in view["tasks"]:
        _set(ctx, hr, t["id"], "done", EVIDENCE)
    r = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert r.status_code == 409 and r.json()["error"]["code"] == "documents_open"
    _finish_all(ctx, hr, cid)
    done = ctx.post(hr, f"{API}/cases/{cid}/complete")
    assert done.status_code == 200 and done.json()["summary"]["status"] == "completed"
    assert {g.status for g in _grants(ctx, cid)} == {"active"}  # grant tasks made access active
    assert len(_audit(ctx, "access.granted")) == len(_grants(ctx, cid))
    ctx.relay()
    with ctx.db() as db:
        kinds = set(db.execute(select(NtfOutboxEvent.event_type)).scalars())
    assert "onboarding.completed" in kinds


def _grants(ctx: Ctx, case_id: int) -> list[TaAccessGrant]:
    with ctx.db() as db:
        return list(
            db.execute(select(TaAccessGrant).where(TaAccessGrant.case_id == case_id)).scalars()
        )


def test_cancel_case(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    cid = _cid(case)
    r = ctx.post(hr, f"{API}/cases/{cid}/cancel")
    assert r.status_code == 200 and r.json()["summary"]["status"] == "cancelled"
    assert ctx.post(hr, f"{API}/cases/{cid}/cancel").status_code == 409
    assert ctx.post(hr_admin, f"{API}/cases/{cid}/approve").status_code == 409
    # A new case is allowed again after the first one closed.
    _new_case(ctx, hr, ayla, "onboarding")


def test_cannot_cancel_after_the_person_was_terminated(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla)
    r = ctx.post(hr, f"{API}/cases/{_cid(view)}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_terminated"


# --- Creating and de-duplicating cases ---------------------------------------------------


def test_duplicate_open_case_is_409(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    _new_case(ctx, hr, ayla)
    r = ctx.post(
        hr,
        f"{API}/cases",
        {
            "kind": "offboarding",
            "employee_id": ayla,
            "effective_date": _today(ctx),
            "exit_reason": "retirement",
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "case_exists"
    # The other kind is a different case.
    _new_case(ctx, hr, ayla, "onboarding")


def test_idempotency_key_replays_the_same_case(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    body = {
        "kind": "offboarding",
        "employee_id": ayla,
        "effective_date": _today(ctx),
        "exit_reason": "resignation",
    }
    headers = {"Idempotency-Key": "case-key-0001"}
    first = ctx.post(hr, f"{API}/cases", body, headers=headers)
    second = ctx.post(hr, f"{API}/cases", body, headers=headers)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["summary"]["id"] == second.json()["summary"]["id"]
    other = ctx.post(
        hr, f"{API}/cases", {**body, "kind": "onboarding", "exit_reason": None}, headers=headers
    )
    assert other.status_code == 409 and other.json()["error"]["code"] == "idempotency_key_reused"


def test_case_validation_is_422_with_a_field(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    def post(**over: Any) -> Any:
        body = {
            "kind": "offboarding",
            "employee_id": ayla,
            "effective_date": _today(ctx),
            "exit_reason": "resignation",
        }
        body.update(over)
        return ctx.post(hr, f"{API}/cases", body)

    past = post(effective_date=(ctx.clock.now() - timedelta(days=1)).date().isoformat())
    assert past.status_code == 422 and past.json()["error"]["details"]["field"] == "effective_date"
    no_reason = post(exit_reason=None)
    assert (
        no_reason.status_code == 422
        and no_reason.json()["error"]["details"]["field"] == "exit_reason"
    )
    bad_reason = post(exit_reason="fired")
    assert bad_reason.status_code == 422
    joiner_reason = post(kind="onboarding", exit_reason="resignation")
    assert joiner_reason.status_code == 422
    assert post(employee_id=999999).status_code == 404
    assert post(kind="sabbatical").status_code == 422
    assert post(effective_date="soon").status_code == 422


def test_cannot_offboard_someone_who_already_left(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    _active_case(ctx, hr, hr_admin, ayla)
    r = ctx.post(
        hr,
        f"{API}/cases",
        {
            "kind": "offboarding",
            "employee_id": ayla,
            "effective_date": _today(ctx),
            "exit_reason": "dismissal",
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "employee_left"


# --- Who may do what with tasks ----------------------------------------------------------


def test_only_assignee_or_hr_updates_task(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    hiring_manager: TestClient,
    employee: TestClient,
    ayla: int,
    mert: int,
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, kind="onboarding", when=_today(ctx))
    cid = _cid(view)
    manager_task = _task(view, "Welcome meeting")  # owner: line manager of the person
    hr_task = _task(view, "HR welcome session")  # owner: HR group
    self_task = _task(view, "Read the handbook")  # owner: the person (no login in this test)
    moved = ctx.post(hr, f"{API}/tasks/{manager_task['id']}/assign", {"assignee_employee_id": mert})
    assert moved.status_code == 200
    # The assignee does their own task.
    ok = _set(ctx, hiring_manager, manager_task["id"], "done", "Held on day one.")
    assert ok.status_code == 200 and ok.json()["status"] == "done"
    # Nobody but the assignee and HR touches the others.
    assert _set(ctx, hiring_manager, hr_task["id"], "done").status_code == 403
    assert _set(ctx, employee, self_task["id"], "done").status_code == 403
    assert len(_denials(ctx, "not_assignee")) == 2  # committed before each 403
    # HR may update any task.
    assert _set(ctx, hr, self_task["id"], "done").status_code == 200
    assert _set(ctx, hr_admin, hr_task["id"], "done").status_code == 200


def test_hr_assigns_a_task_and_the_assignee_completes_only_that_one(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, ayla: int
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, kind="onboarding", when=_today(ctx))
    laptop = _task(view, "laptop")
    spare = _task(view, "payroll")
    assert _set(ctx, employee, laptop["id"], "done", "x").status_code == 403
    r = ctx.post(hr, f"{API}/tasks/{laptop['id']}/assign", {"assignee_employee_id": ayla})
    assert r.status_code == 200 and r.json()["assignee_employee_id"] == ayla
    assert len(_audit(ctx, "lifecycle.task_assigned")) == 1
    mine = employee.get(f"{API}/tasks/mine").json()
    assert [t["task"]["id"] for t in mine if t["case_id"] == _cid(view)] == [laptop["id"]]
    assert _set(ctx, employee, laptop["id"], "done", "Laptop handed over.").status_code == 200
    assert _set(ctx, employee, spare["id"], "done").status_code == 403
    # Not HR: cannot assign. Unknown or departed people are refused.
    assert (
        ctx.post(
            employee, f"{API}/tasks/{spare['id']}/assign", {"assignee_employee_id": ayla}
        ).status_code
        == 403
    )
    bad = ctx.post(hr, f"{API}/tasks/{spare['id']}/assign", {"assignee_employee_id": 999999})
    assert bad.status_code == 422
    back = ctx.post(hr, f"{API}/tasks/{spare['id']}/assign", {"assignee_employee_id": None})
    assert back.status_code == 200 and back.json()["assignee_name"] == "HR team"


def test_task_status_rules(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    draft = _new_case(ctx, hr, other, "onboarding", when=_today(ctx))
    assert draft["tasks"] == []
    view = _active_case(
        ctx,
        hr,
        hr_admin,
        _free_employee(ctx, dept=_dept_of(ctx, "manager")),
        "onboarding",
        _today(ctx),
    )
    task = _task(view, "laptop")
    access = _task(view, "e-mail account")
    blocked = _set(ctx, hr, task["id"], "blocked", "")
    assert blocked.status_code == 422 and blocked.json()["error"]["details"]["field"] == "note"
    assert _set(ctx, hr, task["id"], "blocked", "Supplier is late.").json()["status"] == "blocked"
    assert _set(ctx, hr, task["id"], "open").json()["status"] == "open"
    thin = _set(ctx, hr, access["id"], "done", "ok")
    assert thin.status_code == 422 and thin.json()["error"]["code"] == "evidence_required"
    assert _set(ctx, hr, task["id"], "done", "Handed over.").status_code == 200
    reopen = _set(ctx, hr, task["id"], "open")
    assert reopen.status_code == 409 and reopen.json()["error"]["code"] == "task_closed"
    assert _set(ctx, hr, task["id"], "weird").status_code == 422
    assert [e.details for e in _audit(ctx, "lifecycle.task_updated")][0] == {
        "case_id": _cid(view),
        "from": "open",
        "to": "blocked",
    }
    assert _set(ctx, hr, 999999, "done").status_code == 404


def test_tasks_of_a_closed_or_draft_case_do_not_change(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    task = _task(view, "laptop")
    assert ctx.post(hr, f"{API}/cases/{_cid(view)}/cancel").status_code == 200
    r = _set(ctx, hr, task["id"], "done", "x")
    assert r.status_code == 409 and r.json()["error"]["code"] == "case_not_active"
    assigned = ctx.post(hr, f"{API}/tasks/{task['id']}/assign", {"assignee_employee_id": None})
    assert assigned.status_code == 409 and assigned.json()["error"]["code"] == "case_not_active"


# --- Reading: person, manager, HR --------------------------------------------------------


def test_employee_sees_only_own_case(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, ayla: int
) -> None:
    mine = _new_case(ctx, hr, ayla, "onboarding", when=_today(ctx))
    other_emp = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    other = _new_case(ctx, hr, other_emp, "onboarding", when=_today(ctx))
    # A draft is not yet visible to the person it is about.
    assert employee.get(f"{API}/cases/{_cid(mine)}").status_code == 404
    assert employee.get(f"{API}/cases").json()["items"] == []
    _send(ctx, hr, _cid(mine))
    _approve(ctx, hr_admin, _cid(mine))
    page = employee.get(f"{API}/cases").json()
    assert [c["id"] for c in page["items"]] == [_cid(mine)]
    detail = employee.get(f"{API}/cases/{_cid(mine)}")
    assert detail.status_code == 200 and detail.json()["view_level"] == "full"
    assert detail.json()["created_by_name"] is None  # staff names are for HR
    # Someone else's case is a 404 with audit evidence (existence stays private).
    r = employee.get(f"{API}/cases/{_cid(other)}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert len(_denials(ctx, "out_of_scope")) >= 2
    assert employee.get(f"{API}/cases/999999").status_code == 404


def test_a_leaver_does_not_see_their_own_pending_offboarding(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, when=_in_days(ctx, 20))
    assert employee.get(f"{API}/cases/{_cid(case)}").status_code == 404
    _send(ctx, hr, _cid(case))
    assert employee.get(f"{API}/cases/{_cid(case)}").status_code == 404
    _approve(ctx, hr_admin, _cid(case))
    seen = employee.get(f"{API}/cases/{_cid(case)}")
    assert seen.status_code == 200
    assert [t["title"] for t in seen.json()["tasks"]]  # the person sees the tasks of the process


def test_task_holder_sees_the_case_with_own_tasks_only(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, ayla: int
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    cid = _cid(view)
    assert employee.get(f"{API}/cases/{cid}").status_code == 404  # holds nothing yet
    laptop = _task(view, "laptop")
    ctx.post(hr, f"{API}/tasks/{laptop['id']}/assign", {"assignee_employee_id": ayla})
    seen = employee.get(f"{API}/cases/{cid}")
    assert seen.status_code == 200
    body = seen.json()
    assert body["view_level"] == "own_tasks"
    assert [t["id"] for t in body["tasks"]] == [laptop["id"]]
    assert body["documents"] == [] and body["access"] == []
    assert [c["id"] for c in employee.get(f"{API}/cases").json()["items"]] == [cid]


def test_manager_sees_team_cases_only(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, ayla: int
) -> None:
    team = _new_case(ctx, hr, ayla, when=_in_days(ctx, 10))  # Ayla reports to the manager
    away = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    with ctx.db() as db:
        mert_id = ctx.employee_id("manager")
        reports = ctx.client.app.state.container.ports.core_hr(db).reports_of(mert_id)
    assert away not in reports
    elsewhere = _new_case(ctx, hr, away, when=_in_days(ctx, 10))
    page = hiring_manager.get(f"{API}/cases", params={"limit": 200}).json()
    ids = {c["id"] for c in page["items"]}
    assert _cid(team) in ids and _cid(elsewhere) not in ids
    assert hiring_manager.get(f"{API}/cases/{_cid(team)}").status_code == 200
    r = hiring_manager.get(f"{API}/cases/{_cid(elsewhere)}")
    assert r.status_code == 404
    assert any(
        e.target == f"lifecycle_case:{_cid(elsewhere)}" for e in _denials(ctx, "out_of_scope")
    )


def test_manager_sees_the_case_of_a_new_starter_they_hired(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    row = _case_of_application(ctx, app_id)
    assert row is not None
    seen = hiring_manager.get(f"{API}/cases/{row.id}")
    assert seen.status_code == 200 and seen.json()["summary"]["person_name"] == "Nora Brandt"


def test_hr_lists_and_filters_everything(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    _new_case(ctx, hr, ayla)
    page = hr.get(f"{API}/cases", params={"limit": 200}).json()
    assert page["total"] >= 1 and page["limit"] == 200
    only = hr.get(
        f"{API}/cases", params={"kind": "offboarding", "status": "draft", "limit": 200}
    ).json()
    assert only["items"] and all(
        c["kind"] == "offboarding" and c["status"] == "draft" for c in only["items"]
    )
    assert hr.get(f"{API}/cases", params={"status": "weird"}).status_code == 422
    assert hr.get(f"{API}/cases", params={"limit": 0}).status_code == 422
    summary = next(c for c in only["items"] if c["employee_id"] == ayla)
    assert summary["person_name"] == "Ayla Demir" and summary["progress_text"] == "No items yet"


def test_access_list_is_for_hr_and_the_managers_above(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, employee: TestClient, ayla: int
) -> None:
    with ctx.db() as db, db.begin():
        db.add(TaAccessGrant(employee_id=ayla, system_key="vpn", status="active"))
    for c in (hr, hiring_manager):
        r = c.get(f"{API}/access", params={"employee_id": ayla})
        assert r.status_code == 200 and r.json()[0]["system_key"] == "vpn"
    denied = employee.get(f"{API}/access", params={"employee_id": ayla})
    assert denied.status_code == 403 and len(_denials(ctx, "access_not_in_scope")) == 1
    away = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    assert hiring_manager.get(f"{API}/access", params={"employee_id": away}).status_code == 403
    assert hr.get(f"{API}/access", params={"employee_id": 999999}).status_code == 404


# --- Templates ---------------------------------------------------------------------------


def _item(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Collect the badge",
        "category": "task",
        "owner_kind": "hr",
        "offset_days": 0,
    }
    body.update(over)
    return body


def test_seeded_templates_are_listed_for_hr(ctx: Ctx, hr: TestClient) -> None:
    rows = hr.get(f"{API}/templates").json()
    names = {t["name"] for t in rows}
    assert {"Onboarding: everyone", "Onboarding: Engineering", "Offboarding: everyone"} <= names
    eng = next(t for t in rows if t["name"] == "Onboarding: Engineering")
    assert eng["department_name"] == "Engineering" and eng["version"] == 1 and eng["active"]
    assert any(i["category"] == "access_grant" and i["system_name"] for i in eng["items"])
    opts = hr.get(f"{API}/options").json()
    assert {s["key"] for s in opts["systems"]} >= {"email", "vpn", "hris"}
    assert "resignation" in opts["exit_reasons"] and opts["departments"]


def test_template_change_does_not_alter_open_case(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    rows = hr.get(f"{API}/templates").json()
    off = next(t for t in rows if t["name"] == "Offboarding: everyone")
    old_items = len(off["items"])
    case = _new_case(ctx, hr, ayla)  # picks version 1
    assert case["template_version"] == 1
    _send(ctx, hr, _cid(case))
    update = ctx.put(
        hr,
        f"{API}/templates/{off['id']}",
        {"name": "Offboarding: everyone", "items": [_item(title="Only one item")]},
    )
    assert update.status_code == 200, update.text
    new = update.json()
    assert new["version"] == 2 and new["id"] != off["id"] and new["family_id"] == off["family_id"]
    # The case that was already open keeps version 1.
    view = _approve(ctx, hr_admin, _cid(case))
    assert view["template_version"] == 1
    assert len(view["tasks"]) + len(view["documents"]) >= old_items
    assert "Only one item" not in [t["title"] for t in view["tasks"]]
    # A new case uses version 2.
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    fresh = _new_case(ctx, hr, other)
    _send(ctx, hr, _cid(fresh))
    fresh_view = _approve(ctx, hr_admin, _cid(fresh))
    assert fresh_view["template_version"] == 2 and [t["title"] for t in fresh_view["tasks"]] == [
        "Only one item"
    ]
    # The old version cannot be edited any more.
    stale = ctx.put(
        hr, f"{API}/templates/{off['id']}", {"name": "Offboarding: everyone", "items": [_item()]}
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "template_superseded"
    assert len(_audit(ctx, "lifecycle.template_saved")) == 1
    with ctx.db() as db:
        family = db.execute(
            select(TaChecklistTemplate.version, TaChecklistTemplate.active).where(
                TaChecklistTemplate.family_id == off["family_id"]
            )
        ).all()
    assert sorted(family) == [(1, False), (2, True)]


def test_create_a_department_template(ctx: Ctx, hr: TestClient) -> None:
    with ctx.db() as db:
        sales = db.execute(select(HrDepartment.id).where(HrDepartment.code == "SAL")).scalar_one()
    body = {
        "kind": "offboarding",
        "name": "Offboarding: Sales",
        "department_id": sales,
        "items": [
            _item(),
            _item(title="Return the car", owner_kind="department", owner_department_id=sales),
            _item(title="Close CRM", category="access_revoke", system_key="vpn"),
            _item(title="Form", category="document", document_type="equipment_return_form"),
        ],
    }
    r = ctx.post(hr, f"{API}/templates", body)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["version"] == 1 and made["department_name"] == "Sales" and len(made["items"]) == 4
    again = ctx.post(hr, f"{API}/templates", body)
    assert again.status_code == 409 and again.json()["error"]["code"] == "template_exists"
    audit = _audit(ctx, "lifecycle.template_saved")
    assert audit and audit[-1].details == {"kind": "offboarding", "version": 1, "items": 4}


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"items": []}, "items"),
        ({"items": [_item(category="access_grant")]}, "items[0]"),
        ({"items": [_item(category="access_grant", system_key="mainframe")]}, "items[0]"),
        ({"items": [_item(category="document", document_type="selfie")]}, "items[0]"),
        ({"items": [_item(owner_kind="department")]}, "items[0]"),
        ({"items": [_item(owner_kind="department", owner_department_id=99999)]}, "items[0]"),
        ({"items": [_item(category="access_revoke", system_key="vpn")]}, "items[0]"),
        ({"name": "x"}, None),
        ({"department_id": 99999}, "department_id"),
        ({"kind": "sabbatical"}, None),
    ],
)
def test_template_validation_is_422(
    ctx: Ctx, hr: TestClient, over: dict[str, Any], field: str | None
) -> None:
    body: dict[str, Any] = {
        "kind": "onboarding",
        "name": "Test template",
        "department_id": None,
        "items": [_item()],
    }
    body.update(over)
    r = ctx.post(hr, f"{API}/templates", body)
    assert r.status_code == 422, r.text
    if field is not None:
        assert r.json()["error"]["details"]["field"] == field


# --- Documents ---------------------------------------------------------------------------


def test_document_status_changes_are_audited(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    doc = view["documents"][0]
    assert doc["status"] == "missing" and doc["can_update"] is True
    path = f"{API}/documents/{doc['id']}/status"
    r = ctx.post(hr, path, {"status": "received"})
    assert r.status_code == 200 and r.json()["status"] == "received" and r.json()["checked_at"]
    assert ctx.post(hr_admin, path, {"status": "verified"}).json()["status"] == "verified"
    events = [
        e
        for e in _audit(ctx, "lifecycle.document_checked")
        if e.target == f"lifecycle_document:{doc['id']}"
    ]
    assert [(e.details["from"], e.details["to"]) for e in events] == [
        ("missing", "received"),
        ("received", "verified"),
    ]
    assert ctx.post(hr, path, {"status": "verified"}).status_code == 409
    waive = ctx.post(
        hr, f"{API}/documents/{view['documents'][1]['id']}/status", {"status": "waived"}
    )
    assert waive.status_code == 422 and waive.json()["error"]["code"] == "note_required"
    ok = ctx.post(
        hr,
        f"{API}/documents/{view['documents'][1]['id']}/status",
        {"status": "waived", "note": "Already on file."},
    )
    assert ok.status_code == 200 and ok.json()["note"] == "Already on file."
    assert ctx.post(employee, path, {"status": "received"}).status_code == 403
    assert ctx.post(hr, f"{API}/documents/999999/status", {"status": "received"}).status_code == 404
    assert ctx.post(hr, path, {"status": "lost"}).status_code == 422


def test_documents_of_a_pending_case_do_not_change(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient
) -> None:
    other = _free_employee(ctx, not_dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    doc = view["documents"][0]
    ctx.post(hr, f"{API}/cases/{_cid(view)}/cancel")
    r = ctx.post(hr, f"{API}/documents/{doc['id']}/status", {"status": "received"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "case_not_active"


# --- Overdue reminders -------------------------------------------------------------------


def test_overdue_tasks_are_announced_once_through_the_outbox(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient, mert: int
) -> None:
    other = _free_employee(ctx, dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    nothing = ctx.post(hr, f"{API}/overdue/notify").json()
    assert nothing["tasks"] >= 0  # items due before the start date can already be late
    ctx.clock.advance(timedelta(days=10))
    ctx.login("hr_specialist", hr)
    ctx.login("manager", hiring_manager)
    late = ctx.post(hr, f"{API}/overdue/notify")
    assert late.status_code == 200 and late.json()["tasks"] > 0
    ctx.relay()
    with ctx.db() as db:
        events = list(
            db.execute(
                select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == "lifecycle.task_overdue")
            ).scalars()
        )
    assert events and all("overdue" in e.payload["title"].lower() for e in events)
    assert any(ctx.user_id("hr_specialist") in e.payload["recipients"] for e in events)
    again = ctx.post(hr, f"{API}/overdue/notify").json()
    assert again["tasks"] == 0, "a task is announced once"
    mine = hiring_manager.get(f"{API}/tasks/mine").json()
    assert any(t["task"]["overdue"] for t in mine if t["case_id"] == _cid(view))
    assert ctx.post(hiring_manager, f"{API}/overdue/notify").status_code == 403


def test_activation_sends_one_notification_per_assignee(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, mert: int
) -> None:
    other = _free_employee(ctx, dept=_dept_of(ctx, "manager"))
    view = _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    ctx.relay()
    with ctx.db() as db:
        events = list(
            db.execute(
                select(NtfOutboxEvent).where(
                    NtfOutboxEvent.event_type == "lifecycle.tasks_assigned"
                )
            ).scalars()
        )
    assert len(events) == 1
    recipients = events[0].payload["recipients"]
    assert len(recipients) == len(set(recipients))
    assert ctx.user_id("manager") in recipients and ctx.user_id("hr_admin") in recipients
    assert view["summary"]["status"] == "active"


# --- Permissions, CSRF, auth -------------------------------------------------------------


ROUTES: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("GET", "/options", "manage", ("employee", "manager")),
    ("GET", "/templates", "manage", ("employee", "manager")),
    ("POST", "/templates", "manage", ("employee", "manager")),
    ("PUT", "/templates/1", "manage", ("employee", "manager")),
    ("POST", "/cases", "manage", ("employee", "manager")),
    ("POST", "/cases/1/submit", "manage", ("employee", "manager")),
    ("POST", "/cases/1/approve", "manage", ("employee", "manager")),
    ("POST", "/cases/1/reject", "manage", ("employee", "manager")),
    ("POST", "/cases/1/cancel", "manage", ("employee", "manager")),
    ("POST", "/cases/1/complete", "manage", ("employee", "manager")),
    ("POST", "/tasks/1/assign", "manage", ("employee", "manager")),
    ("POST", "/documents/1/status", "manage", ("employee", "manager")),
    ("POST", "/overdue/notify", "manage", ("employee", "manager")),
    ("GET", "/cases", "read", ()),
    ("GET", "/cases/1", "read", ()),
    ("GET", "/access?employee_id=1", "read", ()),
    ("GET", "/tasks/mine", "task", ()),
    ("POST", "/tasks/1/status", "task", ()),
]
BODIES: dict[str, Any] = {
    "/templates": {"kind": "onboarding", "name": "Test", "items": [_item()]},
    "/templates/1": {"name": "Test", "items": [_item()]},
    "/cases": {"kind": "onboarding", "employee_id": 1, "effective_date": "2026-12-01"},
    "/cases/1/reject": {"reason": "Not now."},
    "/tasks/1/assign": {"assignee_employee_id": None},
    "/documents/1/status": {"status": "received"},
    "/tasks/1/status": {"status": "done", "note": ""},
}


@pytest.mark.parametrize(("method", "path", "perm", "roles"), ROUTES)
def test_role_without_permission_gets_403(
    ctx: Ctx, method: str, path: str, perm: str, roles: tuple[str, ...]
) -> None:
    """System admin and auditor hold no lifecycle permission. Employees and managers lack manage."""
    for role in ("system_admin", "auditor", *roles):
        c = ctx.as_role(role)
        base = path.split("?")[0]
        kw: dict[str, Any] = {"headers": ctx.csrf(c)}
        if method in ("POST", "PUT"):
            kw["json"] = BODIES.get(base, {})
        r = c.request(method, f"{API}{path}", **kw)
        assert r.status_code == 403, f"{role} {method} {path}: {r.status_code} {r.text}"


def test_employee_needs_a_login(ctx: Ctx) -> None:
    anon = ctx.new_client()
    assert anon.get(f"{API}/cases").status_code == 401
    assert anon.get(f"{API}/tasks/mine").status_code == 401


def test_writes_need_the_csrf_header(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    r = hr.post(
        f"{API}/cases",
        json={"kind": "onboarding", "employee_id": ayla, "effective_date": _today(ctx)},
    )
    assert r.status_code == 403


def test_lifecycle_audit_never_holds_names_notes_or_reasons(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    app_id = _hire(ctx, hiring_manager, hr_admin, hr, "Nora Brandt")
    row = _case_of_application(ctx, app_id)
    assert row is not None
    _send(ctx, hr, row.id)
    view = _approve(ctx, hr_admin, row.id)
    laptop = _task(view, "laptop")
    secret = "Secret evidence ticket ABC-777"
    _set(ctx, hr, laptop["id"], "blocked", secret)
    rej_case = _new_case(
        ctx, hr, _free_employee(ctx, not_dept=_dept_of(ctx, "manager")), "onboarding", _today(ctx)
    )
    _send(ctx, hr, _cid(rej_case))
    ctx.post(
        hr_admin, f"{API}/cases/{_cid(rej_case)}/reject", {"reason": "Private rejection words"}
    )
    with ctx.db() as db:
        rows = list(
            db.execute(
                select(AuditEventRow).where(
                    (AuditEventRow.event_type.like("lifecycle.%"))
                    | (AuditEventRow.event_type.like("access.%"))
                )
            ).scalars()
        )
    assert rows
    blob = " ".join(f"{r.target} {r.details}" for r in rows)
    for word in (
        "Nora",
        "Brandt",
        "ABC-777",
        "Private rejection",
        "mail.example",
        "Best candidate",
    ):
        assert word not in blob, word


def test_unknown_ids_are_404(ctx: Ctx, hr: TestClient) -> None:
    for action in ("submit", "approve", "cancel", "complete"):
        assert ctx.post(hr, f"{API}/cases/999999/{action}").status_code == 404
    assert ctx.post(hr, f"{API}/cases/999999/reject", {"reason": "Not needed."}).status_code == 404
    assert hr.get(f"{API}/cases/999999").status_code == 404
    assert (
        ctx.put(hr, f"{API}/templates/999999", {"name": "Test", "items": [_item()]}).status_code
        == 404
    )


def test_submit_needs_a_draft_and_a_template(ctx: Ctx, hr: TestClient, ayla: int) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    _send(ctx, hr, _cid(case))
    again = ctx.post(hr, f"{API}/cases/{_cid(case)}/submit")
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_state"


def test_submit_picks_a_template_when_the_case_had_none(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    case = _new_case(ctx, hr, ayla, "onboarding")
    with ctx.db() as db, db.begin():
        row = db.get(TaLifecycleCase, _cid(case))
        assert row is not None
        row.template_id, row.template_version = None, None
        for t in db.execute(select(TaChecklistTemplate)).scalars():
            t.active = False
    refused = ctx.post(hr, f"{API}/cases/{_cid(case)}/submit")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "no_template"
    with ctx.db() as db, db.begin():
        for t in db.execute(select(TaChecklistTemplate)).scalars():
            t.active = True
    ok = ctx.post(hr, f"{API}/cases/{_cid(case)}/submit")
    assert ok.status_code == 200 and ok.json()["template_version"] == 1
