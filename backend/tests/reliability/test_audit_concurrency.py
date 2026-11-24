"""Concurrent audit appends must not fork the hash chain (row lock on the chain head).

Meaningful only on PostgreSQL (SQLite serialises writers globally), so it is skipped
unless PEOPLEOS_TEST_DATABASE_URL points at PostgreSQL. CI runs it.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService
from tests.conftest import Ctx

pytestmark = pytest.mark.skipif(
    not os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="requires PostgreSQL",
)


def test_parallel_writers_keep_a_single_chain(ctx: Ctx) -> None:
    def writer(n: int) -> None:
        for i in range(15):
            with ctx.db() as db, db.begin():
                AuditService(db, ctx.clock).record(
                    "test.parallel", "success", details={"w": n, "i": i}
                )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(writer, range(8)))

    with ctx.db() as db:
        total = db.execute(select(func.count()).select_from(AuditEventRow)).scalar_one()
        distinct_prev = db.execute(
            select(func.count(func.distinct(AuditEventRow.prev_hash)))
        ).scalar_one()
        result = AuditService(db, ctx.clock).verify_chain()
    assert total == 120
    assert distinct_prev == total  # no two events share a predecessor: no fork
    assert result.valid and result.checked == total
