"""FR-WORKFLOW-003: two approvers deciding the same step at once → one 200, one 409,
and leave is booked once. PostgreSQL only (SQLite serialises writers globally)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.modules.core_hr.models import HrLeaveBalance
from tests.conftest import EMAILS, PASSWORD, Ctx

pytestmark = pytest.mark.skipif(
    not os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="requires PostgreSQL",
)


def test_parallel_approvals_decide_once(ctx: Ctx) -> None:
    ayla_emp = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrLeaveBalance)
            .where(HrLeaveBalance.employee_id == ayla_emp, HrLeaveBalance.leave_type == "annual")
            .values(entitled_days=Decimal(14), used_days=Decimal(0))
        )
    ayla = ctx.as_role("employee")
    payload = {"leave_type": "annual", "start_date": "2026-12-01", "end_date": "2026-12-02"}
    ctx.post(
        ayla, "/api/v1/workflows/requests", {"definition_key": "leave_request", "payload": payload}
    )
    task = ctx.as_role("manager").get("/api/v1/workflows/inbox").json()[0]["task_id"]

    clients = []
    for _ in range(4):
        c = TestClient(ctx.client.app)
        c.post("/api/v1/auth/login", json={"email": EMAILS["manager"], "password": PASSWORD})
        clients.append(c)

    def approve(c: TestClient) -> int:
        return ctx.post(
            c, f"/api/v1/workflows/tasks/{task}/decision", {"action": "approve"}
        ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = sorted(pool.map(approve, clients))
    assert codes == [200, 409, 409, 409]
    with ctx.db() as db:
        used = db.execute(
            select(HrLeaveBalance.used_days).where(
                HrLeaveBalance.employee_id == ayla_emp, HrLeaveBalance.leave_type == "annual"
            )
        ).scalar_one()
    assert used == Decimal(2)
