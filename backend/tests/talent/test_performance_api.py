"""Module 2 performance and goals: HTTP API tests (slice 2.2.3).

Roles used: employee (Ayla Demir), manager (Mert Kaya, her manager), HR specialist (Selin
Aydin) and HR admin (Deniz Arslan). Every test builds its own review cycle, so the seeded
history never matters.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.models import HrEmployee
from app.modules.talent.performance.models import (
    TaFeedbackRequest,
    TaFeedbackResponse,
    TaReview,
)
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from app.platform.notifications.models import NtfOutboxEvent
from tests.conftest import EMAILS, PASSWORD, Ctx

API = "/api/v1/talent/performance"
ORDER = ["draft", "goal_setting", "self_review", "manager_review", "calibration", "released"]
RATINGS = {"delivery": 4, "collaboration": 3, "ownership": 4, "communication": 3, "growth": 5}


@pytest.fixture
def who(ctx: Ctx) -> SimpleNamespace:
    with ctx.db() as db:
        ayla = db.get(HrEmployee, ctx.employee_id("employee"))
        assert ayla is not None
        mert = ctx.employee_id("manager")
        chain: list[int] = []  # Ayla's managers, from Mert up to the top
        boss = ayla.manager_id
        while boss is not None:
            chain.append(boss)
            boss = db.get(HrEmployee, boss).manager_id  # type: ignore[union-attr]
        # People who are none of the demo accounts and not above Ayla: free to answer a 360.
        others = [
            i
            for i in db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars()
            if i
            not in {
                ayla.id,
                mert,
                ctx.employee_id("hr_specialist"),
                ctx.employee_id("hr_admin"),
                *chain,
            }
        ]
        dept = ayla.department_id
    return SimpleNamespace(
        employee=ayla.id,
        manager=mert,
        chain=chain,
        hr=ctx.employee_id("hr_specialist"),
        hr_admin=ctx.employee_id("hr_admin"),
        dept=dept,
        others=others,
    )


def new_cycle(ctx: Ctx, hr: TestClient, upto: str = "goal_setting") -> int:
    r = ctx.post(
        hr,
        f"{API}/cycles",
        {
            "name": "Test cycle",
            "period_start": "2026-07-01",
            "period_end": "2026-12-31",
            "self_due": "2026-12-15",
            "manager_due": "2026-12-31",
        },
    )
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    advance(ctx, hr, cid, upto)
    return cid


def advance(ctx: Ctx, hr: TestClient, cid: int, to: str) -> None:
    for step in ORDER[1 : ORDER.index(to) + 1]:
        r = ctx.post(hr, f"{API}/cycles/{cid}/status", {"status": step})
        if r.status_code == 409:  # already past this step
            continue
        assert r.status_code == 200, r.text


def goal(ctx: Ctx, c: TestClient, cid: int, **kw: object) -> dict:
    body = {
        "cycle_id": cid,
        "kind": "key_result",
        "title": "Raise coverage",
        "unit": "%",
        "baseline": 0,
        "target": 100,
        **kw,
    }
    r = ctx.post(c, f"{API}/goals", body)
    assert r.status_code == 201, r.text
    return r.json()


def dept_objective(ctx: Ctx, hr: TestClient, cid: int, dept: int) -> dict:
    return goal(
        ctx,
        hr,
        cid,
        kind="objective",
        owner_kind="department",
        owner_department_id=dept,
        title="Engineering delivers the plan",
        baseline=None,
        target=None,
        unit=None,
    )


def checkin(ctx: Ctx, c: TestClient, gid: int, value: float) -> object:
    return ctx.post(c, f"{API}/goals/{gid}/checkins", {"value": value, "note": "weekly"})


def denied(ctx: Ctx, reason: str) -> int:
    with ctx.db() as db:
        rows = db.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "access.denied")
        ).scalars()
        return sum(1 for r in rows if r.details.get("reason") == reason)


def write_review(ctx: Ctx, c: TestClient, path: str, **kw: object) -> object:
    body = {"ratings": RATINGS, "overall": 4, "comments": "Solid period.", "submit": True, **kw}
    return ctx.put(c, f"{API}/reviews/{path}", body)


# --- Cycles ---------------------------------------------------------------------------


def test_hr_creates_a_cycle_and_moves_it_forward_only(ctx: Ctx, hr: TestClient) -> None:
    cid = new_cycle(ctx, hr, "draft")
    r = hr.get(f"{API}/cycles")
    row = next(c for c in r.json() if c["id"] == cid)
    assert row["status"] == "draft" and row["next_status"] == "goal_setting"
    skip = ctx.post(hr, f"{API}/cycles/{cid}/status", {"status": "self_review"})
    assert skip.status_code == 409 and skip.json()["error"]["code"] == "invalid_transition"
    assert ctx.post(hr, f"{API}/cycles/{cid}/status", {"status": "goal_setting"}).status_code == 200
    back = ctx.post(hr, f"{API}/cycles/{cid}/status", {"status": "draft"})
    assert back.status_code == 409


def test_cycle_dates_are_validated(ctx: Ctx, hr: TestClient) -> None:
    bad = {
        "name": "Odd",
        "period_start": "2026-07-01",
        "period_end": "2026-06-01",
        "self_due": "2026-07-02",
        "manager_due": "2026-07-03",
    }
    r = ctx.post(hr, f"{API}/cycles", bad)
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "period_end"
    assert (
        ctx.post(hr, f"{API}/cycles", {**bad, "name": "x", "period_end": "2026-12-01"}).status_code
        == 422
    )


def test_employee_cannot_manage_cycles_and_never_sees_a_draft(
    ctx: Ctx, hr: TestClient, employee: TestClient
) -> None:
    cid = new_cycle(ctx, hr, "draft")
    assert (
        ctx.post(
            employee,
            f"{API}/cycles",
            {
                "name": "Mine",
                "period_start": "2026-01-01",
                "period_end": "2026-06-30",
                "self_due": "2026-06-01",
                "manager_due": "2026-06-30",
            },
        ).status_code
        == 403
    )
    assert (
        ctx.post(employee, f"{API}/cycles/{cid}/status", {"status": "goal_setting"}).status_code
        == 403
    )
    assert cid not in [c["id"] for c in employee.get(f"{API}/cycles").json()]
    assert employee.get(f"{API}/goals/tree", params={"cycle_id": cid}).status_code == 404


@pytest.mark.parametrize("role", ["system_admin", "auditor"])
def test_operators_and_auditors_have_no_access(ctx: Ctx, role: str) -> None:
    c = ctx.as_role(role)
    assert c.get(f"{API}/cycles").status_code == 403
    assert c.get(f"{API}/feedback/notes").status_code == 403


# --- Goals ----------------------------------------------------------------------------


def test_employee_creates_own_okr_under_department_objective(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    obj = dept_objective(ctx, hr, cid, who.dept)
    kr = goal(
        ctx, employee, cid, parent_goal_id=obj["id"], title="Coverage to 80", baseline=60, target=80
    )
    assert kr["owner_employee_id"] == who.employee and kr["progress_pct"] == 0.0
    assert checkin(ctx, employee, kr["id"], 70).status_code == 201
    tree = employee.get(f"{API}/goals/tree", params={"cycle_id": cid}).json()
    by_id = {n["id"]: n for n in tree["nodes"]}
    assert by_id[kr["id"]]["progress_pct"] == 50.0
    assert by_id[obj["id"]]["progress_pct"] == 50.0  # the objective rolls up its child
    assert by_id[kr["id"]]["depth"] == 2 and by_id[kr["id"]]["can_checkin"] is True
    assert by_id[obj["id"]]["can_edit"] is False  # a department goal is not the employee's to edit


def test_goal_tree_rolls_up_company_department_person(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    company = goal(
        ctx,
        hr,
        cid,
        kind="objective",
        owner_kind="company",
        title="Company plan",
        baseline=None,
        target=None,
        unit=None,
    )
    dept = goal(
        ctx,
        hr,
        cid,
        kind="objective",
        owner_kind="department",
        owner_department_id=who.dept,
        parent_goal_id=company["id"],
        title="Dept plan",
        baseline=None,
        target=None,
        unit=None,
    )
    mine = goal(
        ctx,
        employee,
        cid,
        kind="objective",
        parent_goal_id=dept["id"],
        title="My plan",
        baseline=None,
        target=None,
        unit=None,
    )
    a = goal(ctx, employee, cid, parent_goal_id=mine["id"], title="KR a", weight=1)
    b = goal(ctx, employee, cid, parent_goal_id=mine["id"], title="KR b", weight=3)
    checkin(ctx, employee, a["id"], 100)
    checkin(ctx, employee, b["id"], 40)
    nodes = {
        n["id"]: n
        for n in employee.get(f"{API}/goals/tree", params={"cycle_id": cid}).json()["nodes"]
    }
    assert nodes[mine["id"]]["progress_pct"] == 55.0  # (100*1 + 40*3) / 4
    assert nodes[dept["id"]]["progress_pct"] == 55.0
    assert nodes[company["id"]]["progress_pct"] == 55.0
    assert nodes[b["id"]]["depth"] == 4


def test_objective_without_measures_has_no_progress(
    ctx: Ctx, hr: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    obj = dept_objective(ctx, hr, cid, who.dept)
    assert obj["progress_pct"] is None


def test_employee_cannot_create_goal_for_peer(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    r = ctx.post(
        employee,
        f"{API}/goals",
        {
            "cycle_id": cid,
            "kind": "kpi",
            "title": "Peer KPI",
            "baseline": 0,
            "target": 5,
            "owner_employee_id": who.others[0],
        },
    )
    assert r.status_code == 403
    assert denied(ctx, "goal_for_other_person") == 1
    # company and department goals belong to HR and department heads
    r = ctx.post(
        employee,
        f"{API}/goals",
        {"cycle_id": cid, "kind": "objective", "title": "Company thing", "owner_kind": "company"},
    )
    assert r.status_code == 403 and denied(ctx, "company_goal_hr_only") == 1


def test_manager_creates_a_goal_for_a_report(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(
        ctx,
        manager,
        cid,
        kind="kpi",
        title="Tickets closed",
        baseline=0,
        target=20,
        owner_employee_id=who.employee,
    )
    assert g["owner_employee_id"] == who.employee


def test_manager_checkin_on_report_goal(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(ctx, employee, cid, kind="kpi", title="Tickets closed", baseline=0, target=20)
    r = checkin(ctx, manager, g["id"], 10)
    assert r.status_code == 201 and r.json()["progress_pct"] == 50.0
    detail = manager.get(f"{API}/goals/{g['id']}").json()
    assert [c["value"] for c in detail["checkins"]] == [10.0]


def test_checkin_by_a_stranger_or_hr_is_denied(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(ctx, employee, cid, kind="kpi", title="Tickets closed", baseline=0, target=20)
    assert (
        checkin(ctx, hr, g["id"], 10).status_code == 403
    )  # HR reads personal goals, not measures them
    assert denied(ctx, "checkin_not_owner_or_manager") == 1
    peer = ctx.as_role("hr_admin")
    assert checkin(ctx, peer, g["id"], 10).status_code == 403


def test_goal_locked_after_cycle_close(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(ctx, employee, cid, kind="kpi", title="Tickets closed", baseline=0, target=20)
    advance(ctx, hr, cid, "calibration")
    r = checkin(ctx, employee, g["id"], 5)
    assert r.status_code == 409 and r.json()["error"]["code"] == "cycle_closed"
    r = employee.patch(
        f"{API}/goals/{g['id']}", json={"title": "Changed"}, headers=ctx.csrf(employee)
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "cycle_closed"
    r = ctx.post(
        employee,
        f"{API}/goals",
        {"cycle_id": cid, "kind": "kpi", "title": "Late KPI", "baseline": 0, "target": 5},
    )
    assert r.status_code == 409


def test_goals_cannot_be_added_to_a_draft_cycle(
    ctx: Ctx, hr: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "draft")
    r = ctx.post(
        hr,
        f"{API}/goals",
        {"cycle_id": cid, "kind": "objective", "title": "Plan", "owner_kind": "company"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "cycle_not_open"


def test_goal_validation(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    obj = dept_objective(ctx, hr, cid, who.dept)
    base = {"cycle_id": cid, "title": "A goal", "parent_goal_id": obj["id"]}

    def post(**kw: object) -> object:
        return ctx.post(employee, f"{API}/goals", {**base, **kw})

    r = post(kind="key_result", baseline=5, target=5)
    assert r.status_code == 422 and r.json()["error"]["code"] == "target_equals_baseline"
    r = post(kind="key_result", baseline=None, target=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "measure_required"
    r = post(kind="key_result", baseline=0, target=1, parent_goal_id=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "key_result_needs_parent"
    assert post(kind="key_result", baseline=0, target=1, title="ab").status_code == 422
    assert post(kind="key_result", baseline=0, target=1, weight=0).status_code == 422
    assert post(kind="bogus", baseline=0, target=1).status_code == 422
    # a key result cannot be a parent
    kr = post(kind="key_result", baseline=0, target=1).json()
    r = post(kind="key_result", baseline=0, target=1, parent_goal_id=kr["id"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "parent_not_objective"
    # a person goal under another department's objective is refused
    with ctx.db() as db:
        other_dept = (
            db.execute(select(HrEmployee.department_id).where(HrEmployee.department_id != who.dept))
            .scalars()
            .first()
        )
    other = dept_objective(ctx, hr, cid, other_dept)
    r = post(kind="key_result", baseline=0, target=1, parent_goal_id=other["id"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "parent_department"


def test_parent_must_be_in_the_same_cycle(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    first = new_cycle(ctx, hr)
    second = new_cycle(ctx, hr)
    obj = dept_objective(ctx, hr, first, who.dept)
    r = ctx.post(
        employee,
        f"{API}/goals",
        {
            "cycle_id": second,
            "kind": "key_result",
            "title": "Cross cycle",
            "baseline": 0,
            "target": 1,
            "parent_goal_id": obj["id"],
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "parent_cycle"


def test_goal_tree_depth_limit_and_cycle(ctx: Ctx, hr: TestClient, who: SimpleNamespace) -> None:
    cid = new_cycle(ctx, hr)

    def obj(parent: int | None, **kw: object) -> dict:
        return goal(
            ctx,
            hr,
            cid,
            kind="objective",
            owner_kind="company",
            parent_goal_id=parent,
            title="Level",
            baseline=None,
            target=None,
            unit=None,
            **kw,
        )

    a = obj(None)
    b = obj(a["id"])
    c = obj(b["id"])
    d = obj(c["id"])
    too_deep = ctx.post(
        hr,
        f"{API}/goals",
        {
            "cycle_id": cid,
            "kind": "objective",
            "owner_kind": "company",
            "title": "Level five",
            "parent_goal_id": d["id"],
        },
    )
    assert too_deep.status_code == 422 and too_deep.json()["error"]["code"] == "depth_limit"
    loop = hr.patch(
        f"{API}/goals/{a['id']}", json={"parent_goal_id": c["id"]}, headers=ctx.csrf(hr)
    )
    assert loop.status_code == 409 and loop.json()["error"]["code"] == "goal_cycle"
    itself = hr.patch(
        f"{API}/goals/{b['id']}", json={"parent_goal_id": b["id"]}, headers=ctx.csrf(hr)
    )
    assert itself.status_code == 409


def test_patch_goal_changes_status_and_rules_still_apply(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(ctx, employee, cid, kind="kpi", title="Tickets closed", baseline=0, target=20)
    r = employee.patch(f"{API}/goals/{g['id']}", json={"target": 0}, headers=ctx.csrf(employee))
    assert r.status_code == 422 and r.json()["error"]["code"] == "target_equals_baseline"
    r = employee.patch(
        f"{API}/goals/{g['id']}", json={"status": "dropped"}, headers=ctx.csrf(employee)
    )
    assert r.status_code == 200 and r.json()["status"] == "dropped"
    assert checkin(ctx, employee, g["id"], 3).status_code == 409
    obj = dept_objective(ctx, hr, cid, who.dept)
    r = hr.patch(f"{API}/goals/{obj['id']}", json={"target": 5}, headers=ctx.csrf(hr))
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_measured"
    assert checkin(ctx, hr, obj["id"], 5).status_code == 422


def test_goal_scope_for_other_people(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    g = goal(ctx, employee, cid, kind="kpi", title="Private goal", baseline=0, target=20)
    # HR may read; the manager may read; a colleague may not
    assert (
        hr.get(
            f"{API}/goals/tree", params={"cycle_id": cid, "employee_id": who.employee}
        ).status_code
        == 200
    )
    assert (
        manager.get(
            f"{API}/goals/tree", params={"cycle_id": cid, "employee_id": who.employee}
        ).status_code
        == 200
    )
    r = manager.get(f"{API}/goals/tree", params={"cycle_id": cid, "employee_id": who.hr})
    assert r.status_code == 403 and denied(ctx, "goal_scope") == 1
    assert manager.get(f"{API}/goals/{g['id']}").status_code == 200


def test_tree_counts_hidden_branches(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    obj = dept_objective(ctx, hr, cid, who.dept)
    goal(
        ctx, employee, cid, parent_goal_id=obj["id"], title="Ayla key result", baseline=0, target=10
    )
    goal(
        ctx,
        manager,
        cid,
        parent_goal_id=obj["id"],
        title="Mert key result",
        baseline=0,
        target=10,
        owner_employee_id=who.manager,
    )
    # Mert sees the department objective with his own result; Ayla's result is only counted.
    # (He manages Ayla, but the default tree shows the caller's own goals.)
    mine = manager.get(f"{API}/goals/tree", params={"cycle_id": cid}).json()["nodes"]
    titles = [n["title"] for n in mine]
    assert "Mert key result" in titles and "Ayla key result" not in titles
    node = next(n for n in mine if n["id"] == obj["id"])
    assert node["hidden_children"] == 1
    # an employee's own tree hides Mert's goal the same way
    own = employee.get(f"{API}/goals/tree", params={"cycle_id": cid}).json()["nodes"]
    assert "Mert key result" not in [n["title"] for n in own]


# --- Reviews --------------------------------------------------------------------------


def test_self_review_only_in_review_phase(ctx: Ctx, hr: TestClient, employee: TestClient) -> None:
    cid = new_cycle(ctx, hr, "goal_setting")
    r = write_review(ctx, employee, f"{cid}/self")
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_phase"
    advance(ctx, hr, cid, "self_review")
    draft = write_review(ctx, employee, f"{cid}/self", submit=False, overall=None)
    assert draft.status_code == 200 and draft.json()["self_review"]["status"] == "draft"
    assert draft.json()["can_edit"] is True
    done = write_review(ctx, employee, f"{cid}/self")
    assert done.status_code == 200 and done.json()["self_review"]["status"] == "submitted"
    again = write_review(ctx, employee, f"{cid}/self")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_submitted"
    advance(ctx, hr, cid, "manager_review")
    late = write_review(ctx, employee, f"{cid}/self")
    assert late.status_code == 409


def test_review_validation(ctx: Ctx, hr: TestClient, employee: TestClient) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    assert (
        write_review(ctx, employee, f"{cid}/self", overall=None).status_code == 422
    )  # needs an overall
    assert write_review(ctx, employee, f"{cid}/self", overall=6).status_code == 422
    assert write_review(ctx, employee, f"{cid}/self", ratings={"delivery": 0}).status_code == 422
    assert write_review(ctx, employee, f"{cid}/self", ratings={"charisma": 3}).status_code == 422
    assert write_review(ctx, employee, f"{cid}/self", comments="x" * 4001).status_code == 422


def test_manager_reviews_only_reports(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    stranger = who.hr  # not below the manager
    r = write_review(ctx, manager, f"{cid}/employees/{stranger}")
    assert r.status_code == 403 and denied(ctx, "not_a_report") == 1
    r = write_review(ctx, manager, f"{cid}/employees/{who.employee}")
    assert r.status_code == 200 and r.json()["manager_review"]["status"] == "submitted"
    assert r.json()["can_write_manager_review"] is False
    again = write_review(ctx, manager, f"{cid}/employees/{who.employee}")
    assert again.status_code == 409
    assert write_review(ctx, manager, f"{cid}/employees/999999").status_code == 404


def test_manager_review_only_in_manager_phase(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    r = write_review(ctx, manager, f"{cid}/employees/{who.employee}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_phase"


def test_manager_cannot_review_self(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    r = write_review(ctx, manager, f"{cid}/employees/{who.manager}")
    assert r.status_code == 403
    assert denied(ctx, "self_review") == 1


def test_employee_and_hr_cannot_write_a_manager_review(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    assert write_review(ctx, employee, f"{cid}/employees/{who.employee}").status_code == 403
    assert (
        write_review(ctx, hr, f"{cid}/employees/{who.employee}").status_code == 403
    )  # HR does not edit content
    assert employee.get(f"{API}/reviews/{cid}/team").status_code == 403


def test_team_list_shows_reports_with_status(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    write_review(ctx, employee, f"{cid}/self", comments="Ayla's private draft words")
    team = manager.get(f"{API}/reviews/{cid}/team").json()
    row = next(r for r in team["rows"] if r["employee_id"] == who.employee)
    assert row["self_status"] == "submitted" and row["manager_status"] == "not_started"
    assert who.manager not in [r["employee_id"] for r in team["rows"]]
    advance(ctx, hr, cid, "manager_review")
    row = next(
        r
        for r in manager.get(f"{API}/reviews/{cid}/team").json()["rows"]
        if r["employee_id"] == who.employee
    )
    assert row["can_review"] is True


def test_manager_sees_submitted_self_review_but_not_a_draft(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    write_review(ctx, employee, f"{cid}/self", submit=False, overall=None, comments="draft words")
    seen = manager.get(f"{API}/reviews/{cid}/employees/{who.employee}").json()
    assert seen["self_review"] is None
    write_review(ctx, employee, f"{cid}/self", comments="submitted words")
    seen = manager.get(f"{API}/reviews/{cid}/employees/{who.employee}").json()
    assert seen["self_review"]["comments"] == "submitted words"


def test_employee_sees_review_only_after_release(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    write_review(ctx, employee, f"{cid}/self")
    advance(ctx, hr, cid, "manager_review")
    # the manager's draft stays hidden from the employee
    write_review(
        ctx,
        manager,
        f"{cid}/employees/{who.employee}",
        submit=False,
        comments="manager draft words",
    )
    mine = employee.get(f"{API}/reviews/{cid}/self").json()
    assert mine["manager_review"] is None and mine["result"] is None
    write_review(
        ctx, manager, f"{cid}/employees/{who.employee}", comments="manager final words", overall=4
    )
    for path in (f"{cid}/self", f"{cid}/employees/{who.employee}"):
        body = employee.get(f"{API}/reviews/{path}").json()
        assert body["manager_review"] is None and body["result"] is None, path
    advance(ctx, hr, cid, "calibration")
    assert employee.get(f"{API}/reviews/{cid}/self").json()["result"] is None
    advance(ctx, hr, cid, "released")
    body = employee.get(f"{API}/reviews/{cid}/self").json()
    assert body["result"] == {"overall": 4, "label": "Exceeds expectations", "calibrated": False}
    assert body["manager_review"]["comments"] == "manager final words"
    assert body["manager_review"]["calibration_note"] is None


def test_employee_cannot_read_another_employees_review(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    r = employee.get(f"{API}/reviews/{cid}/employees/{who.manager}")
    assert r.status_code == 403 and denied(ctx, "review_scope") == 1


def test_calibration_changes_the_final_rating_and_needs_a_reason(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{who.employee}", overall=3)
    early = ctx.post(
        hr,
        f"{API}/reviews/{cid}/employees/{who.employee}/calibrate",
        {"overall": 4, "note": "Matches the department"},
    )
    assert early.status_code == 409 and early.json()["error"]["code"] == "wrong_phase"
    advance(ctx, hr, cid, "calibration")
    assert (
        ctx.post(
            hr,
            f"{API}/reviews/{cid}/employees/{who.employee}/calibrate",
            {"overall": 4, "note": "x"},
        ).status_code
        == 422
    )
    r = ctx.post(
        hr,
        f"{API}/reviews/{cid}/employees/{who.employee}/calibrate",
        {"overall": 4, "note": "Matches the department"},
    )
    assert r.status_code == 200 and r.json()["manager_review"]["calibrated_overall"] == 4
    assert r.json()["can_calibrate"] is True
    advance(ctx, hr, cid, "released")
    mine = employee.get(f"{API}/reviews/{cid}/self").json()
    assert mine["result"] == {"overall": 4, "label": "Exceeds expectations", "calibrated": True}
    assert "department" not in str(mine["manager_review"]["calibration_note"])


def test_manager_cannot_calibrate_and_hr_cannot_calibrate_self(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "calibration")
    body = {"overall": 4, "note": "Because"}
    assert (
        ctx.post(
            manager, f"{API}/reviews/{cid}/employees/{who.employee}/calibrate", body
        ).status_code
        == 403
    )
    r = ctx.post(hr, f"{API}/reviews/{cid}/employees/{who.hr}/calibrate", body)
    assert r.status_code == 403 and denied(ctx, "self_calibration") == 1
    r = ctx.post(hr, f"{API}/reviews/{cid}/employees/{who.employee}/calibrate", body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_manager_review"


def test_released_rating_never_changes(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{who.employee}", overall=3)
    advance(ctx, hr, cid, "released")
    body = {"overall": 5, "note": "Too late"}
    assert (
        ctx.post(hr, f"{API}/reviews/{cid}/employees/{who.employee}/calibrate", body).status_code
        == 409
    )
    assert (
        write_review(ctx, manager, f"{cid}/employees/{who.employee}", overall=5).status_code == 409
    )
    assert ctx.post(hr, f"{API}/cycles/{cid}/status", {"status": "calibration"}).status_code == 409
    with ctx.db() as db:
        r = db.execute(
            select(TaReview).where(TaReview.cycle_id == cid, TaReview.kind == "manager")
        ).scalar_one()
        assert (r.overall, r.final_overall) == (3, 3)


def test_release_emits_review_completed(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{who.employee}", overall=4)
    advance(ctx, hr, cid, "released")
    with ctx.db() as db:
        events = [
            e.payload
            for e in db.execute(
                select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == "review.completed")
            ).scalars()
            if e.payload["data"]["cycle_id"] == cid
        ]
    assert len(events) == 1
    assert events[0]["data"] == {"employee_id": who.employee, "cycle_id": cid, "overall": 4}
    assert events[0]["recipients"] == [ctx.user_id("employee")]
    assert ctx.relay() >= 1  # the worker turns it into a notification


def test_review_submit_and_release_are_audited_without_content(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    write_review(ctx, employee, f"{cid}/self", comments="ZZZ-secret-comment")
    advance(ctx, hr, cid, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{who.employee}", comments="ZZZ-manager-secret")
    advance(ctx, hr, cid, "calibration")
    ctx.post(
        hr,
        f"{API}/reviews/{cid}/employees/{who.employee}/calibrate",
        {"overall": 5, "note": "ZZZ-calibration-secret"},
    )
    advance(ctx, hr, cid, "released")
    with ctx.db() as db:
        rows = list(db.execute(select(AuditEventRow)).scalars())
    events = {r.event_type for r in rows}
    assert {
        "review.submitted",
        "review.released",
        "review.calibrated",
        "performance.cycle_status_changed",
        "performance.cycle_created",
    } <= events
    dump = " ".join(f"{r.target} {r.details}" for r in rows)
    assert "ZZZ" not in dump
    released = next(r for r in rows if r.event_type == "review.released")
    assert released.details == {"count": 1}


def test_hr_overview_lists_everyone_with_statuses(
    ctx: Ctx, hr: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{who.employee}", overall=3)
    page = hr.get(f"{API}/reviews/{cid}/all", params={"limit": 100}).json()
    assert page["total"] >= 30
    row = next(r for r in page["items"] if r["employee_id"] == who.employee)
    assert row["manager_status"] == "submitted" and row["manager_overall"] == 3
    assert manager.get(f"{API}/reviews/{cid}/all").status_code == 403


# --- 360 feedback ---------------------------------------------------------------------


def ask(ctx: Ctx, c: TestClient, cid: int, providers: list[int], **kw: object) -> object:
    return ctx.post(
        c, f"{API}/feedback/requests", {"cycle_id": cid, "provider_employee_ids": providers, **kw}
    )


def colleague_clients(ctx: Ctx, who: SimpleNamespace, n: int) -> dict[int, TestClient]:
    """``n`` fictional colleagues of Ayla (not her managers), each signed in.

    The demo has too few login accounts for a 360 above the minimum, so the test gives
    some seeded employees an account with the demo password.
    """
    ids = who.others[:n]
    with ctx.db() as db, db.begin():
        password_hash = db.execute(
            select(UserAccount.password_hash).where(UserAccount.email == EMAILS["employee"])
        ).scalar_one()
        have = set(db.execute(select(UserAccount.employee_id)).scalars())
        emails = {eid: db.get(HrEmployee, eid).work_email for eid in ids}  # type: ignore[union-attr]
        for eid in ids:
            if eid in have:
                continue
            db.add(
                UserAccount(
                    email=emails[eid],
                    display_name=f"Colleague {eid}",
                    password_hash=password_hash,
                    role="employee",
                    employee_id=eid,
                    is_active=True,
                    created_at=ctx.clock.now(),
                )
            )
    out: dict[int, TestClient] = {}
    for eid in ids:
        c = ctx.new_client()
        r = c.post(
            "/api/v1/auth/login",
            json={"email": emails[eid], "password": PASSWORD},
        )
        assert r.status_code == 200, r.text
        out[eid] = c
    return out


def answer_360(
    ctx: Ctx, client: TestClient, cid: int, ratings: dict[str, int], comments: str | None
) -> object:
    pending = [r for r in client.get(f"{API}/feedback/requests/mine").json() if r["cycle_id"] == cid]
    assert len(pending) == 1, pending
    return ctx.post(
        client,
        f"{API}/feedback/requests/{pending[0]['id']}/respond",
        {"ratings": ratings, "comments": comments},
    )


def test_360_request_rules(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    assert ask(ctx, employee, cid, who.others[:2]).status_code == 422  # fewer than three
    assert ask(ctx, employee, cid, who.others[:9]).status_code == 422  # more than eight
    r = ask(ctx, employee, cid, [who.employee, *who.others[:2]])
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_is_subject"
    r = ask(ctx, employee, cid, [who.others[0], who.others[0], who.others[1]])
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_duplicate"
    r = ask(ctx, employee, cid, [999991, 999992, 999993])
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_unknown"
    ok = ask(ctx, employee, cid, who.others[:3])
    assert ok.status_code == 201 and ok.json() == {"created": 3}
    dup = ask(ctx, employee, cid, who.others[2:5])
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "already_requested"
    assert ask(ctx, employee, cid, who.others[3:9]).status_code == 422  # a ninth person in total


def test_360_request_needs_self_or_a_report(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    r = ask(ctx, employee, cid, who.others[:3], subject_employee_id=who.manager)
    assert r.status_code == 403 and denied(ctx, "feedback_subject_not_yours") == 1
    assert (
        ask(ctx, manager, cid, who.others[:3], subject_employee_id=who.employee).status_code == 201
    )
    assert ask(ctx, hr, cid, who.others[:3], subject_employee_id=who.employee).status_code == 403


def test_360_requests_only_in_open_phases(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    draft = new_cycle(ctx, hr, "draft")
    assert ask(ctx, employee, draft, who.others[:3]).status_code == 404
    closed = new_cycle(ctx, hr, "calibration")
    r = ask(ctx, employee, closed, who.others[:3])
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_phase"


def full_360(
    ctx: Ctx,
    hr: TestClient,
    employee: TestClient,
    who: SimpleNamespace,
    answer: int,
    asked: int = 6,
) -> tuple[int, list[TestClient]]:
    """Ayla asks ``asked`` colleagues (none of them her managers); ``answer`` of them reply."""
    cid = new_cycle(ctx, hr, "self_review")
    people = colleague_clients(ctx, who, asked)
    assert ask(ctx, employee, cid, list(people)).status_code == 201
    clients = list(people.values())
    for client in clients[:answer]:
        r = answer_360(ctx, client, cid, {"delivery": 4, "growth": 3}, "ZZZ-360-comment")
        assert r.status_code == 204, r.text  # type: ignore[attr-defined]
    return cid, clients


def summary_of(c: TestClient, cid: int, employee_id: int) -> object:
    return c.get(f"{API}/feedback/360/{cid}/{employee_id}")


def test_360_summary_suppressed_below_five(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid, _ = full_360(ctx, hr, employee, who, answer=4)
    advance(ctx, hr, cid, "calibration")
    for viewer in (hr, manager):
        s = viewer.get(f"{API}/feedback/360/{cid}/{who.employee}").json()
        assert s["suppressed"] is True and s["responses"] == 4 and s["minimum"] == 5
        assert s["averages"] == [] and s["comments"] == [] and s["overall_average"] is None


def test_360_summary_appears_at_five_once_feedback_closes(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid, _ = full_360(ctx, hr, employee, who, answer=5)
    advance(ctx, hr, cid, "calibration")
    s = manager.get(f"{API}/feedback/360/{cid}/{who.employee}").json()
    assert s["suppressed"] is False and s["responses"] == 5
    assert {a["key"]: a["average"] for a in s["averages"]} == {"delivery": 4.0, "growth": 3.0}
    assert s["comments"] == ["ZZZ-360-comment"] * 5


def test_360_summary_hidden_from_everyone_while_feedback_is_open(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    """No one, HR included, reads the summary while answers can still arrive."""
    cid, _ = full_360(ctx, hr, employee, who, answer=6)
    for phase in ("self_review", "manager_review"):
        advance(ctx, hr, cid, phase)
        for viewer in (manager, hr, ctx.as_role("hr_admin")):
            r = summary_of(viewer, cid, who.employee)
            assert r.status_code == 409, r.text  # type: ignore[attr-defined]
            body = r.json()  # type: ignore[attr-defined]
            assert body["error"]["code"] == "summary_hidden_until_closed"
            assert "Hidden until feedback closes" in body["error"]["message"]
            assert "ZZZ" not in r.text  # type: ignore[attr-defined]
    advance(ctx, hr, cid, "calibration")
    assert summary_of(hr, cid, who.employee).json()["responses"] == 6  # type: ignore[attr-defined]


def test_360_summary_is_frozen_once_feedback_closes(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    """After the close no answer can be added, so the summary cannot move by one answer."""
    cid, clients = full_360(ctx, hr, employee, who, answer=5)
    advance(ctx, hr, cid, "calibration")
    before = summary_of(manager, cid, who.employee).json()  # type: ignore[attr-defined]
    late = clients[5]
    assert [r for r in late.get(f"{API}/feedback/requests/mine").json() if r["cycle_id"] == cid] == []
    with ctx.db() as db:
        rid = next(
            r.id
            for r in db.execute(select(TaFeedbackRequest)).scalars()
            if r.cycle_id == cid and r.status == "requested"
        )
    r = ctx.post(late, f"{API}/feedback/requests/{rid}/respond", {"ratings": {"delivery": 1}})
    assert r.status_code == 409 and r.json()["error"]["code"] == "wrong_phase"
    assert ask(ctx, employee, cid, who.others[6:9]).status_code == 409  # no new askers either
    advance(ctx, hr, cid, "released")
    assert summary_of(manager, cid, who.employee).json() == before  # type: ignore[attr-defined]


def test_360_audit_attack_manager_and_colluder_cannot_isolate_an_answer(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    """The security audit's probe: the manager names themself and a friend as providers,
    both answer with known values, and the summary then gives away a third person's
    answer; reading it again after one more answer gives away the next one by difference.
    """
    cid = new_cycle(ctx, hr, "self_review")
    people = colleague_clients(ctx, who, 6)
    ids = list(people)
    # (a) the manager cannot answer a 360 about their own report
    r = ask(ctx, manager, cid, [who.manager, *ids[:3]], subject_employee_id=who.employee)
    assert r.status_code == 422 and r.json()["error"]["code"] == "respondent_not_allowed"
    assert ask(ctx, manager, cid, ids, subject_employee_id=who.employee).status_code == 201
    known = dict.fromkeys(cycle_keys(), 3)
    assert answer_360(ctx, people[ids[0]], cid, known, "colluder known").status_code == 204  # type: ignore[attr-defined]
    victim = {"delivery": 1, "collaboration": 5, "ownership": 2, "communication": 4, "growth": 1}
    for eid in ids[1:5]:
        r = answer_360(ctx, people[eid], cid, victim, f"VICTIM-{eid} secret opinion")
        assert r.status_code == 204  # type: ignore[attr-defined]
    # (b) the summary is not readable while answers can still come in
    r = summary_of(manager, cid, who.employee)
    assert r.status_code == 409 and "VICTIM" not in r.text  # type: ignore[attr-defined]
    late = answer_360(ctx, people[ids[5]], cid, known, "VICTIM-late")
    assert late.status_code == 204  # type: ignore[attr-defined]
    assert summary_of(manager, cid, who.employee).status_code == 409  # type: ignore[attr-defined]


def cycle_keys() -> list[str]:
    return ["delivery", "collaboration", "ownership", "communication", "growth"]


def test_360_respondents_exclude_the_requester_and_the_subjects_managers(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid = new_cycle(ctx, hr)
    fine = who.others[:3]
    for bad in who.chain:  # Mert, his manager, and so on to the top
        r = ask(ctx, employee, cid, [bad, *fine])
        assert r.status_code == 422 and r.json()["error"]["code"] == "respondent_not_allowed"
        r = ask(ctx, manager, cid, [bad, *fine], subject_employee_id=who.employee)
        assert r.status_code == 422 and r.json()["error"]["code"] == "respondent_not_allowed"
    r = ask(ctx, employee, cid, [who.employee, *fine])
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_is_subject"
    assert ask(ctx, manager, cid, fine, subject_employee_id=who.employee).status_code == 201


def test_360_summary_access(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    cid, _ = full_360(ctx, hr, employee, who, answer=5)
    advance(ctx, hr, cid, "calibration")
    r = employee.get(f"{API}/feedback/360/{cid}/{who.employee}")
    assert r.status_code == 403 and denied(ctx, "summary_not_released") == 1  # not before release
    other = ctx.as_role("hr_admin")
    assert other.get(f"{API}/feedback/360/{cid}/{who.employee}").status_code == 200  # HR
    assert employee.get(f"{API}/feedback/360/{cid}/{who.manager}").status_code == 403
    advance(ctx, hr, cid, "released")
    assert employee.get(f"{API}/feedback/360/{cid}/{who.employee}").json()["suppressed"] is False


def test_provider_responds_once(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid, clients = full_360(ctx, hr, employee, who, answer=0)
    first = clients[0]

    def mine(c: TestClient) -> list[dict]:  # seeded requests to the same people are ignored
        return [r for r in c.get(f"{API}/feedback/requests/mine").json() if r["cycle_id"] == cid]

    rid = mine(first)[0]["id"]
    body = {"ratings": {"delivery": 5}, "comments": None}
    assert ctx.post(first, f"{API}/feedback/requests/{rid}/respond", body).status_code == 204
    again = ctx.post(first, f"{API}/feedback/requests/{rid}/respond", body)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_answered"
    assert mine(first) == []
    # someone else cannot answer for the provider
    other_rid = mine(clients[1])[0]["id"]
    r = ctx.post(first, f"{API}/feedback/requests/{other_rid}/respond", body)
    assert r.status_code == 403 and denied(ctx, "not_provider") == 1
    assert ctx.post(first, f"{API}/feedback/requests/999999/respond", body).status_code == 404


def test_360_answer_validation(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    _, clients = full_360(ctx, hr, employee, who, answer=0)
    rid = clients[0].get(f"{API}/feedback/requests/mine").json()[0]["id"]
    for body in (
        {"ratings": {}},
        {"ratings": {"delivery": 9}},
        {"ratings": {"x": 3}},
        {"ratings": {"delivery": 3}, "comments": "x" * 1001},
    ):
        assert (
            ctx.post(clients[0], f"{API}/feedback/requests/{rid}/respond", body).status_code == 422
        )


def test_360_response_has_no_provider_column(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    from sqlalchemy import inspect

    cid, _ = full_360(ctx, hr, employee, who, answer=3)
    with ctx.db() as db:
        columns = {c["name"] for c in inspect(db.get_bind()).get_columns("ta_feedback_response")}
        fks = inspect(db.get_bind()).get_foreign_keys("ta_feedback_response")
        rows = list(
            db.execute(
                select(TaFeedbackResponse).where(TaFeedbackResponse.cycle_id == cid)
            ).scalars()
        )
    assert columns == {
        "id",
        "cycle_id",
        "subject_employee_id",
        "ratings",
        "comments",
        "submitted_on",
    }
    assert [f["referred_table"] for f in fks] == ["ta_review_cycle"]  # no link to the request table
    assert len(rows) == 3
    assert not any(w in c for c in columns for w in ("provider", "user", "author", "respondent"))
    for row in rows:
        assert (
            len(row.id) == 36 and row.id.count("-") == 4
        )  # random UUID, not an id from the request
        assert row.subject_employee_id == who.employee


def test_360_audit_and_outbox_do_not_link_answers_to_subjects(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid, _ = full_360(ctx, hr, employee, who, answer=3)
    with ctx.db() as db:
        audit = [
            r
            for r in db.execute(select(AuditEventRow)).scalars()
            if r.event_type == "feedback.submitted"
        ]
        outbox = [
            e
            for e in db.execute(select(NtfOutboxEvent)).scalars()
            if e.event_type.startswith("feedback.")
        ]
    assert len(audit) == 3
    for r in audit:
        assert r.target == f"cycle:{cid}" and r.details == {}
        assert str(who.employee) not in (r.target or "")
    dump = str([e.payload for e in outbox])
    assert "ZZZ-360-comment" not in dump
    assert all(e.event_type == "feedback.requested" for e in outbox)


def test_requester_sees_who_was_asked_and_only_a_thresholded_count(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    cid, _ = full_360(ctx, hr, employee, who, answer=4)
    sent = employee.get(f"{API}/feedback/requests/sent").json()
    row = next(s for s in sent if s["cycle_id"] == cid)
    assert row["requested"] == 6 and len(row["provider_names"]) == 6
    assert row["answered"] is None  # four answers are below the minimum, so no count
    cid2, _ = full_360(ctx, hr, employee, who, answer=5)
    row2 = next(
        s for s in employee.get(f"{API}/feedback/requests/sent").json() if s["cycle_id"] == cid2
    )
    assert row2["answered"] == 5


# --- Continuous notes -----------------------------------------------------------------


def note(ctx: Ctx, c: TestClient, to: int, text: str = "Nice work", **kw: object) -> object:
    return ctx.post(c, f"{API}/feedback/notes", {"to_employee_id": to, "text": text, **kw})


def texts(c: TestClient, box: str) -> list[str]:
    r = c.get(f"{API}/feedback/notes", params={"box": box, "limit": 100})
    assert r.status_code == 200, r.text
    return [n["text"] for n in r.json()["items"]]


def test_private_note_visible_to_receiver_and_manager_only(
    ctx: Ctx, hr: TestClient, employee: TestClient, manager: TestClient, who: SimpleNamespace
) -> None:
    secret = "Private words from Selin"
    r = note(ctx, hr, who.employee, secret)
    assert r.status_code == 201 and r.json()["visibility"] == "private"
    assert secret in texts(employee, "received")  # the receiver
    assert secret in texts(manager, "team")  # the receiver's manager
    assert secret in texts(hr, "sent")  # the author
    stranger = ctx.as_role("hr_admin")
    for box in ("received", "sent", "team", "shared"):
        assert secret not in texts(stranger, box), box
    # not in the manager's own inbox or the shared wall, and not on the author's received list
    for viewer, box in (
        (manager, "received"),
        (manager, "shared"),
        (employee, "shared"),
        (hr, "received"),
    ):
        assert secret not in texts(viewer, box), box


def test_shared_recognition_is_visible_to_everyone(
    ctx: Ctx, hr: TestClient, employee: TestClient, who: SimpleNamespace
) -> None:
    note(ctx, hr, who.employee, "Great release work", visibility="shared", kind="recognition")
    stranger = ctx.as_role("hr_admin")
    items = stranger.get(f"{API}/feedback/notes", params={"box": "shared", "limit": 100}).json()[
        "items"
    ]
    mine = [n for n in items if n["text"] == "Great release work"]
    assert len(mine) == 1 and mine[0]["kind"] == "recognition"


def test_note_validation(ctx: Ctx, employee: TestClient, who: SimpleNamespace) -> None:
    assert note(ctx, employee, who.manager, "x" * 1001).status_code == 422
    assert note(ctx, employee, who.manager, "   ").status_code == 422
    r = note(ctx, employee, who.employee)
    assert r.status_code == 422 and r.json()["error"]["code"] == "note_self"
    assert note(ctx, employee, 999999).status_code == 404
    assert note(ctx, employee, who.manager, visibility="loud").status_code == 422
    assert note(ctx, employee, who.manager, "x" * 1000).status_code == 201


def test_note_is_audited_without_its_text_and_notifies_without_it(
    ctx: Ctx, employee: TestClient, who: SimpleNamespace
) -> None:
    note(ctx, employee, who.manager, "ZZZ-private-note-text")
    with ctx.db() as db:
        audit = [
            r
            for r in db.execute(select(AuditEventRow)).scalars()
            if r.event_type == "feedback.note_created"
        ]
        outbox = [
            e
            for e in db.execute(select(NtfOutboxEvent)).scalars()
            if e.event_type == "feedback.note_created"
        ]
    assert len(audit) == 1 and "ZZZ" not in str(audit[0].details) + str(audit[0].target)
    assert len(outbox) == 1 and "ZZZ" not in str(outbox[0].payload)


def test_notes_are_paged(ctx: Ctx, employee: TestClient, who: SimpleNamespace) -> None:
    before = employee.get(f"{API}/feedback/notes", params={"box": "sent"}).json()["total"]
    for i in range(3):
        note(ctx, employee, who.manager, f"note {i}")
    page = employee.get(f"{API}/feedback/notes", params={"box": "sent", "limit": 2}).json()
    assert page["total"] == before + 3 and len(page["items"]) == 2
    assert [n["text"] for n in page["items"]] == ["note 2", "note 1"]  # newest first
    rest = employee.get(
        f"{API}/feedback/notes", params={"box": "sent", "limit": 2, "offset": 2}
    ).json()
    assert rest["items"][0]["text"] == "note 0"


# --- Write routes need the CSRF header ------------------------------------------------


def test_writes_need_csrf(ctx: Ctx, hr: TestClient) -> None:
    r = hr.post(
        f"{API}/cycles",
        json={
            "name": "No token",
            "period_start": "2026-01-01",
            "period_end": "2026-06-30",
            "self_due": "2026-06-01",
            "manager_due": "2026-06-30",
        },
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_cycle_status_notifies_the_workforce(ctx: Ctx, hr: TestClient) -> None:
    cid = new_cycle(ctx, hr, "self_review")
    with ctx.db() as db:
        kinds = [e.event_type for e in db.execute(select(NtfOutboxEvent)).scalars()]
    assert "performance.cycle_opened" in kinds and "performance.review_due" in kinds
    assert cid > 0
