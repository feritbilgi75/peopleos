"""QA-REL-003 for the ledger: bookings and HR adjustments racing on one balance.

Every booking locks the balance row with ``FOR UPDATE`` and writes its ledger line in the same
transaction, so after any interleaving the lines add up to the stored totals and no booking
uses more than the entitlement. PostgreSQL only (SQLite serialises writers globally).
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.adapters import SqlLeaveLedger
from app.modules.core_hr.attendance.domain import ledger_totals
from app.modules.core_hr.attendance.models import HrLeaveEntry
from app.modules.core_hr.models import HrLeaveBalance
from app.modules.core_hr.ports import InsufficientLeave
from tests.conftest import EMAILS, PASSWORD, Ctx
from tests.core_hr.test_time_support import API, set_balance

pytestmark = pytest.mark.skipif(
    not os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="requires PostgreSQL",
)

BOOKERS = 8
ADJUSTERS = 3


def test_concurrent_book_and_adjustment_keep_invariant(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    set_balance(ctx, "employee", "annual", 14, 10)  # four days left before any adjustment
    factory = ctx.client.app.state.container.session_factory

    hr_clients = []
    for _ in range(ADJUSTERS):
        c = TestClient(ctx.client.app)
        c.post("/api/v1/auth/login", json={"email": EMAILS["hr_admin"], "password": PASSWORD})
        hr_clients.append(c)

    def book(_: int) -> str:
        with factory() as db, db.begin():
            try:
                SqlLeaveLedger(db).book(ayla, "annual", 2026, Decimal(1))
            except InsufficientLeave:
                return "refused"
        return "booked"

    def grant(c: TestClient) -> int:
        return ctx.post(
            c,
            f"{API}/leave/adjustments",
            {
                "employee_id": ayla,
                "leave_type": "annual",
                "year": 2026,
                "delta_days": "1",
                "reason": "Concurrent grant",
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=BOOKERS + ADJUSTERS) as pool:
        booked = [pool.submit(book, i) for i in range(BOOKERS)]
        granted = [pool.submit(grant, c) for c in hr_clients]
        outcomes = [f.result() for f in booked]
        statuses = [f.result() for f in granted]

    assert statuses == [200] * ADJUSTERS
    with ctx.db() as db:
        row = db.execute(
            select(HrLeaveBalance).where(
                HrLeaveBalance.employee_id == ayla,
                HrLeaveBalance.leave_type == "annual",
                HrLeaveBalance.year == 2026,
            )
        ).scalar_one()
        deltas = list(
            db.execute(
                select(HrLeaveEntry.delta_days).where(
                    HrLeaveEntry.employee_id == ayla,
                    HrLeaveEntry.leave_type == "annual",
                    HrLeaveEntry.year == 2026,
                )
            ).scalars()
        )
    assert row.entitled_days == Decimal(14 + ADJUSTERS)
    assert row.used_days == Decimal(10 + outcomes.count("booked"))
    assert row.used_days <= row.entitled_days
    assert ledger_totals(deltas) == (row.entitled_days, row.used_days)
    # Four days were free before the grants and three more arrived, so between four and seven
    # bookings succeed, depending on the order the database let them through.
    assert 4 <= outcomes.count("booked") <= 7
