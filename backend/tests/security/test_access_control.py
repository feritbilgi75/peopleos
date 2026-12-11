"""QA-SEC-001 / QA-SEC-002 / QA-SEC-006."""

import re

from sqlalchemy import select

from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

# Sign-in and account activation run before any session exists (the one-time token or the
# password is the proof); tests/talent/test_lifecycle_activation.py covers activation.
PUBLIC = {"/health/live", "/health/ready", "/api/v1/auth/login", "/api/v1/auth/activate"}


def test_all_routes_require_auth(ctx: Ctx) -> None:
    """Enumerate the OpenAPI document so new routes are covered automatically."""
    paths = ctx.client.get("/api/openapi.json").json()["paths"]
    checked = 0
    for path, ops in paths.items():
        if path in PUBLIC:
            continue
        concrete = re.sub(r"\{[^}]+\}", "1", path)
        for method in ops:
            r = ctx.client.request(method.upper(), concrete)
            assert r.status_code in (401, 403), f"{method.upper()} {path} -> {r.status_code}"
            checked += 1
    assert checked >= 10


def test_employee_cannot_read_peer_compensation(ctx: Ctx) -> None:
    peer = ctx.employee_id("manager")
    ctx.login("employee")
    r = ctx.client.get(f"/api/v1/directory/employees/{peer}/compensation")
    assert r.status_code == 403
    body = r.text
    for leaked in ("annual_base", "pay_grade", "TRY", "bonus"):
        assert leaked not in body
    with ctx.db() as db:
        denied = (
            db.execute(select(AuditEventRow).where(AuditEventRow.event_type == "access.denied"))
            .scalars()
            .all()
        )
    assert len(denied) == 1
    assert denied[0].target == f"employee:{peer}:compensation"
    assert denied[0].actor_label == "ayla.demir@corvane.example"


def test_manager_cannot_read_report_compensation(ctx: Ctx) -> None:
    ctx.login("manager")
    r = ctx.client.get(f"/api/v1/directory/employees/{ctx.employee_id('employee')}/compensation")
    assert r.status_code == 403


def test_employee_reads_own_compensation_without_sensitive_read_event(ctx: Ctx) -> None:
    me = ctx.employee_id("employee")
    ctx.login("employee")
    r = ctx.client.get(f"/api/v1/directory/employees/{me}/compensation")
    assert r.status_code == 200 and r.json()["currency"] == "TRY"
    with ctx.db() as db:
        types = db.execute(select(AuditEventRow.event_type)).scalars().all()
    assert "data.sensitive_read" not in types


def test_hr_read_of_compensation_is_audited(ctx: Ctx) -> None:
    ctx.login("hr_specialist")
    target = ctx.employee_id("employee")
    assert ctx.client.get(f"/api/v1/directory/employees/{target}/compensation").status_code == 200
    with ctx.db() as db:
        ev = db.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "data.sensitive_read")
        ).scalar_one()
    assert ev.target == f"employee:{target}:compensation"
    assert "annual_base" not in str(ev.details)  # value itself never audited


def test_csrf_required_for_mutations(ctx: Ctx) -> None:
    ctx.login("employee")
    assert ctx.client.post("/api/v1/auth/logout").status_code == 403
    wrong = {ctx.settings.csrf_header_name: "not-the-cookie"}
    assert ctx.client.post("/api/v1/auth/logout", headers=wrong).status_code == 403
    assert ctx.client.get("/api/v1/me").status_code == 200  # session still alive
    assert ctx.client.post("/api/v1/auth/logout", headers=ctx.csrf()).status_code == 204


def test_role_cannot_be_escalated_via_login_payload(ctx: Ctx) -> None:
    r = ctx.client.post(
        "/api/v1/auth/login",
        json={
            "email": "ayla.demir@corvane.example",
            "password": "Correct-Horse-411",
            "role": "hr_admin",
        },
    )
    assert r.status_code == 200 and r.json()["role"] == "employee"
    assert ctx.client.get("/api/v1/audit/events").status_code == 403
