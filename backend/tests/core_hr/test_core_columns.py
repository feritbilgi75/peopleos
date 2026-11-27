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
            assert e.position_id is None
            assert e.emergency_contact_name is None
            assert e.emergency_contact_phone is None
        assert all(d.parent_id is None for d in db.execute(select(HrDepartment)).scalars())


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
