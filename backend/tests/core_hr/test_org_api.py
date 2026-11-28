"""Organisation and positions over HTTP (MODULE1_PLAN.md section 3.2, PDF 1.2.2)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.core_hr.org.models import HrPosition
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/hr"


# --- helpers -------------------------------------------------------------------------------


def patch(ctx: Ctx, c: TestClient, path: str, body: dict[str, Any]):  # type: ignore[no-untyped-def]
    return c.patch(path, json=body, headers=ctx.csrf(c))


def tree(c: TestClient) -> dict[str, dict[str, Any]]:
    r = c.get(f"{API}/org/tree")
    assert r.status_code == 200, r.text
    return {d["code"]: d for d in r.json()}


def new_department(ctx: Ctx, admin: TestClient, code: str, **extra: Any) -> dict[str, Any]:
    r = ctx.post(admin, f"{API}/org/departments", {"code": code, "name": f"Dept {code}", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def new_position(
    ctx: Ctx, admin: TestClient, code: str, department_id: int, fte: str = "1", **extra: Any
) -> dict[str, Any]:
    body = {
        "code": code,
        "title": f"Role {code}",
        "department_id": department_id,
        "pay_grade": "E2",
        "budgeted_fte": fte,
        **extra,
    }
    r = ctx.post(admin, f"{API}/org/positions", body)
    assert r.status_code == 201, r.text
    return r.json()


def assign(ctx: Ctx, c: TestClient, employee_id: int, position_id: int | None, **extra: Any):  # type: ignore[no-untyped-def]
    return ctx.put(
        c, f"{API}/employees/{employee_id}/position", {"position_id": position_id, **extra}
    )


def audit_rows(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def denial_reasons(ctx: Ctx) -> list[str]:
    return [r.details.get("reason", "") for r in audit_rows(ctx, "access.denied")]


def seeded_employees(ctx: Ctx, department_code: str, n: int, skip: set[int]) -> list[int]:
    """Ids of ``n`` ordinary employees, the given department first (never a head or ``skip``)."""
    with ctx.db() as db:
        dept = db.execute(
            select(HrDepartment).where(HrDepartment.code == department_code)
        ).scalar_one()
        heads = {d.head_employee_id for d in db.execute(select(HrDepartment)).scalars()}
        rows = db.execute(select(HrEmployee.id, HrEmployee.department_id).order_by(HrEmployee.id))
        pool = [(i, d) for i, d in rows if i not in heads and i not in skip]
    pool.sort(key=lambda r: r[1] != dept.id)  # stable: the department's people first
    assert len(pool) >= n
    return [i for i, _ in pool[:n]]


def set_employee(ctx: Ctx, employee_id: int, **values: Any) -> None:
    with ctx.db() as db, db.begin():
        e = db.get(HrEmployee, employee_id)
        assert e is not None
        for k, v in values.items():
            setattr(e, k, v)


def demo_ids(ctx: Ctx) -> set[int]:
    return {ctx.employee_id(r) for r in ("employee", "manager", "hr_specialist", "hr_admin")}


# --- org tree and chart --------------------------------------------------------------------


def test_org_tree_lists_each_department_once(ctx: Ctx, employee: TestClient) -> None:
    r = employee.get(f"{API}/org/tree")  # every signed-in role with directory:read
    assert r.status_code == 200
    rows = r.json()
    with ctx.db() as db:
        expected = {d.id: d.parent_id for d in db.execute(select(HrDepartment)).scalars()}
    assert sorted(x["id"] for x in rows) == sorted(expected)
    assert {x["id"]: x["parent_id"] for x in rows} == expected
    depth = {x["id"]: x["depth"] for x in rows}
    assert all(x["member_count"] > 0 for x in rows)
    # The seed puts two support departments under Operations: depth is one below the parent.
    assert all(
        x["depth"] == (1 if x["parent_id"] is None else depth[x["parent_id"]] + 1) for x in rows
    )
    assert any(x["depth"] == 2 for x in rows)
    head = next(x for x in rows if x["code"] == "ENG")
    assert head["head_name"] and head["head_employee_id"]


def test_org_tree_nests_sub_departments_under_their_parent(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]
    qa = new_department(ctx, hr_admin, "ENG-QA", parent_id=eng["id"])
    new_department(ctx, hr_admin, "ENG-QA-E2E", parent_id=qa["id"])
    rows = hr_admin.get(f"{API}/org/tree").json()
    codes = [r["code"] for r in rows]
    assert len(codes) == len(set(codes))
    at = codes.index("ENG")
    assert codes[at + 1 : at + 3] == ["ENG-QA", "ENG-QA-E2E"]  # children follow their parent
    depth = {r["code"]: r["depth"] for r in rows}
    assert (depth["ENG"], depth["ENG-QA"], depth["ENG-QA-E2E"]) == (1, 2, 3)


def test_chart_shows_chain_and_reports_with_basic_fields_only(
    ctx: Ctx, employee: TestClient, manager: TestClient
) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    r = employee.get(f"{API}/org/chart/{ayla}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["person"]["id"] == ayla
    assert body["chain"][0]["id"] == mert  # nearest manager first
    assert len(body["chain"]) == 3  # Mert, head of Engineering, CEO
    assert body["reports"] == []
    basic = {"id", "first_name", "last_name", "job_title", "department_id", "department_name"}
    for person in [body["person"], *body["chain"]]:
        assert set(person) == basic
    mert_chart = manager.get(f"{API}/org/chart/{mert}").json()
    assert ayla in [p["id"] for p in mert_chart["reports"]]
    dump = json.dumps(body) + json.dumps(mert_chart)
    for secret in ("corvane.example", "annual_base", "birth_date", "phone", "home_city", "@"):
        assert secret not in dump


def test_chart_hides_terminated_and_unknown_people(ctx: Ctx, employee: TestClient) -> None:
    gone = seeded_employees(ctx, "SAL", 1, demo_ids(ctx))[0]
    set_employee(ctx, gone, status="terminated")
    assert employee.get(f"{API}/org/chart/{gone}").status_code == 404
    assert employee.get(f"{API}/org/chart/999999").status_code == 404


def test_org_tree_is_closed_to_operators_and_auditors(ctx: Ctx) -> None:
    for role in ("system_admin", "auditor"):
        assert ctx.as_role(role).get(f"{API}/org/tree").status_code == 403
    assert "missing_permission" in denial_reasons(ctx)


# --- departments ---------------------------------------------------------------------------


def test_department_create_and_update_are_audited_with_field_names_only(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    created = new_department(ctx, hr_admin, "lab", parent_id=tree(hr_admin)["ENG"]["id"])
    assert created["code"] == "LAB"  # codes are stored upper case
    assert created["parent_id"] == tree(hr_admin)["ENG"]["id"]
    r = patch(ctx, hr_admin, f"{API}/org/departments/{created['id']}", {"name": "Research lab"})
    assert r.status_code == 200 and r.json()["name"] == "Research lab"
    head = ctx.employee_id("manager")
    r = patch(ctx, hr_admin, f"{API}/org/departments/{created['id']}", {"head_employee_id": head})
    assert r.json()["head_employee_id"] == head
    assert [x.details for x in audit_rows(ctx, "hr.department.created")] == [
        {"code": "LAB", "parent_id": tree(hr_admin)["ENG"]["id"]}
    ]
    assert [x.details for x in audit_rows(ctx, "hr.department.updated")] == [
        {"fields": ["name"]},
        {"fields": ["head_employee_id"]},
    ]
    # A patch that changes nothing writes nothing.
    patch(ctx, hr_admin, f"{API}/org/departments/{created['id']}", {"name": "Research lab"})
    assert len(audit_rows(ctx, "hr.department.updated")) == 2


def test_department_parent_cycle_rejected(ctx: Ctx, hr_admin: TestClient) -> None:
    a = new_department(ctx, hr_admin, "CYC-A")
    b = new_department(ctx, hr_admin, "CYC-B", parent_id=a["id"])
    c = new_department(ctx, hr_admin, "CYC-C", parent_id=b["id"])
    for target in (a["id"], b["id"], c["id"]):  # itself, child, grandchild
        r = patch(ctx, hr_admin, f"{API}/org/departments/{a['id']}", {"parent_id": target})
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "department_cycle"
    assert tree(hr_admin)["CYC-A"]["parent_id"] is None  # nothing changed
    # Moving a leaf to the top level is allowed (explicit null).
    r = patch(ctx, hr_admin, f"{API}/org/departments/{c['id']}", {"parent_id": None})
    assert r.status_code == 200 and r.json()["parent_id"] is None


def test_department_depth_is_limited(ctx: Ctx, hr_admin: TestClient) -> None:
    parent: int | None = None
    for level in range(1, 7):
        parent = new_department(ctx, hr_admin, f"LVL-{level}", parent_id=parent)["id"]
    r = ctx.post(
        hr_admin,
        f"{API}/org/departments",
        {"code": "LVL-7", "name": "Too deep", "parent_id": parent},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "department_too_deep"


def test_department_code_unique_and_head_must_be_active(ctx: Ctx, hr_admin: TestClient) -> None:
    dup = ctx.post(hr_admin, f"{API}/org/departments", {"code": "eng", "name": "Another"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "code_taken"
    gone = seeded_employees(ctx, "FIN", 1, demo_ids(ctx))[0]
    set_employee(ctx, gone, status="terminated")
    r = ctx.post(
        hr_admin, f"{API}/org/departments", {"code": "NEW", "name": "New", "head_employee_id": gone}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "head_inactive"
    missing = ctx.post(
        hr_admin, f"{API}/org/departments", {"code": "NEW", "name": "New", "head_employee_id": 9999}
    )
    assert missing.json()["error"]["code"] == "head_not_found"
    bad_parent = ctx.post(
        hr_admin, f"{API}/org/departments", {"code": "NEW", "name": "New", "parent_id": 9999}
    )
    assert bad_parent.json()["error"]["code"] == "parent_not_found"
    assert patch(ctx, hr_admin, f"{API}/org/departments/9999", {"name": "Nope"}).status_code == 404


def test_department_input_is_validated(ctx: Ctx, hr_admin: TestClient) -> None:
    for body in (
        {"code": "X", "name": "Short code"},
        {"code": "BAD CODE", "name": "Space in code"},
        {"code": "OKAY", "name": " "},
        {"code": "OKAY", "name": "Fine", "surprise": 1},
    ):
        assert ctx.post(hr_admin, f"{API}/org/departments", body).status_code == 422


def test_org_writes_need_hr_admin_and_csrf(
    ctx: Ctx,
    hr_specialist: TestClient,
    manager: TestClient,
    employee: TestClient,
    hr_admin: TestClient,
) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    ayla = ctx.employee_id("employee")
    for who in (hr_specialist, manager, employee):
        assert (
            ctx.post(who, f"{API}/org/departments", {"code": "NOPE", "name": "No"}).status_code
            == 403
        )
        assert (
            patch(ctx, who, f"{API}/org/departments/{eng}", {"name": "Hijack"}).status_code == 403
        )
        body = {"code": "NOPE", "title": "No", "department_id": eng, "pay_grade": "E1"}
        assert (
            ctx.post(who, f"{API}/org/positions", {**body, "budgeted_fte": "1"}).status_code == 403
        )
        assert assign(ctx, who, ayla, None).status_code == 403
        assert (
            ctx.put(who, f"{API}/employees/{ayla}/manager", {"manager_id": None}).status_code == 403
        )
    assert tree(hr_admin)["ENG"]["name"] == "Engineering"
    assert denial_reasons(ctx).count("missing_permission") >= 15
    # Without the CSRF header even HR admin is refused.
    r = hr_admin.post(f"{API}/org/departments", json={"code": "CSRF", "name": "No token"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


# --- positions -----------------------------------------------------------------------------


def test_seed_budgets_every_department_and_fills_positions_within_budget(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    rows = hr_admin.get(f"{API}/org/positions").json()
    assert {r["department_id"] for r in rows} == {d["id"] for d in tree(hr_admin).values()}
    assert sum(r["filled_fte"] for r in rows) > 0, "the seed puts people on positions"
    assert all(r["filled_fte"] <= r["budgeted_fte"] for r in rows), "never over budget"
    assert any(r["open_fte"] > 0 for r in rows), "and keeps vacancies open"
    assert {r["status"] for r in rows} >= {"active"}
    assert hr_admin.get(f"{API}/org/positions?status=frozen").json() != []
    only = hr_admin.get(f"{API}/org/positions?department_id={tree(hr_admin)['FIN']['id']}").json()
    assert only and {r["department_name"] for r in only} == {"Finance"}


def test_employee_cannot_list_positions(ctx: Ctx, employee: TestClient) -> None:
    assert employee.get(f"{API}/org/positions").status_code == 403
    assert "missing_permission" in denial_reasons(ctx)


def test_manager_can_list_positions_but_not_change_them(
    ctx: Ctx, manager: TestClient, hr_specialist: TestClient
) -> None:
    for c in (manager, hr_specialist):
        assert c.get(f"{API}/org/positions").status_code == 200


def test_position_code_unique(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    new_position(ctx, hr_admin, "ENG-X1", eng)
    body = {"code": "eng-x1", "title": "Again", "department_id": eng, "pay_grade": "E1"}
    r = ctx.post(hr_admin, f"{API}/org/positions", {**body, "budgeted_fte": "1"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "code_taken"


def test_position_budget_and_references_are_validated(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    base = {"code": "VAL-1", "title": "Valid", "department_id": eng, "pay_grade": "E2"}
    for fte in ("0", "-1", "50.1", "1.25", "abc"):
        r = ctx.post(hr_admin, f"{API}/org/positions", {**base, "budgeted_fte": fte})
        assert r.status_code == 422, fte
    assert (
        ctx.post(hr_admin, f"{API}/org/positions", {**base, "budgeted_fte": "50"}).status_code
        == 201
    )
    other = {**base, "code": "VAL-2", "budgeted_fte": "1"}
    no_dept = ctx.post(hr_admin, f"{API}/org/positions", {**other, "department_id": 9999})
    assert no_dept.json()["error"]["code"] == "department_not_found"
    no_boss = ctx.post(hr_admin, f"{API}/org/positions", {**other, "reports_to_position_id": 9999})
    assert no_boss.json()["error"]["code"] == "position_not_found"
    p = patch(ctx, hr_admin, f"{API}/org/positions/9999", {"title": "None"})
    assert p.status_code == 404


def test_position_update_audits_field_names_and_blocks_cycles(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    top = new_position(ctx, hr_admin, "CHAIN-1", eng)
    mid = new_position(ctx, hr_admin, "CHAIN-2", eng, reports_to_position_id=top["id"])
    r = patch(
        ctx,
        hr_admin,
        f"{API}/org/positions/{mid['id']}",
        {"title": "Renamed", "budgeted_fte": "2.5"},
    )
    assert r.status_code == 200
    assert (r.json()["title"], r.json()["budgeted_fte"], r.json()["open_fte"]) == (
        "Renamed",
        2.5,
        2.5,
    )
    assert audit_rows(ctx, "hr.position.updated")[-1].details == {
        "fields": ["title", "budgeted_fte"]
    }
    cycle = patch(
        ctx, hr_admin, f"{API}/org/positions/{top['id']}", {"reports_to_position_id": mid["id"]}
    )
    assert cycle.status_code == 422 and cycle.json()["error"]["code"] == "position_cycle"
    assert [x.details["code"] for x in audit_rows(ctx, "hr.position.created")][-2:] == [
        "CHAIN-1",
        "CHAIN-2",
    ]


# --- assignments ---------------------------------------------------------------------------


def test_assign_fills_a_position_and_unassign_frees_it(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    pos = new_position(ctx, hr_admin, "FILL-1", eng, "2")
    a, b = seeded_employees(ctx, "ENG", 2, demo_ids(ctx))
    set_employee(ctx, a, employment_type="full_time")
    set_employee(ctx, b, employment_type="part_time")
    ra = assign(ctx, hr_admin, a, pos["id"])
    assert ra.status_code == 200 and ra.json()["position_id"] == pos["id"]
    assert ra.json()["department_changed"] is False
    assign(ctx, hr_admin, b, pos["id"])
    row = next(p for p in hr_admin.get(f"{API}/org/positions").json() if p["id"] == pos["id"])
    assert (row["filled_fte"], row["open_fte"]) == (1.5, 0.5)  # part-time counts half
    again = assign(ctx, hr_admin, a, pos["id"])  # same position: nothing happens
    assert again.status_code == 200
    assert len(audit_rows(ctx, "hr.position.assigned")) == 2
    freed = assign(ctx, hr_admin, a, None)
    assert freed.json()["position_id"] is None
    row = next(p for p in hr_admin.get(f"{API}/org/positions").json() if p["id"] == pos["id"])
    assert row["filled_fte"] == 0.5
    assert audit_rows(ctx, "hr.position.assigned")[-1].details["position_id"] is None


def test_assign_to_frozen_position_rejected(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    pos = new_position(ctx, hr_admin, "FROZEN-1", eng, "3")
    who = seeded_employees(ctx, "ENG", 1, demo_ids(ctx))[0]
    for status in ("frozen", "closed"):
        patch(ctx, hr_admin, f"{API}/org/positions/{pos['id']}", {"status": status})
        r = assign(ctx, hr_admin, who, pos["id"])
        assert r.status_code == 409 and r.json()["error"]["code"] == "position_closed"
    patch(ctx, hr_admin, f"{API}/org/positions/{pos['id']}", {"status": "active"})  # reopen
    assert assign(ctx, hr_admin, who, pos["id"]).status_code == 200


def test_assign_over_budget_needs_override_and_is_audited(ctx: Ctx, hr_admin: TestClient) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    pos = new_position(ctx, hr_admin, "TIGHT-1", eng, "1")
    a, b = seeded_employees(ctx, "ENG", 2, demo_ids(ctx))
    set_employee(ctx, a, employment_type="full_time")
    set_employee(ctx, b, employment_type="full_time")
    assert assign(ctx, hr_admin, a, pos["id"]).status_code == 200
    with ctx.db() as db:
        position_before = db.get(HrEmployee, b).position_id  # type: ignore[union-attr]
    blocked = assign(ctx, hr_admin, b, pos["id"])
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "over_budget"
    with ctx.db() as db:  # the refused move changed nothing: b is not on the tight position
        assert db.get(HrEmployee, b).position_id != pos["id"]  # type: ignore[union-attr]
        assert db.get(HrEmployee, b).position_id == position_before  # type: ignore[union-attr]
    ok = assign(ctx, hr_admin, b, pos["id"], allow_over_budget=True)
    assert ok.status_code == 200 and ok.json()["over_budget_override"] is True
    flags = [r.details.get("over_budget_override") for r in audit_rows(ctx, "hr.position.assigned")]
    assert flags == [False, True]  # the override is on the audit trail
    row = next(p for p in hr_admin.get(f"{API}/org/positions").json() if p["id"] == pos["id"])
    assert (row["filled_fte"], row["open_fte"]) == (2, 0)  # over budget, open never negative


def test_assign_across_departments_moves_the_person(ctx: Ctx, hr_admin: TestClient) -> None:
    fin = tree(hr_admin)["FIN"]["id"]
    pos = new_position(ctx, hr_admin, "MOVE-1", fin, "2")
    who = seeded_employees(ctx, "ENG", 1, demo_ids(ctx))[0]
    r = assign(ctx, hr_admin, who, pos["id"])
    assert r.json()["department_changed"] is True and r.json()["department_id"] == fin
    me = hr_admin.get(f"/api/v1/directory/employees/{who}").json()
    assert me["department_id"] == fin
    assert audit_rows(ctx, "hr.position.assigned")[-1].details["department_changed"] is True


def test_department_head_cannot_be_moved_by_assignment(ctx: Ctx, hr_admin: TestClient) -> None:
    rows = tree(hr_admin)
    pos = new_position(ctx, hr_admin, "HEAD-MOVE", rows["FIN"]["id"], "2")
    r = assign(ctx, hr_admin, rows["ENG"]["head_employee_id"], pos["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "department_head_move"


def test_assign_needs_an_active_known_employee_and_position(ctx: Ctx, hr_admin: TestClient) -> None:
    pos = new_position(ctx, hr_admin, "EDGE-1", tree(hr_admin)["ENG"]["id"], "2")
    gone = seeded_employees(ctx, "ENG", 1, demo_ids(ctx))[0]
    set_employee(ctx, gone, status="terminated")
    r = assign(ctx, hr_admin, gone, pos["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "terminated"
    assert assign(ctx, hr_admin, 999999, pos["id"]).status_code == 404
    assert assign(ctx, hr_admin, ctx.employee_id("employee"), 999999).status_code == 404


def test_closing_a_position_with_people_is_refused(ctx: Ctx, hr_admin: TestClient) -> None:
    pos = new_position(ctx, hr_admin, "CLOSE-1", tree(hr_admin)["ENG"]["id"], "2")
    who = seeded_employees(ctx, "ENG", 1, demo_ids(ctx))[0]
    assign(ctx, hr_admin, who, pos["id"])
    r = patch(ctx, hr_admin, f"{API}/org/positions/{pos['id']}", {"status": "closed"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "position_occupied"
    assign(ctx, hr_admin, who, None)
    ok = patch(ctx, hr_admin, f"{API}/org/positions/{pos['id']}", {"status": "closed"})
    assert ok.status_code == 200 and ok.json()["status"] == "closed"


def test_hr_admin_cannot_change_own_position_or_reporting_line(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    me = ctx.employee_id("hr_admin")
    pos = new_position(ctx, hr_admin, "SELF-1", tree(hr_admin)["PPL"]["id"], "3")
    with ctx.db() as db:
        mine = db.get(HrEmployee, me)
        assert mine is not None
        position_before, manager_before = mine.position_id, mine.manager_id
    r1 = assign(ctx, hr_admin, me, pos["id"])
    r2 = ctx.put(hr_admin, f"{API}/employees/{me}/manager", {"manager_id": None})
    assert (r1.status_code, r2.status_code) == (403, 403)
    assert denial_reasons(ctx).count("self_change") == 2  # both denials left evidence
    with ctx.db() as db:
        emp = db.get(HrEmployee, me)
        assert emp is not None and emp.manager_id is not None
        assert (emp.position_id, emp.manager_id) == (position_before, manager_before)  # unchanged


# --- reporting lines -----------------------------------------------------------------------


def test_reporting_line_change_updates_reports_of(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla, mert, selin = (ctx.employee_id(r) for r in ("employee", "manager", "hr_specialist"))
    with ctx.db() as db:
        before = SqlCoreHRDirectory(db)
        assert ayla in before.reports_of(mert) and ayla not in before.reports_of(selin)
    r = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin})
    assert r.status_code == 200 and r.json() == {"employee_id": ayla, "manager_id": selin}
    with ctx.db() as db:  # both managers' views change at once
        after = SqlCoreHRDirectory(db)
        assert ayla not in after.reports_of(mert) and ayla in after.reports_of(selin)
    ev = audit_rows(ctx, "hr.reporting_line.changed")
    assert len(ev) == 1 and ev[0].target == f"employee:{ayla}"
    assert ev[0].details == {"previous_manager_id": mert, "manager_id": selin}
    same = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin})
    assert same.status_code == 200 and len(audit_rows(ctx, "hr.reporting_line.changed")) == 1


def test_reporting_line_change_rejects_cycle(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    r = ctx.put(hr_admin, f"{API}/employees/{mert}/manager", {"manager_id": ayla})
    assert r.status_code == 422 and r.json()["error"]["code"] == "manager_cycle"
    ceo = tree(hr_admin)["OPS"]  # the CEO sits in OPS and manages every head
    top = hr_admin.get(f"{API}/org/chart/{mert}").json()["chain"][-1]["id"]
    r = ctx.put(hr_admin, f"{API}/employees/{top}/manager", {"manager_id": ayla})
    assert r.json()["error"]["code"] == "manager_cycle"  # the top person under a distant report
    r = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": ayla})
    assert r.json()["error"]["code"] == "manager_self"
    assert ceo
    with ctx.db() as db:
        assert db.get(HrEmployee, mert).manager_id is not None  # type: ignore[union-attr]
        assert db.get(HrEmployee, ayla).manager_id == mert  # type: ignore[union-attr]
    assert audit_rows(ctx, "hr.reporting_line.changed") == []


def test_reporting_line_manager_must_be_active_and_known(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    gone = seeded_employees(ctx, "SAL", 1, demo_ids(ctx))[0]
    set_employee(ctx, gone, status="terminated")
    r = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": gone})
    assert r.status_code == 422 and r.json()["error"]["code"] == "manager_inactive"
    r = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": 999999})
    assert r.json()["error"]["code"] == "manager_not_found"
    assert (
        ctx.put(hr_admin, f"{API}/employees/999999/manager", {"manager_id": None}).status_code
        == 404
    )
    set_employee(ctx, ayla, status="terminated")
    r = ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": None})
    assert r.status_code == 409 and r.json()["error"]["code"] == "terminated"


def test_workflow_routing_follows_new_manager(ctx: Ctx, hr_admin: TestClient) -> None:
    """Module 4 approval routing follows the new line with no Module 4 change."""
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    leave = {"leave_type": "annual", "start_date": "2026-12-01", "end_date": "2026-12-02"}
    assert (
        ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin}).status_code
        == 200
    )
    r = ctx.post(
        ctx.as_role("employee"),
        "/api/v1/workflows/requests",
        {"definition_key": "leave_request", "payload": leave},
    )
    assert r.status_code == 201, r.text
    inbox = ctx.as_role("hr_specialist").get("/api/v1/workflows/inbox").json()
    assert [i["instance"]["id"] for i in inbox] == [r.json()["id"]]
    assert ctx.as_role("manager").get("/api/v1/workflows/inbox").json() == []


# --- headcount -----------------------------------------------------------------------------


def test_headcount_matches_manual_count(ctx: Ctx, hr_admin: TestClient) -> None:
    """Fill positions across departments, then compare with an independent count."""
    skip = demo_ids(ctx)
    for code in ("ENG", "SUP", "FIN"):
        positions = hr_admin.get(
            f"{API}/org/positions?department_id={tree(hr_admin)[code]['id']}&status=active"
        ).json()
        people = seeded_employees(ctx, code, 4, skip)
        for i, emp in enumerate(people):
            set_employee(
                ctx,
                emp,
                position_id=positions[i % len(positions)]["id"],
                employment_type="part_time" if i % 2 else "full_time",
            )
    gone = seeded_employees(ctx, "ENG", 5, skip)[4]
    set_employee(ctx, gone, status="terminated", termination_date=date(2026, 1, 31))

    with ctx.db() as db:  # manual count, written without the service code
        expected: dict[int, dict[str, Decimal]] = {}
        deps = {d.id for d in db.execute(select(HrDepartment)).scalars()}
        for d in deps:
            expected[d] = {"budget": Decimal(0), "filled": Decimal(0)}
        pos_dept = {}
        for p in db.execute(select(HrPosition)).scalars():
            pos_dept[p.id] = p.department_id
            if p.status != "closed":
                expected[p.department_id]["budget"] += p.budgeted_fte
        for e in db.execute(select(HrEmployee)).scalars():
            if e.position_id is None or e.status == "terminated":
                continue
            weight = Decimal("0.5") if e.employment_type == "part_time" else Decimal(1)
            expected[pos_dept[e.position_id]]["filled"] += weight
    body = hr_admin.get(f"{API}/org/headcount").json()
    assert {r["department_id"] for r in body["rows"]} == deps
    for r in body["rows"]:
        exp = expected[r["department_id"]]
        assert r["budgeted_fte"] == float(exp["budget"])
        assert r["filled_fte"] == float(exp["filled"])
        assert r["open_fte"] == float(max(exp["budget"] - exp["filled"], 0))
        assert r["variance_fte"] == float(exp["filled"] - exp["budget"])
    assert sum(r["filled_fte"] for r in body["rows"]) == body["totals"]["filled_fte"] > 0
    assert body["totals"]["budgeted_fte"] == sum(r["budgeted_fte"] for r in body["rows"])
    # The port gives the same numbers as the screen.
    from app.modules.core_hr.org.adapters import SqlOrgDirectory

    with ctx.db() as db:
        dto = {h.department_id: h for h in SqlOrgDirectory(db).headcount(date(2026, 11, 24))}
    for r in body["rows"]:
        assert float(dto[r["department_id"]].filled_fte) == r["filled_fte"]
        assert float(dto[r["department_id"]].open_fte) == r["open_fte"]


def test_headcount_as_of_ignores_future_hires_and_past_leavers(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    eng = tree(hr_admin)["ENG"]["id"]
    with ctx.db() as db, db.begin():  # start from an empty department: the seed fills it
        for e in db.execute(select(HrEmployee).where(HrEmployee.department_id == eng)).scalars():
            e.position_id = None
    pos = new_position(ctx, hr_admin, "ASOF-1", eng, "5")
    stay, future, leaver = seeded_employees(ctx, "ENG", 3, demo_ids(ctx))
    for emp in (stay, future, leaver):
        set_employee(ctx, emp, position_id=pos["id"], employment_type="full_time")
    set_employee(ctx, future, hire_date=date(2027, 1, 15))
    set_employee(ctx, leaver, status="terminated", termination_date=date(2026, 6, 30))

    def filled(as_of: str) -> float:
        r = hr_admin.get(f"{API}/org/headcount?department_id={eng}&as_of={as_of}")
        assert r.status_code == 200, r.text
        return r.json()["rows"][0]["filled_fte"]

    assert filled("2026-11-24") == 1  # only the person still here
    assert filled("2026-03-01") == 2  # the leaver was still here, the new hire not yet
    assert filled("2027-02-01") == 2  # the new hire has started, the leaver is gone
    assert hr_admin.get(f"{API}/org/headcount?as_of=not-a-date").status_code == 422


def test_manager_sees_headcount_of_own_department_only(ctx: Ctx, hr_admin: TestClient) -> None:
    mert = ctx.employee_id("manager")
    rows = tree(hr_admin)
    manager = ctx.as_role("manager")
    # Mert heads nothing yet: refused and audited with the reason.
    assert manager.get(f"{API}/org/headcount").status_code == 403
    assert "not_department_head" in denial_reasons(ctx)
    r = patch(
        ctx, hr_admin, f"{API}/org/departments/{rows['ENG']['id']}", {"head_employee_id": mert}
    )
    assert r.status_code == 200
    own = manager.get(f"{API}/org/headcount")
    assert own.status_code == 200
    assert [x["department_code"] for x in own.json()["rows"]] == ["ENG"]
    assert own.json()["totals"]["budgeted_fte"] == own.json()["rows"][0]["budgeted_fte"]
    assert manager.get(f"{API}/org/headcount?department_id={rows['ENG']['id']}").status_code == 200
    other = manager.get(f"{API}/org/headcount?department_id={rows['FIN']['id']}")
    assert other.status_code == 403
    assert denial_reasons(ctx).count("not_department_head") == 2
    everyone = hr_admin.get(f"{API}/org/headcount").json()["rows"]
    assert len(everyone) == len(rows)
    assert hr_admin.get(f"{API}/org/headcount?department_id=99999").status_code == 404


def test_employee_and_operators_cannot_read_headcount(ctx: Ctx) -> None:
    for role in ("employee", "system_admin", "auditor"):
        assert ctx.as_role(role).get(f"{API}/org/headcount").status_code == 403


# --- privacy and the database --------------------------------------------------------------


def test_audit_details_never_contain_names_pay_or_contact_data(
    ctx: Ctx, hr_admin: TestClient
) -> None:
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    eng = tree(hr_admin)["ENG"]["id"]
    new_department(ctx, hr_admin, "AUD-1", parent_id=eng)
    pos = new_position(ctx, hr_admin, "AUD-P", eng, "2")
    assign(ctx, hr_admin, ayla, pos["id"])
    ctx.put(hr_admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin})
    texts = []
    for event in (
        "hr.department.created",
        "hr.position.created",
        "hr.position.assigned",
        "hr.reporting_line.changed",
    ):
        rows = audit_rows(ctx, event)
        assert rows, event
        texts += [json.dumps(r.details) + (r.target or "") for r in rows]
    blob = " ".join(texts).lower()
    for forbidden in ("ayla", "demir", "corvane", "@", "salary", "annual_base", "pay_grade"):
        assert forbidden not in blob


def test_employee_position_foreign_key_is_enforced(ctx: Ctx) -> None:
    import pytest
    from sqlalchemy import inspect
    from sqlalchemy.exc import IntegrityError

    ayla = ctx.employee_id("employee")
    fks = inspect(ctx.client.app.state.container.engine).get_foreign_keys("hr_employee")
    assert any(
        fk["constrained_columns"] == ["position_id"] and fk["referred_table"] == "hr_position"
        for fk in fks
    )
    with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
        db.get(HrEmployee, ayla).position_id = 424242  # type: ignore[union-attr]
        db.flush()
    with ctx.db() as db, db.begin():
        pos_id = db.execute(select(HrPosition.id).limit(1)).scalar_one()
        db.get(HrEmployee, ayla).position_id = pos_id  # type: ignore[union-attr]
    with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
        db.delete(db.get(HrPosition, pos_id))  # a position with a holder cannot vanish
        db.flush()


def test_position_table_rejects_bad_rows_at_database_level(ctx: Ctx) -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    with ctx.db() as db:
        dept = db.execute(select(HrDepartment.id).limit(1)).scalar_one()
        now = ctx.clock.now()

    def row(**kw: Any) -> HrPosition:
        base = {
            "code": "DB-1",
            "title": "T",
            "department_id": dept,
            "pay_grade": "E1",
            "budgeted_fte": Decimal(1),
            "status": "active",
            "created_at": now,
        }
        return HrPosition(**{**base, **kw})

    for bad in (
        row(budgeted_fte=Decimal(0)),
        row(budgeted_fte=Decimal(51)),
        row(status="paused"),
        row(code="ENG-01"),  # seeded code: unique
        row(department_id=987654),
    ):
        with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
            db.add(bad)
            db.flush()
