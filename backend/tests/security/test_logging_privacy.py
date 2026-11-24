"""QA-PRIV-002: secrets and pay data never reach the logs."""

import io
import logging

from app.core.logging import JsonFormatter
from tests.conftest import PASSWORD, Ctx


def test_logs_contain_no_password_token_or_salary(ctx: Ctx) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("peopleos")
    logger.addHandler(handler)
    old_level = logger.level
    logger.setLevel(logging.DEBUG)
    try:
        ctx.login("employee")
        token = ctx.client.cookies.get(ctx.settings.session_cookie_name)
        me = ctx.employee_id("employee")
        comp = ctx.client.get(f"/api/v1/directory/employees/{me}/compensation").json()
        ctx.client.post(
            "/api/v1/auth/login",
            json={"email": "x@corvane.example", "password": "Leaky-Password-1"},
        )
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
    out = stream.getvalue()
    assert '"path": "/api/v1/auth/login"' in out  # logging did happen
    for secret in (PASSWORD, "Leaky-Password-1", token, comp["annual_base"]):
        assert secret not in out


def test_formatter_drops_non_allowlisted_extra_fields() -> None:
    rec = logging.LogRecord("peopleos.x", logging.INFO, __file__, 1, "msg", None, None)
    rec.password = "hunter2"  # type: ignore[attr-defined]
    rec.request_id = "abc"  # type: ignore[attr-defined]
    out = JsonFormatter().format(rec)
    assert "hunter2" not in out and '"request_id": "abc"' in out
