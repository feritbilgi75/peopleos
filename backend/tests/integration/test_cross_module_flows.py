"""Cross-module flows with the real adapters (no fakes).

Each test follows one business event through several modules, over HTTP, and checks what the
next module shows. A failure here is an integration bug, not a unit bug. Each flow uses the
real ports wired in ``app/container.py``; nothing is replaced.

1. Hire decision -> onboarding case -> approval -> employee in HRIS, org, directory, Module 3.
2. Offboarding approval -> terminated -> gone from the directory -> Module 3 turnover.
3. Leave request approved (Module 4) -> ledger -> balance -> Module 3 absence.
4. Payroll run calculated and approved -> payslips -> Module 3 labour cost.
5. Performance cycle released -> Module 3 rating indicator.
6. Internal hire decided -> HR applies it -> Module 1 job history, once.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.core_hr.attendance.models import HrLeaveEntry
from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee, HrLeaveBalance
from app.modules.core_hr.payroll.models import HrPayslip
from app.modules.talent.career.models import TaCareerPath, TaCareerStep
from app.modules.talent.lifecycle.models import TaLifecycleCase
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx
from tests.talent.test_lifecycle_api import _active_case, _finish_all

HR = "/api/v1/hr"
REC = "/api/v1/talent/recruiting"
LIFE = "/api/v1/talent/lifecycle"
CAREER = "/api/v1/talent/career"
ANALYTICS = "/api/v1/analytics"
CV = "Senior engineer. Python and Postgres services, mentoring a team of four."


# --- helpers ---------------------------------------------------------------------------------


def today(ctx: Ctx) -> date:
    return ctx.clock.now().date()


def indicator(c: TestClient, key: str, month: str, department_id: int | None = None) -> Any:
    params: dict[str, Any] = {"month": month}
    if department_id is not None:
        params["department_id"] = department_id
    r = c.get(f"{ANALYTICS}/indicators", params=params)
    assert r.status_code == 200, r.text
    found = [i for i in r.json()["indicators"] if i["key"] == key]
    assert found, f"indicator {key} missing"
    return found[0]["value"]


def month_of(ctx: Ctx) -> str:
    return today(ctx).strftime("%Y-%m")


def directory_ids(c: TestClient, q: str) -> set[int]:
    r = c.get("/api/v1/directory/employees", params={"q": q, "limit": 100})
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()["items"]}


def positions(c: TestClient) -> dict[int, dict[str, Any]]:
    r = c.get(f"{HR}/org/positions")
    assert r.status_code == 200, r.text
    return {p["id"]: p for p in r.json()}


def big_department_member(ctx: Ctx) -> HrEmployee:
    """An ordinary employee (no login, not a head) in the largest department."""
    with ctx.db() as db:
        heads = {d.head_employee_id for d in db.execute(select(HrDepartment)).scalars()}
        demo = {ctx.employee_id(r) for r in ("employee", "manager", "hr_specialist", "hr_admin")}
        dept = db.execute(
            select(HrEmployee.department_id)
            .group_by(HrEmployee.department_id)
            .order_by(func.count().desc(), HrEmployee.department_id)
            .limit(1)
        ).scalar_one()
        return db.execute(
            select(HrEmployee)
            .where(
                HrEmployee.department_id == dept,
                HrEmployee.id.not_in(heads | demo),
                HrEmployee.status == "active",
                HrEmployee.position_id.is_not(None),
            )
            .order_by(HrEmployee.id)
            .limit(1)
        ).scalar_one()


# --- 1. hire ---------------------------------------------------------------------------------


def _decide_hire(ctx: Ctx, name: str, position_id: int, department_id: int) -> int:
    """Requisition (with a position) -> candidate -> offer -> hire decision. Returns app id."""
    mgr, admin, hr = ctx.as_role("manager"), ctx.as_role("hr_admin"), ctx.as_role("hr_specialist")
    body = {
        "title": "Backend engineer",
        "department_id": department_id,
        "position_id": position_id,
        "hiring_manager_employee_id": ctx.employee_id("manager"),
        "headcount": 1,
        "visibility": "external",
        "skills": [{"skill_key": "python", "min_level": 3, "weight": 4, "required": True}],
        "keywords": [],
    }
    req = ctx.post(mgr, f"{REC}/requisitions", body)
    assert req.status_code == 201, req.text
    req_id = req.json()["id"]
    assert ctx.post(mgr, f"{REC}/requisitions/{req_id}/submit").status_code == 200
    assert ctx.post(admin, f"{REC}/requisitions/{req_id}/approve").status_code == 200
    email = name.lower().replace(" ", ".") + "@mail.example"
    cand = ctx.post(hr, f"{REC}/candidates", {"display_name": name, "email": email})
    assert cand.status_code == 201, cand.text
    app = ctx.post(
        hr,
        f"{REC}/applications",
        {"candidate_id": cand.json()["id"], "requisition_id": req_id, "cv_text": CV},
    )
    assert app.status_code == 201, app.text
    app_id = int(app.json()["id"])
    for stage in ("screening", "interview", "offer"):
        r = ctx.post(hr, f"{REC}/applications/{app_id}/stage", {"stage": stage, "reason": None})
        assert r.status_code == 200, r.text
    decision = ctx.post(
        mgr,
        f"{REC}/applications/{app_id}/decision",
        {
            "outcome": "hire",
            "reason": "Best candidate by far.",
            "start_date": today(ctx).isoformat(),
        },
    )
    assert decision.status_code == 200, decision.text
    return app_id


def test_hire_decision_to_a_working_employee_in_every_module(ctx: Ctx) -> None:
    admin, hr = ctx.as_role("hr_admin"), ctx.as_role("hr_specialist")
    mert_dept = big_department_member(ctx).department_id
    open_slots = [
        p
        for p in positions(admin).values()
        if p["department_id"] == mert_dept and p["status"] == "active" and p["open_fte"] >= 1
    ]
    assert open_slots, "the seed leaves a vacancy to hire into"
    slot = open_slots[0]
    headcount_before = indicator(admin, "headcount", month_of(ctx))
    people_before = len(directory_ids(admin, ""))
    filled_before = slot["filled_fte"]

    app_id = _decide_hire(ctx, "Nora Brandt", slot["id"], mert_dept)

    with ctx.db() as db:  # the decision opened a draft case by itself
        case = db.execute(
            select(TaLifecycleCase).where(TaLifecycleCase.application_id == app_id)
        ).scalar_one()
    assert case.status == "draft" and case.employee_id is None and case.position_id == slot["id"]
    assert len(directory_ids(admin, "Brandt")) == 0, "no record before the approval"

    assert ctx.post(hr, f"{LIFE}/cases/{case.id}/submit").status_code == 200
    approved = ctx.post(admin, f"{LIFE}/cases/{case.id}/approve")
    assert approved.status_code == 200, approved.text
    new_id = approved.json()["summary"]["employee_id"]
    assert new_id is not None

    # Module 1 HRIS: the employee file, the hire row and a contract.
    file = admin.get(f"{HR}/employees/{new_id}")
    assert file.status_code == 200 and file.json()["first_name"] == "Nora"
    history = admin.get(f"{HR}/employees/{new_id}/job-history").json()
    assert [h["change_type"] for h in history] == ["hire"]
    assert len(admin.get(f"{HR}/employees/{new_id}/contracts").json()) == 1
    # Module 1 directory and org: searchable, in the right department, on the position.
    assert new_id in directory_ids(admin, "Brandt")
    assert len(directory_ids(admin, "")) == people_before + 1
    chart = admin.get(f"{HR}/org/chart/{new_id}")
    assert chart.status_code == 200
    assert positions(admin)[slot["id"]]["filled_fte"] == filled_before + 1
    # Module 3 reads the same person through its ports.
    assert indicator(admin, "headcount", month_of(ctx)) == headcount_before + 1


# --- 2. offboarding --------------------------------------------------------------------------


def test_offboarding_removes_the_person_and_moves_turnover(ctx: Ctx) -> None:
    admin, hr = ctx.as_role("hr_admin"), ctx.as_role("hr_specialist")
    leaver = big_department_member(ctx)
    month = month_of(ctx)
    before = {k: indicator(admin, k, month) for k in ("headcount", "turnover_rate")}
    voluntary_before = indicator(admin, "voluntary_turnover_rate", month)
    assert before["turnover_rate"] == 0 and voluntary_before == 0
    assert leaver.id in directory_ids(admin, leaver.last_name)
    filled_before = positions(admin)[leaver.position_id]["filled_fte"]

    view = _active_case(ctx, hr, admin, leaver.id, "offboarding", today(ctx).isoformat())
    assert view["termination_applied"] is True

    with ctx.db() as db:
        row = db.get(HrEmployee, leaver.id)
        assert row is not None and row.status == "terminated"
    assert leaver.id not in directory_ids(admin, leaver.last_name), "gone from the directory"
    still = admin.get(f"{HR}/employees/{leaver.id}")
    assert still.status_code == 200, "the file stays for HR"
    assert positions(admin)[leaver.position_id]["filled_fte"] == filled_before - 1
    after_headcount = indicator(admin, "headcount", month)
    assert after_headcount == before["headcount"] - 1
    assert indicator(admin, "turnover_rate", month) > 0
    assert indicator(admin, "voluntary_turnover_rate", month) > 0  # reason was a resignation
    _finish_all(ctx, hr, view["summary"]["id"])


# --- 3. leave --------------------------------------------------------------------------------


def _sick_balance(ctx: Ctx, employee_id: int) -> Any:
    with ctx.db() as db:
        return db.execute(
            select(HrLeaveBalance.used_days).where(
                HrLeaveBalance.employee_id == employee_id, HrLeaveBalance.leave_type == "sick"
            )
        ).scalar_one()


def test_approved_sick_leave_reaches_the_ledger_the_balance_and_module_3(ctx: Ctx) -> None:
    ayla_id = ctx.employee_id("employee")
    ayla, mert, admin = ctx.as_role("employee"), ctx.as_role("manager"), ctx.as_role("hr_admin")
    month = month_of(ctx)
    absence_before = indicator(admin, "absenteeism_rate", month)
    used_before = _sick_balance(ctx, ayla_id)
    with ctx.db() as db:
        entries_before = db.scalar(
            select(func.count())
            .select_from(HrLeaveEntry)
            .where(HrLeaveEntry.employee_id == ayla_id)
        )

    first = today(ctx)  # Tuesday 24 Nov 2026: leave cannot start in the past
    r = ctx.post(
        ayla,
        "/api/v1/workflows/requests",
        {
            "definition_key": "leave_request",
            "payload": {
                "leave_type": "sick",
                "start_date": first.isoformat(),
                "end_date": (first + timedelta(days=1)).isoformat(),
            },
        },
    )
    assert r.status_code == 201, r.text
    task_id = mert.get("/api/v1/workflows/inbox").json()[0]["task_id"]
    ok = ctx.post(mert, f"/api/v1/workflows/tasks/{task_id}/decision", {"action": "approve"})
    assert ok.status_code == 200 and ok.json()["state"] == "approved", ok.text

    # Module 1 ledger and balance: one new line, two working days used.
    with ctx.db() as db:
        entries = list(
            db.execute(
                select(HrLeaveEntry)
                .where(HrLeaveEntry.employee_id == ayla_id)
                .order_by(HrLeaveEntry.id)
            ).scalars()
        )
    assert len(entries) == entries_before + 1
    assert (entries[-1].leave_type, float(entries[-1].delta_days)) == ("sick", -2.0)
    assert entries[-1].source == "workflow"
    assert _sick_balance(ctx, ayla_id) == used_before + 2
    ledger = admin.get(f"{HR}/leave/{ayla_id}/ledger").json()
    assert ledger["employee_id"] == ayla_id

    # Module 3: the sick days are unplanned absence. The month is read up to today, so one
    # of the two days (today) counts now and the next one when it has passed.
    assert indicator(admin, "absenteeism_rate", month) > absence_before


# --- 4. payroll ------------------------------------------------------------------------------


def test_payroll_run_and_pay_change_reach_module_3_labour_cost(ctx: Ctx) -> None:
    spec, admin = ctx.as_role("hr_specialist"), ctx.as_role("hr_admin")
    person = big_department_member(ctx)
    month = month_of(ctx)
    with ctx.db() as db:
        pay = db.get(HrCompensation, person.id)
        assert pay is not None
        old_base, pct, grade = pay.annual_base, pay.bonus_target_pct, pay.pay_grade
    cost_before = indicator(admin, "labour_cost_month", month)
    assert cost_before is not None

    raise_by = Decimal(120_000)
    r = ctx.post(
        spec,
        f"{HR}/payroll/employees/{person.id}/pay-changes",
        {
            "effective_from": f"{month}-01",
            "annual_base": str(old_base + raise_by),
            "pay_grade": grade,
            "bonus_target_pct": str(pct),
            "reason": "Annual review",
        },
    )
    assert r.status_code == 201, r.text
    run = ctx.post(spec, f"{HR}/payroll/runs", {"period": month})
    assert run.status_code == 201, run.text
    calculated = ctx.post(spec, f"{HR}/payroll/runs/{run.json()['id']}/calculate")
    assert calculated.status_code == 200, calculated.text
    run_view = calculated.json()
    approved = ctx.post(
        admin, f"{HR}/payroll/runs/{run_view['id']}/approve", {"version": run_view["version"]}
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved", approved.text

    # The payslip carries the new pay, and the approved run is what Module 1 offers as totals.
    with ctx.db() as db:
        slip = db.execute(
            select(HrPayslip).where(
                HrPayslip.run_id == run_view["id"], HrPayslip.employee_id == person.id
            )
        ).scalar_one()
        # Gross is the new monthly base plus whatever bonuses and allowances the run adds.
        assert slip.gross >= ((old_base + raise_by) / 12).quantize(Decimal("0.01"))
        totals = ctx.client.app.state.container.ports.payroll_totals(db).department_totals(month)
        mine = next(t for t in totals if t.department_id == person.department_id)
        slips = list(
            db.execute(
                select(HrPayslip).where(
                    HrPayslip.run_id == run_view["id"],
                    HrPayslip.department_id == person.department_id,
                )
            ).scalars()
        )
        assert mine.headcount == len(slips) and mine.total_gross == sum(s.gross for s in slips)

    # Module 3 reads the same pay: the monthly labour cost rose by the raise (with bonus target).
    expected = float(raise_by / 12 * (1 + pct / 100))
    cost_after = indicator(admin, "labour_cost_month", month)
    assert abs((cost_after - cost_before) - expected) < 0.02


# --- 5. performance --------------------------------------------------------------------------


def test_released_review_cycle_reaches_the_module_3_rating_indicator(ctx: Ctx) -> None:
    perf = "/api/v1/talent/performance"
    admin, spec, mert = (
        ctx.as_role("hr_admin"),
        ctx.as_role("hr_specialist"),
        ctx.as_role("manager"),
    )
    mert_id = ctx.employee_id("manager")
    month = month_of(ctx)
    rating_before = indicator(admin, "average_rating", month)

    # Six more people report to Mert (an org change HR makes through the API), so the group
    # reaches the minimum size and the average is shown.
    pool = [
        e
        for e in _ordinary_employees(ctx)
        if e.manager_id not in (None, mert_id) and e.id != mert_id  # not the CEO, not his team
    ][:6]
    for e in pool:
        r = ctx.put(admin, f"{HR}/employees/{e.id}/manager", {"manager_id": mert_id})
        assert r.status_code == 200, r.text
    team = _reports_of(ctx, mert_id)
    assert len(team) >= 6

    cycle = ctx.post(
        spec,
        f"{perf}/cycles",
        {
            "name": "November review",
            "period_start": "2026-11-01",
            "period_end": today(ctx).isoformat(),
            "self_due": "2026-11-25",
            "manager_due": "2026-11-30",
        },
    )
    assert cycle.status_code == 201, cycle.text
    cid = cycle.json()["id"]
    for step in ("goal_setting", "self_review", "manager_review"):
        assert ctx.post(spec, f"{perf}/cycles/{cid}/status", {"status": step}).status_code == 200
    ratings = {"delivery": 5, "collaboration": 5, "ownership": 5, "communication": 5, "growth": 5}
    for emp_id in team:
        r = ctx.put(
            mert,
            f"{perf}/reviews/{cid}/employees/{emp_id}",
            {"ratings": ratings, "overall": 5, "comments": "Outstanding.", "submit": True},
        )
        assert r.status_code == 200, r.text
    for step in ("calibration", "released"):
        r = ctx.post(spec, f"{perf}/cycles/{cid}/status", {"status": step})
        assert r.status_code == 200, r.text

    rating_after = indicator(admin, "average_rating", month)
    assert rating_after == 5.0, "Module 3 shows the newly released cycle"
    assert rating_before != rating_after


# --- 6. internal promotion -------------------------------------------------------------------


def test_internal_promotion_reaches_the_module_1_job_history_once(ctx: Ctx) -> None:
    """Internal opening -> application -> hire decision -> HR applies it -> Module 1 record.

    The move goes through the real ``JobMoves`` port into the HRIS rules. A second apply
    returns the same result and writes nothing.
    """
    hr, admin = ctx.as_role("hr_specialist"), ctx.as_role("hr_admin")
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    ayla_id, deniz_id = ctx.employee_id("employee"), ctx.employee_id("hr_admin")
    with ctx.db() as db:
        me = db.get(HrEmployee, ayla_id)
        deniz = db.get(HrEmployee, deniz_id)
        assert me is not None and deniz is not None
        old_title, old_dept, new_dept = me.job_title, me.department_id, deniz.department_id
    assert old_dept != new_dept, "the move crosses departments"
    # A career path where the new title is a later step than Ayla's title: a promotion.
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key="flow-path", name="Flow path", active=True))
        db.add_all(
            [
                TaCareerStep(path_key="flow-path", position=1, title=old_title),
                TaCareerStep(path_key="flow-path", position=2, title="Lead people engineer"),
            ]
        )
    body = {
        "title": "Lead people engineer",
        "department_id": new_dept,
        "hiring_manager_employee_id": deniz_id,
        "headcount": 1,
        "visibility": "internal",
        "skills": [{"skill_key": "python", "min_level": 2, "weight": 3, "required": False}],
        "keywords": [],
    }
    req = ctx.post(hr, f"{REC}/requisitions", body)
    assert req.status_code == 201, req.text
    req_id = req.json()["id"]
    assert ctx.post(hr, f"{REC}/requisitions/{req_id}/submit").status_code == 200
    assert ctx.post(admin, f"{REC}/requisitions/{req_id}/approve").status_code == 200
    applied = ctx.post(ayla, f"{CAREER}/openings/{req_id}/apply", {"note": ""})
    assert applied.status_code == 201, applied.text
    app_id = applied.json()["id"]
    for stage in ("screening", "interview", "offer"):
        r = ctx.post(hr, f"{REC}/applications/{app_id}/stage", {"stage": stage, "reason": None})
        assert r.status_code == 200, r.text
    decision = ctx.post(
        admin,
        f"{REC}/applications/{app_id}/decision",
        {
            "outcome": "hire",
            "reason": "Ready for the lead role.",
            "start_date": today(ctx).isoformat(),
        },
    )
    assert decision.status_code == 200, decision.text
    history_before = admin.get(f"{HR}/employees/{ayla_id}/job-history").json()
    assert admin.get(f"{HR}/employees/{ayla_id}").json()["job_title"] == old_title

    (pending,) = [
        m for m in hr.get(f"{CAREER}/internal/moves").json() if m["application_id"] == app_id
    ]
    assert (pending["status"], pending["kind"], pending["can_apply"]) == ("due", "promotion", True)
    # Not HR: refused before anything changes, and the refusal is in the audit log.
    denied = ctx.post(mert, f"{CAREER}/internal/moves/{app_id}/apply")
    assert denied.status_code == 403

    first = ctx.post(hr, f"{CAREER}/internal/moves/{app_id}/apply")
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "applied"
    assert set(first.json()["change_types"]) == {"promotion", "transfer", "manager_change"}
    record = admin.get(f"{HR}/employees/{ayla_id}").json()
    assert (record["job_title"], record["department_id"], record["manager_id"]) == (
        "Lead people engineer",
        new_dept,
        deniz_id,
    )
    history = admin.get(f"{HR}/employees/{ayla_id}/job-history").json()
    added = [h for h in history if h["id"] not in {x["id"] for x in history_before}]
    assert sorted(h["change_type"] for h in added) == ["manager_change", "promotion", "transfer"]
    assert all(h["effective_date"] == today(ctx).isoformat() for h in added)
    assert all(h["note"] == f"Internal move (application {app_id})" for h in added)

    again = ctx.post(hr, f"{CAREER}/internal/moves/{app_id}/apply")
    assert again.status_code == 200 and again.json()["applied_at"] == first.json()["applied_at"]
    assert len(admin.get(f"{HR}/employees/{ayla_id}/job-history").json()) == len(history)
    with ctx.db() as db:
        applied_events = db.execute(
            select(func.count())
            .select_from(AuditEventRow)
            .where(AuditEventRow.event_type == "internal.move_applied")
        ).scalar_one()
        denials = db.execute(
            select(func.count())
            .select_from(AuditEventRow)
            .where(
                AuditEventRow.event_type == "access.denied",
                AuditEventRow.target == "permission:career:manage",
            )
        ).scalar_one()
    assert (applied_events, denials) == (1, 1)


def _ordinary_employees(ctx: Ctx) -> list[HrEmployee]:
    """Active people without a login who are not department heads."""
    with ctx.db() as db:
        heads = {d.head_employee_id for d in db.execute(select(HrDepartment)).scalars()}
        demo = {ctx.employee_id(r) for r in ("employee", "manager", "hr_specialist", "hr_admin")}
        return list(
            db.execute(
                select(HrEmployee)
                .where(HrEmployee.status == "active", HrEmployee.id.not_in(heads | demo))
                .order_by(HrEmployee.id)
            ).scalars()
        )


def _reports_of(ctx: Ctx, manager_id: int) -> list[int]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(HrEmployee.id).where(
                    HrEmployee.manager_id == manager_id, HrEmployee.status == "active"
                )
            ).scalars()
        )
