"""Publishing events into the outbox and reading the in-app inbox."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.platform.notifications.models import NtfNotification, NtfOutboxEvent


@dataclass(frozen=True)
class NotificationDTO:
    id: int
    title: str
    body: str
    link: str | None
    created_at: datetime
    read: bool


class EventPublisher:
    """Writes an outbox row inside the caller's transaction. Nothing is sent here, so a
    rolled-back state change can never produce a notification (and vice versa)."""

    def __init__(self, db: Session, clock: Clock) -> None:
        self._db = db
        self._clock = clock

    def publish(
        self,
        event_type: str,
        *,
        recipients: list[int],
        title: str,
        body: str,
        link: str | None = None,
        data: dict | None = None,
    ) -> int:
        now = self._clock.now()
        row = NtfOutboxEvent(
            event_type=event_type,
            payload={
                "recipients": sorted(set(recipients)),
                "title": title[:160],
                "body": body[:400],
                "link": link,
                "data": data or {},
            },
            created_at=now,
            available_at=now,
            attempts=0,
        )
        self._db.add(row)
        self._db.flush()
        return row.id


class NotificationService:
    def __init__(self, db: Session, clock: Clock) -> None:
        self._db = db
        self._clock = clock

    def list_for(self, user_id: int, *, limit: int = 20) -> list[NotificationDTO]:
        rows = self._db.execute(
            select(NtfNotification)
            .where(NtfNotification.recipient_user_id == user_id)
            .order_by(NtfNotification.id.desc())
            .limit(limit)
        ).scalars()
        return [
            NotificationDTO(n.id, n.title, n.body, n.link, n.created_at, n.read_at is not None)
            for n in rows
        ]

    def unread_count(self, user_id: int) -> int:
        return int(
            self._db.execute(
                select(func.count())
                .select_from(NtfNotification)
                .where(
                    NtfNotification.recipient_user_id == user_id,
                    NtfNotification.read_at.is_(None),
                )
            ).scalar_one()
        )

    def mark_read(self, user_id: int, ids: list[int] | None) -> int:
        q = update(NtfNotification).where(
            NtfNotification.recipient_user_id == user_id, NtfNotification.read_at.is_(None)
        )
        if ids is not None:
            q = q.where(NtfNotification.id.in_(ids))
        result = self._db.execute(q.values(read_at=self._clock.now()))
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
