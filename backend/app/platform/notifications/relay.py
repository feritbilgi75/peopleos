"""Outbox relay: delivers pending events as in-app notifications (and optionally to an
external channel), with retries and back-off. Run by ``python -m app.worker``.

Delivery semantics: the relay is *at least once* (a crash after delivering but before
marking the event published makes it deliver again). The unique delivery constraint on
``ntf_notification`` turns that into *exactly one* notification per recipient
(QAS-REL-2). Each event is handled in its own transaction; on PostgreSQL rows are
claimed with ``FOR UPDATE SKIP LOCKED`` so several workers can run side by side.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import Clock
from app.platform.notifications.models import NtfNotification, NtfOutboxEvent

log = logging.getLogger("peopleos.relay")


class ExternalSender(Protocol):
    """Optional second channel (e-mail, chat). Must be idempotent per (event, recipient)."""

    def send(self, event_id: int, recipient_user_id: int, title: str, body: str) -> None: ...


class OutboxRelay:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
        *,
        sender: ExternalSender | None = None,
        max_attempts: int = 5,
        base_backoff: timedelta = timedelta(seconds=5),
        before_commit: Callable[[int], None] | None = None,
    ) -> None:
        self._factory = session_factory
        self._clock = clock
        self._sender = sender
        self._max_attempts = max_attempts
        self._backoff = base_backoff
        self._before_commit = before_commit  # test hook: simulate a crash before commit

    def _claim(self, db: Session) -> NtfOutboxEvent | None:
        q = (
            select(NtfOutboxEvent)
            .where(
                NtfOutboxEvent.published_at.is_(None),
                NtfOutboxEvent.available_at <= self._clock.now(),
                NtfOutboxEvent.attempts < self._max_attempts,
            )
            .order_by(NtfOutboxEvent.id)
            .limit(1)
        )
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        return db.execute(q).scalar_one_or_none()

    def _deliver(self, db: Session, ev: NtfOutboxEvent) -> None:
        p = ev.payload
        dialect = db.get_bind().dialect.name
        insert = pg_insert if dialect == "postgresql" else sqlite_insert
        for user_id in p.get("recipients", []):
            stmt = (
                insert(NtfNotification)
                .values(
                    event_id=ev.id,
                    recipient_user_id=int(user_id),
                    title=p["title"],
                    body=p["body"],
                    link=p.get("link"),
                    created_at=self._clock.now(),
                )
                .on_conflict_do_nothing(index_elements=["event_id", "recipient_user_id"])
            )
            db.execute(stmt)
            if self._sender is not None:
                self._sender.send(ev.id, int(user_id), p["title"], p["body"])

    def run_once(self, limit: int = 100) -> int:
        """Process up to ``limit`` due events; return how many were published."""
        published = 0
        for _ in range(limit):
            with self._factory() as db:
                ev = self._claim(db)
                if ev is None:
                    db.rollback()
                    break
                event_id = ev.id
                try:
                    self._deliver(db, ev)
                    ev.published_at = self._clock.now()
                    if self._before_commit:
                        self._before_commit(event_id)
                    db.commit()
                    published += 1
                except Exception as exc:  # retry with exponential back-off
                    db.rollback()
                    self._record_failure(event_id, type(exc).__name__)
        return published

    def _record_failure(self, event_id: int, error: str) -> None:
        with self._factory() as db, db.begin():
            ev = db.get(NtfOutboxEvent, event_id)
            if ev is None:  # pragma: no cover - deleted concurrently
                return
            ev.attempts += 1
            ev.last_error = error[:120]
            ev.available_at = self._clock.now() + self._backoff * (2 ** (ev.attempts - 1))
            log.warning(
                "outbox_delivery_failed",
                extra={"event_id": event_id, "attempts": ev.attempts, "error": error},
            )
