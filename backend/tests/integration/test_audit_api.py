"""FR-PLAT-004: audit query and verification API."""

from sqlalchemy import update

from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx


def test_auditor_lists_and_filters_events(ctx: Ctx) -> None:
    ctx.client.post("/api/v1/auth/login", json={"email": "ghost@corvane.example", "password": "x"})
    ctx.login("auditor")
    page = ctx.client.get("/api/v1/audit/events", params={"limit": 10}).json()
    assert page["total"] >= 2 and page["limit"] == 10
    assert page["items"][0]["id"] > page["items"][-1]["id"]  # newest first
    failed = ctx.client.get(
        "/api/v1/audit/events", params={"event_type": "auth.login.failed"}
    ).json()
    assert failed["total"] == 1
    assert failed["items"][0]["details"] == {"reason": "unknown_or_inactive"}


def test_verify_endpoint_detects_tampering(ctx: Ctx) -> None:
    ctx.login("auditor")
    assert ctx.client.get("/api/v1/audit/verify").json()["valid"] is True
    with ctx.db() as db, db.begin():
        db.execute(update(AuditEventRow).values(actor_label="someone-else"))
    result = ctx.client.get("/api/v1/audit/verify").json()
    assert result["valid"] is False and result["broken_at_event_id"] is not None


def test_audit_page_size_capped(ctx: Ctx) -> None:
    ctx.login("auditor")
    assert ctx.client.get("/api/v1/audit/events", params={"limit": 101}).status_code == 422
