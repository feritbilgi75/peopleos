"""QA-SEC-007 / QA-SEC-008."""

from fastapi.testclient import TestClient

from tests.conftest import Ctx


def test_security_headers_on_every_response(ctx: Ctx) -> None:
    for path in ("/health/live", "/api/v1/me", "/does-not-exist"):
        h = ctx.client.get(path).headers
        assert h["X-Content-Type-Options"] == "nosniff"
        assert h["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
        assert h["Cache-Control"] == "no-store"


def test_unhandled_error_is_sanitized(ctx: Ctx) -> None:
    app = ctx.client.app

    @app.get("/boom-test-only")
    def boom() -> None:
        raise RuntimeError("secret internal detail SELECT * FROM identity_user")

    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/boom-test-only")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in r.text and "identity_user" not in r.text
    assert r.json()["error"]["request_id"]
    # A 500 is still a response: same security headers and correlation id.
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Request-ID"] == r.json()["error"]["request_id"]
    snap = ctx.client.app.state.container.metrics.snapshot()
    assert snap["routes"]["GET /boom-test-only"]["server_errors"] == 1


def test_not_found_uses_structured_error(ctx: Ctx) -> None:
    r = ctx.client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
