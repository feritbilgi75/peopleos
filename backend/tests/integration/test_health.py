"""FR-PLAT-007 / QA-REL-001: liveness vs readiness under a database outage."""

from sqlalchemy import create_engine

from app.core.db import build_session_factory
from tests.conftest import Ctx


def test_live_and_ready(ctx: Ctx) -> None:
    assert ctx.client.get("/health/live").json() == {"status": "ok"}
    r = ctx.client.get("/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"


def test_database_outage_flips_readiness_not_liveness(ctx: Ctx, monkeypatch) -> None:
    ctx.login("employee")
    container = ctx.client.app.state.container
    # Port 1 on loopback: connection refused immediately (simulated outage).
    dead = create_engine(
        "postgresql+psycopg://peopleos@127.0.0.1:1/none", connect_args={"connect_timeout": 1}
    )
    monkeypatch.setattr(container, "engine", dead)
    monkeypatch.setattr(container, "session_factory", build_session_factory(dead))

    ready = ctx.client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json()["checks"]["database"] == "unreachable"
    assert ctx.client.get("/health/live").status_code == 200
    api = ctx.client.get("/api/v1/me")
    assert api.status_code == 503
    assert api.json()["error"]["code"] == "service_unavailable"
    assert "127.0.0.1" not in api.text and "psycopg" not in api.text
