"""Injectable clock so time-dependent rules (session expiry, lockout) are testable."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    """Test clock: returns a fixed instant until advanced."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 11, 24, 9, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


def as_utc(value: datetime) -> datetime:
    """Normalise database timestamps to UTC.

    SQLite returns naive values; PostgreSQL returns them in the session time zone
    (e.g. +03:00). Hashing and comparisons must see one canonical representation.
    """
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
