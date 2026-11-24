"""Parallel wrong-password attempts cannot bypass lockout (audit finding #3).

Without the row lock, N parallel requests all read failed_attempts=k and write k+1.
PostgreSQL only (SQLite serialises writers globally).
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.platform.audit.models import AuditEventRow
from tests.conftest import EMAILS, Ctx

pytestmark = pytest.mark.skipif(
    not os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="requires PostgreSQL",
)


def test_parallel_failures_are_all_counted(ctx: Ctx) -> None:
    def attempt(_: int) -> int:
        with TestClient(ctx.client.app) as c:
            return c.post(
                "/api/v1/auth/login", json={"email": EMAILS["employee"], "password": "wrong"}
            ).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert set(pool.map(attempt, range(5))) == {401}

    with ctx.db() as db:
        reasons = [
            e.details.get("reason")
            for e in db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "auth.login.failed")
            ).scalars()
        ]
    # Exactly one of the five parallel failures crossed the threshold.
    assert reasons.count("bad_password_lockout_started") == 1
