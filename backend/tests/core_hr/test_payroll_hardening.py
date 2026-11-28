"""Payroll hardening found by the Module 1 audit: self enrolment, locked-period pay changes,
double submission and deletion of bonuses and deductions."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.core_hr.payroll.models import HrBonus, HrDeduction
from tests.conftest import Ctx
from tests.core_hr.test_payroll_api import approve, audit, calculate, new_run
from tests.core_hr.test_payroll_benefits import PLAN

BASE = "/api/v1/hr/payroll"


def _self_denials(ctx: Ctx) -> int:
    return len([e for e in audit(ctx, "access.denied") if e.details.get("reason") == "self_change"])


def _bonus(ctx: Ctx, **over: object) -> dict:
    return {
        "employee_id": ctx.employee_id("employee"),
        "period": "2026-11",
        "amount": "1500.00",
        "reason": "Spot award",
        **over,
    }


def _deduction(ctx: Ctx, **over: object) -> dict:
    return {
        "employee_id": ctx.employee_id("employee"),
        "kind": "union_fee",
        "monthly_amount": "250.00",
        "start_period": "2026-11",
        **over,
    }


# --- finding 1: enrolling or ending your own benefit --------------------------


def test_hr_cannot_enrol_self_in_a_benefit_plan(ctx: Ctx, hr_specialist: TestClient) -> None:
    selin = ctx.employee_id("hr_specialist")
    plan = ctx.post(hr_specialist, f"{BASE}/benefit-plans", PLAN).json()
    body = {"employee_id": selin, "plan_id": plan["id"], "start_period": "2026-12"}
    r = ctx.post(hr_specialist, f"{BASE}/enrollments", body)
    assert r.status_code == 403
    assert _self_denials(ctx) == 1  # committed before the 403
    mine = hr_specialist.get(f"{BASE}/employees/{selin}/benefits").json()
    assert plan["id"] not in [b["plan_id"] for b in mine]


def test_hr_cannot_end_own_enrolment(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    selin = ctx.employee_id("hr_specialist")
    plan = ctx.post(hr_admin, f"{BASE}/benefit-plans", PLAN).json()
    body = {"employee_id": selin, "plan_id": plan["id"], "start_period": "2026-12"}
    enrolment = ctx.post(hr_admin, f"{BASE}/enrollments", body).json()  # someone else enrols her
    r = ctx.post(
        hr_specialist, f"{BASE}/enrollments/{enrolment['id']}/end", {"end_period": "2027-01"}
    )
    assert r.status_code == 403
    assert _self_denials(ctx) == 1
    mine = hr_admin.get(f"{BASE}/employees/{selin}/benefits").json()
    assert [b["end_period"] for b in mine if b["id"] == enrolment["id"]] == [None]


# --- finding 2: pay change into a locked period -------------------------------


def test_pay_change_reaching_an_approved_period_is_refused(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    body = {
        "effective_from": "2026-10-15",  # 2026-10 is approved in the seed
        "annual_base": "700000.00",
        "pay_grade": "E3",
        "bonus_target_pct": "10.00",
        "reason": "Backdated",
    }
    before = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()["changes"]
    r = ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "period_locked"
    after = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()["changes"]
    assert len(after) == len(before)
    # The first open period is still fine.
    ok = ctx.post(
        hr_specialist,
        f"{BASE}/employees/{ayla}/pay-changes",
        {**body, "effective_from": "2026-11-01"},
    )
    assert ok.status_code == 201


# --- finding 3: double submission and deletion --------------------------------


def test_same_bonus_twice_is_a_conflict(ctx: Ctx, hr_specialist: TestClient) -> None:
    body = _bonus(ctx)
    assert ctx.post(hr_specialist, f"{BASE}/bonuses", body).status_code == 201
    again = ctx.post(hr_specialist, f"{BASE}/bonuses", body)
    assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate"
    # A different amount or reason is a different bonus.
    assert (
        ctx.post(hr_specialist, f"{BASE}/bonuses", _bonus(ctx, amount="1600.00")).status_code == 201
    )
    assert (
        ctx.post(hr_specialist, f"{BASE}/bonuses", _bonus(ctx, reason="Other")).status_code == 201
    )
    with ctx.db() as db:
        assert db.execute(select(func.count()).select_from(HrBonus)).scalar_one() >= 3


def test_same_deduction_twice_is_a_conflict(ctx: Ctx, hr_specialist: TestClient) -> None:
    body = _deduction(ctx)
    assert ctx.post(hr_specialist, f"{BASE}/deductions", body).status_code == 201
    again = ctx.post(hr_specialist, f"{BASE}/deductions", body)
    assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate"
    ended = _deduction(ctx, end_period="2027-02")
    assert ctx.post(hr_specialist, f"{BASE}/deductions", ended).status_code == 201
    again = ctx.post(hr_specialist, f"{BASE}/deductions", ended)
    assert again.status_code == 409 and again.json()["error"]["code"] == "duplicate"


def test_bonus_can_be_deleted_until_the_run_is_approved(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    bonus = ctx.post(hr_specialist, f"{BASE}/bonuses", _bonus(ctx)).json()
    r = hr_specialist.delete(f"{BASE}/bonuses/{bonus['id']}", headers=ctx.csrf(hr_specialist))
    assert r.status_code == 204
    history = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()
    assert history["bonuses"] == [] or bonus["id"] not in [b["id"] for b in history["bonuses"]]
    gone = hr_specialist.delete(f"{BASE}/bonuses/{bonus['id']}", headers=ctx.csrf(hr_specialist))
    assert gone.status_code == 404
    event = audit(ctx, "hr.bonus.deleted")[-1]
    assert event.details == {"bonus_id": bonus["id"], "period": "2026-11"}  # no amount, no reason
    # After approval the same delete is refused and the row stays.
    kept = ctx.post(hr_specialist, f"{BASE}/bonuses", _bonus(ctx, reason="Kept")).json()
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    assert approve(ctx, hr_admin, run).status_code == 200
    locked = hr_specialist.delete(f"{BASE}/bonuses/{kept['id']}", headers=ctx.csrf(hr_specialist))
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "period_locked"
    with ctx.db() as db:
        assert db.get(HrBonus, kept["id"]) is not None


def test_deduction_can_be_deleted_until_the_run_is_approved(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    first = ctx.post(hr_specialist, f"{BASE}/deductions", _deduction(ctx)).json()
    r = hr_specialist.delete(f"{BASE}/deductions/{first['id']}", headers=ctx.csrf(hr_specialist))
    assert r.status_code == 204
    gone = hr_specialist.delete(f"{BASE}/deductions/{first['id']}", headers=ctx.csrf(hr_specialist))
    assert gone.status_code == 404
    event = audit(ctx, "hr.deduction.deleted")[-1]
    assert event.details == {"deduction_id": first["id"]}  # no amount
    kept = ctx.post(hr_specialist, f"{BASE}/deductions", _deduction(ctx)).json()
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    assert approve(ctx, hr_admin, run).status_code == 200
    locked = hr_specialist.delete(
        f"{BASE}/deductions/{kept['id']}", headers=ctx.csrf(hr_specialist)
    )
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "period_locked"
    with ctx.db() as db:
        assert db.get(HrDeduction, kept["id"]) is not None


def test_delete_needs_csrf_and_payroll_manage(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient
) -> None:
    bonus = ctx.post(hr_specialist, f"{BASE}/bonuses", _bonus(ctx)).json()
    ded = ctx.post(hr_specialist, f"{BASE}/deductions", _deduction(ctx)).json()
    for path in (f"{BASE}/bonuses/{bonus['id']}", f"{BASE}/deductions/{ded['id']}"):
        no_csrf = hr_specialist.delete(path)
        assert no_csrf.status_code == 403 and no_csrf.json()["error"]["code"] == "csrf_failed"
        assert employee.delete(path, headers=ctx.csrf(employee)).status_code == 403
    with ctx.db() as db:
        assert db.get(HrBonus, bonus["id"]) is not None
        assert db.get(HrDeduction, ded["id"]) is not None


def test_hr_cannot_delete_own_bonus_or_deduction(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    selin = ctx.employee_id("hr_specialist")
    bonus = ctx.post(hr_admin, f"{BASE}/bonuses", _bonus(ctx, employee_id=selin)).json()
    ded = ctx.post(hr_admin, f"{BASE}/deductions", _deduction(ctx, employee_id=selin)).json()
    r1 = hr_specialist.delete(f"{BASE}/bonuses/{bonus['id']}", headers=ctx.csrf(hr_specialist))
    r2 = hr_specialist.delete(f"{BASE}/deductions/{ded['id']}", headers=ctx.csrf(hr_specialist))
    assert r1.status_code == 403 and r2.status_code == 403
    assert _self_denials(ctx) == 2  # committed before the 403
    with ctx.db() as db:
        assert db.get(HrBonus, bonus["id"]) is not None
        assert db.get(HrDeduction, ded["id"]) is not None
