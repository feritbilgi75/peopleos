"""Org changes reach the employee's job history through the real recorder (WP-1f wiring)."""

from __future__ import annotations

from sqlalchemy import select

from app.modules.core_hr.hris.models import HrJobHistory
from app.modules.core_hr.models import HrEmployee
from tests.conftest import Ctx
from tests.core_hr.test_org_api import (
    API,
    assign,
    demo_ids,
    new_position,
    seeded_employees,
    tree,
)


def _rows(ctx: Ctx, employee_id: int, change_type: str) -> list[HrJobHistory]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(HrJobHistory)
                .where(
                    HrJobHistory.employee_id == employee_id,
                    HrJobHistory.change_type == change_type,
                )
                .order_by(HrJobHistory.id)
            ).scalars()
        )


def test_manager_change_lands_in_job_history(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    assert _rows(ctx, ayla, "manager_change") == []
    r = ctx.put(admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin})
    assert r.status_code == 200, r.text
    (row,) = _rows(ctx, ayla, "manager_change")
    assert row.manager_id == selin and row.source == "user"
    assert row.recorded_by_user_id == ctx.user_id("hr_admin")
    assert row.effective_date == ctx.clock.now().date()
    shown = admin.get(f"{API}/employees/{ayla}/job-history").json()  # the HRIS screen sees it
    assert "manager_change" in {h["change_type"] for h in shown}
    ctx.put(admin, f"{API}/employees/{ayla}/manager", {"manager_id": selin})  # no change
    assert len(_rows(ctx, ayla, "manager_change")) == 1


def test_department_change_through_a_position_lands_in_job_history(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    fin = tree(admin)["FIN"]["id"]
    pos = new_position(ctx, admin, "MOVE-1", fin, "3")
    who = seeded_employees(ctx, "ENG", 1, demo_ids(ctx))[0]
    with ctx.db() as db:
        before = db.get(HrEmployee, who)
        assert before is not None and before.department_id != fin
    r = assign(ctx, admin, who, pos["id"])
    assert r.status_code == 200 and r.json()["department_changed"] is True
    (row,) = _rows(ctx, who, "transfer")
    assert (row.department_id, row.position_id) == (fin, pos["id"])
    assert row.recorded_by_user_id == ctx.user_id("hr_admin")
    # A move inside the same department is not a transfer.
    same = new_position(ctx, admin, "MOVE-2", fin, "3")
    assert assign(ctx, admin, who, same["id"]).status_code == 200
    assert len(_rows(ctx, who, "transfer")) == 1
