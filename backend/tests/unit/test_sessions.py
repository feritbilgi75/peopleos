"""FR-PLAT-002 / QA-SEC-005: session tokens, expiry and storage."""

from datetime import timedelta

from sqlalchemy import select

from app.platform.identity.models import UserSession
from app.platform.identity.service import hash_token
from tests.conftest import EMAILS, PASSWORD, Ctx


def test_only_token_hash_is_stored(ctx: Ctx) -> None:
    ctx.login("employee")
    token = ctx.client.cookies.get(ctx.settings.session_cookie_name)
    assert token and len(token) >= 43  # 32 random bytes, url-safe base64
    with ctx.db() as db:
        stored = db.execute(select(UserSession.token_hash)).scalars().all()
    assert token not in stored
    assert hash_token(token) in stored


def test_cookie_flags(ctx: Ctx) -> None:
    r = ctx.client.post(
        "/api/v1/auth/login", json={"email": EMAILS["employee"], "password": PASSWORD}
    )
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith(ctx.settings.session_cookie_name))
    csrf_cookie = next(c for c in cookies if c.startswith(ctx.settings.csrf_cookie_name))
    assert "HttpOnly" in session_cookie and "SameSite=strict" in session_cookie
    assert "HttpOnly" not in csrf_cookie  # must be readable by the SPA for double submit


def test_idle_timeout_expires_session(ctx: Ctx) -> None:
    ctx.login("employee")
    assert ctx.client.get("/api/v1/me").status_code == 200
    ctx.clock.advance(timedelta(minutes=31))
    assert ctx.client.get("/api/v1/me").status_code == 401


def test_activity_extends_idle_window_but_not_absolute(ctx: Ctx) -> None:
    ctx.login("employee")
    for _ in range(15):  # 15 x 29 min = 7h15 of continuous activity
        ctx.clock.advance(timedelta(minutes=29))
        assert ctx.client.get("/api/v1/me").status_code == 200
    ctx.clock.advance(timedelta(minutes=29))  # 7h44
    assert ctx.client.get("/api/v1/me").status_code == 200
    ctx.clock.advance(timedelta(minutes=20))  # 8h04 > absolute limit
    assert ctx.client.get("/api/v1/me").status_code == 401


def test_forged_and_oversized_tokens_rejected(ctx: Ctx) -> None:
    c = ctx.new_client()
    for value in ["forged-token", "x" * 500]:
        c.cookies.set(ctx.settings.session_cookie_name, value)
        assert c.get("/api/v1/me").status_code == 401
