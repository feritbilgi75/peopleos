"""FR-PLAT-001 / FR-PLAT-002 / QA-SEC-003 over HTTP."""

from datetime import timedelta

from sqlalchemy import select

from app.platform.audit.models import AuditEventRow
from tests.conftest import EMAILS, PASSWORD, Ctx

LOGIN = "/api/v1/auth/login"


def test_login_returns_profile_and_permissions(ctx: Ctx) -> None:
    r = ctx.client.post(LOGIN, json={"email": EMAILS["manager"], "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "manager"
    assert "employee:read:team" in body["permissions"]
    assert "password_hash" not in body


def test_email_is_case_insensitive(ctx: Ctx) -> None:
    r = ctx.client.post(LOGIN, json={"email": EMAILS["employee"].upper(), "password": PASSWORD})
    assert r.status_code == 200


def test_unknown_user_and_wrong_password_are_indistinguishable(ctx: Ctx) -> None:
    a = ctx.client.post(LOGIN, json={"email": "nobody@corvane.example", "password": "x"})
    b = ctx.client.post(LOGIN, json={"email": EMAILS["employee"], "password": "wrong"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]
    assert a.json()["error"]["code"] == b.json()["error"]["code"]


def test_invalid_payload_is_rejected_without_echo(ctx: Ctx) -> None:
    r = ctx.client.post(LOGIN, json={"email": "not-an-email", "password": "hunter2-secret"})
    assert r.status_code == 422
    assert "hunter2-secret" not in r.text


def test_lockout_after_failures(ctx: Ctx) -> None:
    for _ in range(5):
        assert (
            ctx.client.post(
                LOGIN, json={"email": EMAILS["employee"], "password": "wrong"}
            ).status_code
            == 401
        )
    # Correct password is refused while locked, with the *same* response an unknown
    # e-mail gets, so lockout cannot be used to enumerate accounts.
    r = ctx.client.post(LOGIN, json={"email": EMAILS["employee"], "password": PASSWORD})
    unknown = ctx.client.post(LOGIN, json={"email": "nobody@corvane.example", "password": "x"})
    assert r.status_code == unknown.status_code == 401
    assert r.json()["error"]["code"] == unknown.json()["error"]["code"]
    assert r.json()["error"]["message"] == unknown.json()["error"]["message"]
    ctx.clock.advance(timedelta(minutes=16))
    assert (
        ctx.client.post(LOGIN, json={"email": EMAILS["employee"], "password": PASSWORD}).status_code
        == 200
    )
    with ctx.db() as db:
        types = db.execute(select(AuditEventRow.event_type)).scalars().all()
    assert types.count("auth.login.failed") == 6  # 5 bad passwords + 1 unknown e-mail
    assert "auth.login.locked" in types and "auth.login.succeeded" in types


def test_successful_login_resets_failure_counter(ctx: Ctx) -> None:
    for _ in range(4):
        ctx.client.post(LOGIN, json={"email": EMAILS["employee"], "password": "wrong"})
    ctx.login("employee")
    for _ in range(4):
        ctx.client.post(LOGIN, json={"email": EMAILS["employee"], "password": "wrong"})
    ctx.login("employee")  # still not locked: counter was reset


def test_login_rate_limit(ctx: Ctx) -> None:
    limit = ctx.settings.login_rate_limit_per_minute
    codes = [
        ctx.client.post(LOGIN, json={"email": f"u{i}@corvane.example", "password": "x"}).status_code
        for i in range(limit + 1)
    ]
    assert codes[:limit] == [401] * limit
    assert codes[-1] == 429


def test_logout_revokes_session(ctx: Ctx) -> None:
    ctx.login("employee")
    token = ctx.client.cookies.get(ctx.settings.session_cookie_name)
    assert ctx.client.post("/api/v1/auth/logout", headers=ctx.csrf()).status_code == 204
    # Replaying the old token (e.g. stolen cookie) no longer works.
    replay = ctx.new_client()
    replay.cookies.set(ctx.settings.session_cookie_name, token)
    assert replay.get("/api/v1/me").status_code == 401
