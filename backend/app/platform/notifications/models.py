"""Outbox and in-app notifications (tables prefixed ``ntf_``)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class NtfOutboxEvent(Base):
    """An event written in the *same transaction* as the state change it describes
    (Transactional Outbox, ADR-006). The relay delivers it later, at least once."""

    __tablename__ = "ntf_outbox_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_error: Mapped[str | None] = mapped_column(String(120), nullable=True)


class NtfNotification(Base):
    """In-app notification. ``(event_id, recipient_user_id)`` is unique, so re-delivering
    an event after a crash cannot create a duplicate (exactly-once effect)."""

    __tablename__ = "ntf_notification"
    __table_args__ = (
        UniqueConstraint("event_id", "recipient_user_id", name="uq_ntf_notification_delivery"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("ntf_outbox_event.id"), index=True)
    recipient_user_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(String(400))
    link: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
