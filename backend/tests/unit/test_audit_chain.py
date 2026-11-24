"""QA-SEC-009: tamper-evident audit chain."""

import itertools

from sqlalchemy import delete, select, update

from app.platform.audit.domain import GENESIS_HASH
from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService
from tests.conftest import Ctx


def _write(ctx: Ctx, n: int) -> list[int]:
    with ctx.db() as db, db.begin():
        svc = AuditService(db, ctx.clock)
        return [svc.record("test.event", "success", details={"i": i}).id for i in range(n)]


def test_chain_links_and_verifies(ctx: Ctx) -> None:
    ids = _write(ctx, 5)
    with ctx.db() as db:
        rows = db.execute(select(AuditEventRow).order_by(AuditEventRow.id)).scalars().all()
        assert rows[0].prev_hash == GENESIS_HASH
        assert all(b.prev_hash == a.hash for a, b in itertools.pairwise(rows))
        v = AuditService(db, ctx.clock).verify_chain(batch_size=2)  # exercises batching
    assert v.valid and v.checked == len(ids)


def test_modified_row_is_detected(ctx: Ctx) -> None:
    ids = _write(ctx, 5)
    with ctx.db() as db, db.begin():
        db.execute(
            update(AuditEventRow).where(AuditEventRow.id == ids[2]).values(details={"i": 999})
        )
    with ctx.db() as db:
        v = AuditService(db, ctx.clock).verify_chain()
    assert not v.valid and v.broken_at_event_id == ids[2]


def test_deleted_middle_row_is_detected(ctx: Ctx) -> None:
    ids = _write(ctx, 5)
    with ctx.db() as db, db.begin():
        db.execute(delete(AuditEventRow).where(AuditEventRow.id == ids[1]))
    with ctx.db() as db:
        v = AuditService(db, ctx.clock).verify_chain()
    assert not v.valid and v.broken_at_event_id == ids[2]


def test_truncated_tail_is_detected(ctx: Ctx) -> None:
    ids = _write(ctx, 4)
    with ctx.db() as db, db.begin():
        db.execute(delete(AuditEventRow).where(AuditEventRow.id == ids[-1]))
    with ctx.db() as db:
        v = AuditService(db, ctx.clock).verify_chain()
    assert not v.valid
