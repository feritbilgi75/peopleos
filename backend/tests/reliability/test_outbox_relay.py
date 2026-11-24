"""QAS-REL-2 / FR-WORKFLOW-005: notifications are delivered exactly once.

The relay is at-least-once; the unique (event, recipient) constraint makes the effect
exactly-once. These tests simulate the two crash windows."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.platform.notifications.models import NtfNotification, NtfOutboxEvent
from app.platform.notifications.relay import OutboxRelay
from app.platform.notifications.service import EventPublisher
from tests.conftest import Ctx


def _publish(ctx: Ctx, recipients: list[int]) -> int:
    with ctx.db() as db, db.begin():
        return EventPublisher(db, ctx.clock).publish(
            "test.event", recipients=recipients, title="Hello", body="World"
        )


def _relay(ctx: Ctx, **kw) -> OutboxRelay:  # type: ignore[no-untyped-def]
    return OutboxRelay(ctx.client.app.state.container.session_factory, ctx.clock, **kw)


def _count(ctx: Ctx) -> int:
    with ctx.db() as db:
        return len(db.execute(select(NtfNotification)).all())


def test_crash_before_commit_then_retry_delivers_once(ctx: Ctx) -> None:
    ids = [ctx.user_id("employee"), ctx.user_id("manager")]
    event_id = _publish(ctx, ids)

    def crash(_: int) -> None:
        raise RuntimeError("worker killed")

    assert _relay(ctx, before_commit=crash).run_once() == 0
    assert _count(ctx) == 0  # the crashed transaction left nothing behind
    with ctx.db() as db:
        ev = db.get(NtfOutboxEvent, event_id)
        assert ev is not None and ev.attempts == 1 and ev.published_at is None
        assert ev.last_error == "RuntimeError"

    assert _relay(ctx).run_once() == 0  # back-off: not due yet
    ctx.clock.advance(timedelta(seconds=6))
    assert _relay(ctx).run_once() == 1
    assert _count(ctx) == 2


def test_redelivery_after_lost_acknowledgement_creates_no_duplicate(ctx: Ctx) -> None:
    event_id = _publish(ctx, [ctx.user_id("employee")])
    assert _relay(ctx).run_once() == 1
    # Simulate a relay that delivered but crashed before recording "published".
    with ctx.db() as db, db.begin():
        db.execute(
            update(NtfOutboxEvent).where(NtfOutboxEvent.id == event_id).values(published_at=None)
        )
    assert _relay(ctx).run_once() == 1
    assert _count(ctx) == 1


def test_gives_up_after_max_attempts(ctx: Ctx) -> None:
    _publish(ctx, [ctx.user_id("employee")])

    class Down:
        def send(self, *_: object) -> None:
            raise ConnectionError("smtp down")

    relay = _relay(ctx, sender=Down(), max_attempts=3)
    for _ in range(5):
        relay.run_once()
        ctx.clock.advance(timedelta(minutes=10))
    with ctx.db() as db:
        ev = db.execute(select(NtfOutboxEvent)).scalar_one()
        assert ev.attempts == 3 and ev.published_at is None
    assert _count(ctx) == 0  # in-app row rolled back with the failed external send


def test_unread_is_per_user(ctx: Ctx) -> None:
    _publish(ctx, [ctx.user_id("employee")])
    ctx.relay()
    ayla = ctx.as_role("employee")
    inbox = ayla.get("/api/v1/notifications").json()
    assert inbox["unread"] == 1
    assert ctx.as_role("manager").get("/api/v1/notifications").json()["items"] == []
    # Marking someone else's notification id does nothing.
    mert = ctx.as_role("manager")
    other = ctx.post(mert, "/api/v1/notifications/read", {"ids": [inbox["items"][0]["id"]]})
    assert other.json() == {"updated": 0}
    assert ctx.post(ayla, "/api/v1/notifications/read", {}).json() == {"updated": 1}
    assert ayla.get("/api/v1/notifications").json()["unread"] == 0


@pytest.mark.parametrize("n", [0])
def test_empty_outbox_is_a_no_op(ctx: Ctx, n: int) -> None:
    assert ctx.relay() == n
