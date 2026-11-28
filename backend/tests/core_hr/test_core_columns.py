"""WP-0: new hr_employee / hr_department columns and the terminated filter in search()."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr import events
from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.models import HrDepartment, HrEmployee
from tests.conftest import Ctx


def test_new_employee_columns_have_safe_defaults(ctx: Ctx) -> None:
    with ctx.db() as db:
        rows = db.execute(select(HrEmployee)).scalars().all()
        assert rows
        for e in rows:
            assert e.status == "active"
            assert e.termination_date is None
            assert e.termination_reason is None
            assert e.emergency_contact_name is None
            assert e.emergency_contact_phone is None


def test_seed_org_assignments_are_consistent(ctx: Ctx) -> None:
    """The seed puts every active employee on a position, and the organisation hangs together.

    This replaces the old claim that ``position_id`` and ``parent_id`` stay null: the demo
    needs filled positions and sub-departments for the headcount view.
    """
    from decimal import Decimal

    from app.modules.core_hr.org import domain
    from app.modules.core_hr.org.models import HrPosition

    with ctx.db() as db:
        employees = db.execute(select(HrEmployee)).scalars().all()
        positions = {p.id: p for p in db.execute(select(HrPosition)).scalars()}
        depts = {d.id: d for d in db.execute(select(HrDepartment)).scalars()}
        assert all(e.position_id is not None for e in employees if e.status == "active")
        filled: dict[int, Decimal] = {}
        for e in employees:
            if e.position_id is None:
                continue
            pos = positions[e.position_id]
            assert pos.department_id == e.department_id, "position and person share a department"
            assert pos.status == "active", "nobody sits on a frozen or closed position"
            filled[pos.id] = filled.get(pos.id, Decimal(0)) + domain.fte_of(e.employment_type)
        assert filled
        assert all(filled[i] <= positions[i].budgeted_fte for i in filled), "within budget"
        assert any(filled.get(i, 0) < p.budgeted_fte for i, p in positions.items()), "has vacancies"
        # Department tree: every parent exists, there is a sub-department, and no cycle.
        assert any(d.parent_id is not None for d in depts.values())
        for d in depts.values():
            seen, node = {d.id}, d
            while node.parent_id is not None:
                assert node.parent_id in depts and node.parent_id not in seen
                seen.add(node.parent_id)
                node = depts[node.parent_id]
        # Every department head is in their own department and holds its head position.
        for d in depts.values():
            head = next(e for e in employees if e.id == d.head_employee_id)
            assert head.department_id == d.id
            assert positions[head.position_id].title.startswith("Head of")  # type: ignore[index]
        # Reporting lines of positions: parents exist and there is no cycle.
        for p in positions.values():
            seen_p, cur = {p.id}, p
            while cur.reports_to_position_id is not None:
                assert cur.reports_to_position_id in positions
                assert cur.reports_to_position_id not in seen_p
                seen_p.add(cur.reports_to_position_id)
                cur = positions[cur.reports_to_position_id]


def test_default_search_counts_everyone(ctx: Ctx) -> None:
    with ctx.db() as db:
        total = db.query(HrEmployee).count()
        found, count = SqlCoreHRDirectory(db).search(
            query=None, department_id=None, limit=500, offset=0
        )
    assert count == total
    assert len(found) == total


def test_search_skips_terminated_but_get_still_returns_them(ctx: Ctx) -> None:
    emp_id = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        e = db.get(HrEmployee, emp_id)
        assert e is not None
        e.status = "terminated"
        e.termination_date = date(2026, 6, 30)
        e.termination_reason = "resignation"
    with ctx.db() as db:
        directory = SqlCoreHRDirectory(db)
        total = db.query(HrEmployee).count()
        found, count = directory.search(query=None, department_id=None, limit=500, offset=0)
        assert emp_id not in {x.id for x in found}
        assert count == total - 1
        assert directory.get(emp_id) is not None


def test_role_fixtures_sign_in_as_distinct_users(
    hr_admin: TestClient, hr_specialist: TestClient, manager: TestClient, employee: TestClient
) -> None:
    roles = []
    for c in (hr_admin, hr_specialist, manager, employee):
        r = c.get("/api/v1/me")
        assert r.status_code == 200, r.text
        roles.append(r.json()["role"])
    assert roles == ["hr_admin", "hr_specialist", "manager", "employee"]


def test_event_names_are_unique_hr_strings() -> None:
    constants = [
        v
        for k, v in vars(events).items()
        if k.isupper() and k != "ALL_EVENTS" and isinstance(v, str)
    ]
    assert len(constants) == len(set(constants)) == len(events.ALL_EVENTS)
    assert all(v.startswith("hr.") for v in constants)
