"""QA-OBS-001 / QA-OBS-002: request ids and metrics."""

from tests.conftest import Ctx


def test_request_id_generated_and_propagated(ctx: Ctx) -> None:
    generated = ctx.client.get("/health/live").headers["X-Request-ID"]
    assert len(generated) == 32
    r = ctx.client.get("/health/live", headers={"X-Request-ID": "support-ticket-4711"})
    assert r.headers["X-Request-ID"] == "support-ticket-4711"
    # Header injection attempts are replaced, not echoed.
    bad = ctx.client.get("/health/live", headers={"X-Request-ID": "x" * 3})
    assert bad.headers["X-Request-ID"] != "xxx"


def test_error_body_carries_request_id(ctx: Ctx) -> None:
    r = ctx.client.get("/api/v1/me", headers={"X-Request-ID": "trace-12345678"})
    assert r.status_code == 401
    assert r.json()["error"]["request_id"] == "trace-12345678"


def test_metrics_requires_admin(ctx: Ctx) -> None:
    assert ctx.client.get("/api/v1/system/metrics").status_code == 401
    ctx.login("employee")
    assert ctx.client.get("/api/v1/system/metrics").status_code == 403
    admin = ctx.login("system_admin", ctx.new_client())
    snap = admin.get("/api/v1/system/metrics").json()
    me = snap["routes"]["GET /api/v1/system/metrics"]
    assert me["requests"] >= 1 and len(me["latency_histogram"]) == len(snap["buckets_ms"])
