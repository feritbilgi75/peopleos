"""Audit application service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.clock import Clock, as_utc
from app.platform.audit.domain import GENESIS_HASH, AuditRecord, canonical_hash
from app.platform.audit.models import AuditChainHead, AuditEventRow


@dataclass(frozen=True)
class ChainVerification:
    valid: bool
    checked: int
    broken_at_event_id: int | None = None


@dataclass(frozen=True)
class RequestMeta:
    request_id: str | None = None
    client_ip: str | None = None


class AuditService:
    def __init__(self, db: Session, clock: Clock) -> None:
        self._db = db
        self._clock = clock

    def record(
        self,
        event_type: str,
        outcome: str,
        *,
        actor_user_id: int | None = None,
        actor_label: str | None = None,
        target: str | None = None,
        meta: RequestMeta | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEventRow:
        """Append one event inside the caller's transaction (commits with the request)."""
        meta = meta or RequestMeta()
        head = self._lock_chain_head()

        # Microsecond precision is kept by both PostgreSQL and SQLite, so the hash
        # recomputed on verification matches the one stored here.
        record = AuditRecord(
            occurred_at=as_utc(self._clock.now()),
            event_type=str(event_type),
            outcome=str(outcome),
            actor_user_id=actor_user_id,
            actor_label=actor_label[:254] if actor_label else None,
            target=target,
            request_id=meta.request_id,
            client_ip=meta.client_ip,
            details=dict(details or {}),
            prev_hash=head.last_hash,
        )
        row = AuditEventRow(
            occurred_at=record.occurred_at,
            event_type=record.event_type,
            outcome=record.outcome,
            actor_user_id=record.actor_user_id,
            actor_label=record.actor_label,
            target=record.target,
            request_id=record.request_id,
            client_ip=record.client_ip,
            details=record.details,
            prev_hash=record.prev_hash,
            hash=canonical_hash(record),
        )
        self._db.add(row)
        self._db.flush()
        head.last_event_id = row.id
        head.last_hash = row.hash
        self._db.flush()  # autoflush is off; the next append in this transaction re-reads it
        return row

    def _lock_chain_head(self) -> AuditChainHead:
        """Create the chain head idempotently, then lock it for this transaction.

        INSERT .. ON CONFLICT DO NOTHING makes the very first append race-free: two
        concurrent first writers both "insert", one becomes a no-op, and both then
        serialise on the row lock.
        """
        dialect = self._db.get_bind().dialect.name
        insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
        self._db.execute(
            insert_fn(AuditChainHead)
            .values(id=1, last_event_id=None, last_hash=GENESIS_HASH)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        return self._db.execute(
            select(AuditChainHead)
            .where(AuditChainHead.id == 1)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()

    def list(
        self,
        *,
        limit: int,
        offset: int,
        event_type: str | None = None,
        actor_user_id: int | None = None,
        since: datetime | None = None,
    ) -> tuple[list[AuditEventRow], int]:
        q = select(AuditEventRow)
        if event_type:
            q = q.where(AuditEventRow.event_type == event_type)
        if actor_user_id is not None:
            q = q.where(AuditEventRow.actor_user_id == actor_user_id)
        if since is not None:
            q = q.where(AuditEventRow.occurred_at >= since)
        total = self._db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = (
            self._db.execute(q.order_by(AuditEventRow.id.desc()).limit(limit).offset(offset))
            .scalars()
            .all()
        )
        return list(rows), int(total)

    def verify_chain(self, batch_size: int = 1000) -> ChainVerification:
        """Recompute every hash in id order; report the first event that does not match."""
        expected_prev = GENESIS_HASH
        checked = 0
        last_id = 0
        while True:
            rows = (
                self._db.execute(
                    select(AuditEventRow)
                    .where(AuditEventRow.id > last_id)
                    .order_by(AuditEventRow.id)
                    .limit(batch_size)
                )
                .scalars()
                .all()
            )
            if not rows:
                # Truncation of the newest events leaves an intact prefix; the chain
                # head still remembers the true last hash.
                head = self._db.get(AuditChainHead, 1)
                if head is not None and head.last_hash != expected_prev:
                    return ChainVerification(False, checked, broken_at_event_id=head.last_event_id)
                return ChainVerification(valid=True, checked=checked)
            for row in rows:
                rec = AuditRecord(
                    occurred_at=as_utc(row.occurred_at),
                    event_type=row.event_type,
                    outcome=row.outcome,
                    actor_user_id=row.actor_user_id,
                    actor_label=row.actor_label,
                    target=row.target,
                    request_id=row.request_id,
                    client_ip=row.client_ip,
                    details=row.details or {},
                    prev_hash=row.prev_hash,
                )
                if row.prev_hash != expected_prev or canonical_hash(rec) != row.hash:
                    return ChainVerification(False, checked, broken_at_event_id=row.id)
                expected_prev = row.hash
                checked += 1
                last_id = row.id
