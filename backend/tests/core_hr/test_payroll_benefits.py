"""Benefit plans and enrolments (plan 3.4)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

BASE = "/api/v1/hr/payroll"
PLAN = {
    "code": "GYM",
    "name": "Gym membership",
    "kind": "health",
    "monthly_value": "800.00",
    "employer_cost": "800.00",
    "taxable": False,
}


def _last_event(ctx: Ctx, event_type: str) -> AuditEventRow:
    with ctx.db() as db:
        return db.execute(
            select(AuditEventRow)
            .where(AuditEventRow.event_type == event_type)
            .order_by(AuditEventRow.id.desc())
            .limit(1)
        ).scalar_one()


def test_plan_create_update_and_unique_code(ctx: Ctx, hr_specialist: TestClient) -> None:
    r = ctx.post(hr_specialist, f"{BASE}/benefit-plans", PLAN)
    assert r.status_code == 201, r.text
    plan = r.json()
    dup = ctx.post(hr_specialist, f"{BASE}/benefit-plans", PLAN)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "code_taken"
    r = hr_specialist.patch(
        f"{BASE}/benefit-plans/{plan['id']}",
        json={"monthly_value": "900.00", "active": False},
        headers=ctx.csrf(hr_specialist),
    )
    assert r.status_code == 200 and r.json()["active"] is False
    event = _last_event(ctx, "hr.benefit_plan.updated")
    assert event.details == {"fields": ["active", "monthly_value"]}  # names, never values
    codes = [p["code"] for p in hr_specialist.get(f"{BASE}/benefit-plans").json()]
    assert {"MEAL", "TRANSPORT", "HEALTH", "PENSION", "GYM"} <= set(codes)


def test_enrol_and_leave(ctx: Ctx, hr_specialist: TestClient, employee: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    plan = ctx.post(hr_specialist, f"{BASE}/benefit-plans", PLAN).json()
    body = {"employee_id": ayla, "plan_id": plan["id"], "start_period": "2026-12"}
    r = ctx.post(hr_specialist, f"{BASE}/enrollments", body)
    assert r.status_code == 201, r.text
    enrolment = r.json()
    dup = ctx.post(hr_specialist, f"{BASE}/enrollments", body)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "already_enrolled"
    mine = employee.get(f"{BASE}/employees/{ayla}/benefits").json()
    assert "GYM" in [b["plan_code"] for b in mine]
    early = ctx.post(
        hr_specialist, f"{BASE}/enrollments/{enrolment['id']}/end", {"end_period": "2026-11"}
    )
    assert early.status_code == 422
    end = ctx.post(
        hr_specialist, f"{BASE}/enrollments/{enrolment['id']}/end", {"end_period": "2027-06"}
    )
    assert end.status_code == 200 and end.json()["end_period"] == "2027-06"
    again = ctx.post(
        hr_specialist, f"{BASE}/enrollments/{enrolment['id']}/end", {"end_period": "2027-07"}
    )
    assert again.status_code == 409
    # After leaving, a new open enrolment is allowed.
    assert (
        ctx.post(
            hr_specialist, f"{BASE}/enrollments", {**body, "start_period": "2027-08"}
        ).status_code
        == 201
    )


def test_inactive_plan_refuses_enrolment(ctx: Ctx, hr_specialist: TestClient) -> None:
    plan = ctx.post(hr_specialist, f"{BASE}/benefit-plans", PLAN).json()
    hr_specialist.patch(
        f"{BASE}/benefit-plans/{plan['id']}",
        json={"active": False},
        headers=ctx.csrf(hr_specialist),
    )
    body = {
        "employee_id": ctx.employee_id("employee"),
        "plan_id": plan["id"],
        "start_period": "2026-12",
    }
    r = ctx.post(hr_specialist, f"{BASE}/enrollments", body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_inactive"


def test_benefits_self_or_hr(ctx: Ctx, employee: TestClient) -> None:
    other = ctx.employee_id("manager")
    assert employee.get(f"{BASE}/employees/{other}/benefits").status_code == 403
    assert _last_event(ctx, "access.denied").details == {"reason": "not_self_or_hr"}


def test_employee_cannot_manage_plans(ctx: Ctx, employee: TestClient) -> None:
    assert employee.get(f"{BASE}/benefit-plans").status_code == 403
    assert ctx.post(employee, f"{BASE}/benefit-plans", PLAN).status_code == 403
