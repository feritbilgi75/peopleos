"""Payroll API: runs, four eyes, locking, payslip access and the statutory report (plan 3.4).

The seed holds twelve approved runs, 2025-11 to 2026-10. The frozen clock is 24 Nov 2026,
so these tests create and calculate the 2026-11 run themselves.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal as D

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import delete, func, select, update

from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import (
    HrBenefitEnrollment,
    HrBonus,
    HrDeduction,
    HrPayrollRun,
    HrPayslip,
)
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

BASE = "/api/v1/hr/payroll"


def audit(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def new_run(ctx: Ctx, c: TestClient, period: str = "2026-11") -> dict:
    r = ctx.post(c, f"{BASE}/runs", {"period": period})
    assert r.status_code == 201, r.text
    return r.json()


def calculate(ctx: Ctx, c: TestClient, run_id: int) -> dict:
    r = ctx.post(c, f"{BASE}/runs/{run_id}/calculate")
    assert r.status_code == 200, r.text
    return r.json()


def approve(ctx: Ctx, c: TestClient, run: dict) -> Response:
    return ctx.post(c, f"{BASE}/runs/{run['id']}/approve", {"version": run["version"]})


def payslip_id(ctx: Ctx, run_id: int, employee_id: int) -> int:
    with ctx.db() as db:
        return db.execute(
            select(HrPayslip.id).where(
                HrPayslip.run_id == run_id, HrPayslip.employee_id == employee_id
            )
        ).scalar_one()


# --- pay changes --------------------------------------------------------------


def test_pay_change_updates_current_compensation_and_keeps_history(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    before = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()["changes"]
    body = {
        "effective_from": "2026-11-01",
        "annual_base": "777000.00",
        "pay_grade": "E3",
        "bonus_target_pct": "10.00",
        "reason": "Promotion",
    }
    r = ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", body)
    assert r.status_code == 201, r.text
    after = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()["changes"]
    assert len(after) == len(before) + 1
    assert after[0]["annual_base"] == "777000.00"
    assert [c["id"] for c in after[1:]] == [c["id"] for c in before]  # history kept
    comp = hr_specialist.get(f"/api/v1/directory/employees/{ayla}/compensation").json()
    assert comp["annual_base"] == "777000.00"
    assert comp["effective_from"] == "2026-11-01"
    event = audit(ctx, "hr.pay.changed")[-1]
    assert "777000" not in str(event.details)


def test_future_pay_change_does_not_touch_current_pay(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        current = db.get(HrCompensation, ayla)
        assert current is not None
        old = current.annual_base
    body = {
        "effective_from": "2027-03-01",
        "annual_base": "999000.00",
        "pay_grade": "E3",
        "bonus_target_pct": "8.00",
        "reason": "Planned raise",
    }
    assert ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", body).status_code == 201
    with ctx.db() as db:
        current = db.get(HrCompensation, ayla)
        assert current is not None
        assert current.annual_base == old


def test_pay_change_before_hire_date_rejected(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    body = {
        "effective_from": "2000-01-01",
        "annual_base": "500000.00",
        "pay_grade": "E1",
        "bonus_target_pct": "8.00",
        "reason": "x",
    }
    r = ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "before_hire"


def test_hr_cannot_change_own_pay(ctx: Ctx, hr_specialist: TestClient) -> None:
    selin = ctx.employee_id("hr_specialist")
    body = {
        "effective_from": "2026-11-01",
        "annual_base": "5000000.00",
        "pay_grade": "E5",
        "bonus_target_pct": "50.00",
        "reason": "Self raise",
    }
    r = ctx.post(hr_specialist, f"{BASE}/employees/{selin}/pay-changes", body)
    assert r.status_code == 403
    bonus = {"employee_id": selin, "period": "2026-11", "amount": "1000.00", "reason": "x"}
    assert ctx.post(hr_specialist, f"{BASE}/bonuses", bonus).status_code == 403
    deduction = {
        "employee_id": selin,
        "kind": "other",
        "monthly_amount": "1.00",
        "start_period": "2026-11",
    }
    assert ctx.post(hr_specialist, f"{BASE}/deductions", deduction).status_code == 403
    denials = [e for e in audit(ctx, "access.denied") if e.details.get("reason") == "self_change"]
    assert len(denials) == 3  # committed before the 403


def test_pay_history_self_or_hr_only(
    ctx: Ctx, employee: TestClient, manager: TestClient, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    mert = ctx.employee_id("manager")
    assert employee.get(f"{BASE}/employees/{ayla}/pay-history").status_code == 200
    assert employee.get(f"{BASE}/employees/{mert}/pay-history").status_code == 403
    assert manager.get(f"{BASE}/employees/{ayla}/pay-history").status_code == 403  # report
    reads = len(audit(ctx, "data.sensitive_read"))
    assert hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").status_code == 200
    assert len(audit(ctx, "data.sensitive_read")) == reads + 1


# --- runs -------------------------------------------------------------------


def test_run_calculation_creates_one_payslip_per_active_employee(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    assert run["status"] == "calculated" and run["version"] == 1
    with ctx.db() as db:
        employees = db.execute(select(HrEmployee)).scalars().all()
        paid = [
            e for e in employees if domain.is_paid_in(e.hire_date, e.termination_date, "2026-11")
        ]
        slips = db.execute(select(HrPayslip).where(HrPayslip.run_id == run["id"])).scalars().all()
    assert run["employee_count"] == len(paid) == len(slips) > 0
    assert len({s.employee_id for s in slips}) == len(slips)
    assert D(run["total_net"]) == sum(s.net for s in slips)
    assert D(run["total_gross"]) == sum(s.gross for s in slips)


def test_recalculation_is_idempotent_and_bumps_version(ctx: Ctx, hr_specialist: TestClient) -> None:
    run_id = new_run(ctx, hr_specialist)["id"]
    first = calculate(ctx, hr_specialist, run_id)
    second = calculate(ctx, hr_specialist, run_id)
    assert second["version"] == first["version"] + 1
    for key in ("employee_count", "total_gross", "total_net", "total_employer_cost"):
        assert second[key] == first[key]
    with ctx.db() as db:
        count = db.execute(
            select(func.count()).select_from(HrPayslip).where(HrPayslip.run_id == run_id)
        ).scalar_one()
    assert count == first["employee_count"]


def test_terminated_employee_excluded_after_termination(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    with ctx.db() as db, db.begin():
        ids = (
            db.execute(select(HrEmployee.id).order_by(HrEmployee.id.desc()).limit(2))
            .scalars()
            .all()
        )
        left_before, left_during = ids
        # Leaves on the first day: the period does not start before it, so not paid.
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == left_before)
            .values(status="terminated", termination_date=date(2026, 11, 1))
        )
        # Leaves mid-month: the period started before, so still paid for November.
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == left_during)
            .values(status="terminated", termination_date=date(2026, 11, 15))
        )
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    detail = hr_specialist.get(f"{BASE}/runs/{run['id']}").json()
    paid = {p["employee_id"] for p in detail["payslips"]}
    assert left_before not in paid
    assert left_during in paid


def test_create_run_twice_returns_409(ctx: Ctx, hr_specialist: TestClient) -> None:
    new_run(ctx, hr_specialist)
    r = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2026-11"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_exists"
    seeded = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2026-03"})
    assert seeded.json()["error"]["code"] == "run_exists"
    with ctx.db() as db:
        assert (
            db.execute(
                select(func.count())
                .select_from(HrPayrollRun)
                .where(HrPayrollRun.period == "2026-11")
            ).scalar_one()
            == 1
        )


def test_bad_period_rejected(ctx: Ctx, hr_specialist: TestClient) -> None:
    for period in ("2026-13", "26-11", "2026-1", "x"):
        assert ctx.post(hr_specialist, f"{BASE}/runs", {"period": period}).status_code == 422


def test_calculator_cannot_approve_own_run(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    # Demo flow: the specialist calculates, the admin approves.
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    # The admin recalculates; now the admin is the calculator and may not approve.
    run = calculate(ctx, hr_admin, run["id"])
    r = approve(ctx, hr_admin, run)
    assert r.status_code == 403
    denial = audit(ctx, "access.denied")[-1]
    assert denial.details == {"reason": "self_approval"}
    assert denial.target == f"payroll_run:{run['id']}"
    # The specialist recalculates; the admin may approve again.
    run = calculate(ctx, hr_specialist, run["id"])
    r = approve(ctx, hr_admin, run)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    assert audit(ctx, "hr.payroll.approved")


def test_specialist_has_no_approve_permission(ctx: Ctx, hr_specialist: TestClient) -> None:
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    assert approve(ctx, hr_specialist, run).status_code == 403


def test_approve_needs_the_reviewed_version(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    run_id = new_run(ctx, hr_specialist)["id"]
    reviewed = calculate(ctx, hr_specialist, run_id)
    latest = calculate(ctx, hr_specialist, run_id)
    r = approve(ctx, hr_admin, reviewed)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "version_mismatch"
    assert approve(ctx, hr_admin, latest).status_code == 200


def test_approve_before_calculation_rejected(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    run = new_run(ctx, hr_specialist)
    r = ctx.post(hr_admin, f"{BASE}/runs/{run['id']}/approve", {"version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_calculated"


def test_approved_run_is_locked(ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    bonus = {"employee_id": ayla, "period": "2026-11", "amount": "1500.00", "reason": "Spot award"}
    assert ctx.post(hr_specialist, f"{BASE}/bonuses", bonus).status_code == 201
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    assert approve(ctx, hr_admin, run).status_code == 200
    with ctx.db() as db:
        before = sorted(
            (s.employee_id, s.net)
            for s in db.execute(select(HrPayslip).where(HrPayslip.run_id == run["id"])).scalars()
        )
    again = ctx.post(hr_specialist, f"{BASE}/runs/{run['id']}/calculate")
    assert again.status_code == 409 and again.json()["error"]["code"] == "run_locked"
    assert approve(ctx, hr_admin, run).status_code == 409
    late = ctx.post(hr_specialist, f"{BASE}/bonuses", {**bonus, "reason": "Late"})
    assert late.status_code == 409 and late.json()["error"]["code"] == "run_locked"
    history = hr_specialist.get(f"{BASE}/employees/{ayla}/pay-history").json()
    assert [b["locked"] for b in history["bonuses"] if b["period"] == "2026-11"] == [True]
    with ctx.db() as db:
        after = sorted(
            (s.employee_id, s.net)
            for s in db.execute(select(HrPayslip).where(HrPayslip.run_id == run["id"])).scalars()
        )
    assert after == before


def test_runs_approved_in_period_order(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    nov = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist, "2026-11")["id"])
    dec = new_run(ctx, hr_specialist, "2026-12")
    r = ctx.post(hr_specialist, f"{BASE}/runs/{dec['id']}/calculate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "previous_run_open"
    assert approve(ctx, hr_admin, nov).status_code == 200
    dec = calculate(ctx, hr_specialist, dec["id"])
    assert approve(ctx, hr_admin, dec).status_code == 200
    # A new year starts its own order; an earlier month after a later one is refused.
    new_run(ctx, hr_specialist, "2027-02")
    r = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2027-01"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "later_run_exists"


def test_cumulative_tax_uses_earlier_approved_months(ctx: Ctx, hr_specialist: TestClient) -> None:
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    with ctx.db() as db:
        slips = db.execute(select(HrPayslip).where(HrPayslip.run_id == run["id"])).scalars().all()
        top = max(slips, key=lambda s: s.taxable_base)
        earlier = db.execute(
            select(func.count())
            .select_from(HrPayslip)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(HrPayslip.employee_id == top.employee_id, HrPayrollRun.period.like("2026-%"))
        ).scalar_one()
    assert earlier == 11  # January to November
    # By November the top earner sits above the first bracket: rate above 15%.
    assert top.income_tax > top.taxable_base * D("0.15")


def test_negative_net_keeps_run_draft(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    body = {
        "employee_id": ayla,
        "kind": "garnishment",
        "monthly_amount": "9999999.00",
        "start_period": "2026-11",
        "end_period": "2026-11",
    }
    assert ctx.post(hr_specialist, f"{BASE}/deductions", body).status_code == 201
    run = new_run(ctx, hr_specialist)
    r = ctx.post(hr_specialist, f"{BASE}/runs/{run['id']}/calculate")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "negative_net"
    assert "9999999" not in r.text
    assert hr_specialist.get(f"{BASE}/runs/{run['id']}").json()["status"] == "draft"


def test_hand_worked_payslip_matches_api_to_the_cent(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():  # a clean slate for January 2027
        db.execute(delete(HrDeduction).where(HrDeduction.employee_id == ayla))
        db.execute(
            update(HrBenefitEnrollment)
            .where(HrBenefitEnrollment.employee_id == ayla)
            .values(end_period="2026-12")
        )
    pay = {
        "effective_from": "2027-01-01",
        "annual_base": "600000.00",
        "pay_grade": "E2",
        "bonus_target_pct": "8.00",
        "reason": "Review",
    }
    assert ctx.post(hr_specialist, f"{BASE}/employees/{ayla}/pay-changes", pay).status_code == 201
    bonus = {"employee_id": ayla, "period": "2027-01", "amount": "5000.00", "reason": "Award"}
    assert ctx.post(hr_specialist, f"{BASE}/bonuses", bonus).status_code == 201
    union = {
        "employee_id": ayla,
        "kind": "union_fee",
        "monthly_amount": "300.00",
        "start_period": "2027-01",
        "end_period": "2027-01",
    }
    assert ctx.post(hr_specialist, f"{BASE}/deductions", union).status_code == 201
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist, "2027-01")["id"])
    assert approve(ctx, hr_admin, run).status_code == 200
    slip = employee.get(f"{BASE}/payslips/{payslip_id(ctx, run['id'], ayla)}").json()
    # Hand-worked: base 50,000; gross 55,000; SSI 7,700; unemployment 550;
    # taxable 46,750; tax 15% = 7,012.50; stamp 0.759% = 417.45; union fee 300.
    assert slip["gross"] == "55000.00"
    assert slip["employee_ssi"] == "7700.00"
    assert slip["employee_unemployment"] == "550.00"
    assert slip["taxable_base"] == "46750.00"
    assert slip["income_tax"] == "7012.50"
    assert slip["stamp_tax"] == "417.45"
    assert slip["other_deductions"] == "300.00"
    assert slip["net"] == "39020.05"
    # Employer: 55,000 + 8,525 (15.5%) + 1,100 (2%) = 64,625.
    assert slip["employer_cost"] == "64625.00"
    assert {ln["code"] for ln in slip["lines"]} >= {"BASE", "BONUS", "INCOME_TAX", "DED_UNION_FEE"}


# --- payslip access -----------------------------------------------------------


def test_employee_sees_only_own_approved_payslips(
    ctx: Ctx, employee: TestClient, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    mine = employee.get(f"{BASE}/payslips/me").json()
    assert len(mine) == 12  # seeded approved runs
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    draft_id = payslip_id(ctx, run["id"], ayla)
    assert employee.get(f"{BASE}/payslips/{draft_id}").status_code == 404  # not yet approved
    assert len(employee.get(f"{BASE}/payslips/me").json()) == 12
    assert approve(ctx, hr_admin, run).status_code == 200
    assert employee.get(f"{BASE}/payslips/{draft_id}").status_code == 200
    assert employee.get(f"{BASE}/payslips/me").json()[0]["period"] == "2026-11"
    # IDOR: another person's payslip id is refused and audited.
    other = payslip_id(ctx, run["id"], ctx.employee_id("manager"))
    r = employee.get(f"{BASE}/payslips/{other}")
    assert r.status_code == 403
    assert "net" not in r.json().get("error", {})
    denial = audit(ctx, "access.denied")[-1]
    assert denial.target == f"payslip:{other}"
    assert employee.get(f"{BASE}/payslips/999999").status_code == 404


def test_manager_denied_report_payslip_and_audited(ctx: Ctx, manager: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        slip = db.execute(
            select(HrPayslip.id).where(HrPayslip.employee_id == ayla).limit(1)
        ).scalar_one()
    r = manager.get(f"{BASE}/payslips/{slip}")
    assert r.status_code == 403
    denial = audit(ctx, "access.denied")[-1]
    assert denial.details == {"reason": "not_owner_or_payroll"}
    assert denial.target == f"payslip:{slip}"
    assert manager.get(f"{BASE}/runs").status_code == 403
    assert manager.get(f"{BASE}/employees/{ayla}/benefits").status_code == 403


def test_hr_payslip_read_is_a_sensitive_read(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        slip = db.execute(
            select(HrPayslip.id).where(HrPayslip.employee_id == ayla).limit(1)
        ).scalar_one()
    before = len(audit(ctx, "data.sensitive_read"))
    body = hr_specialist.get(f"{BASE}/payslips/{slip}").json()
    assert body["bank_account"].startswith("**** ")
    assert len(audit(ctx, "data.sensitive_read")) == before + 1


def test_writes_need_csrf(ctx: Ctx, hr_specialist: TestClient) -> None:
    r = hr_specialist.post(f"{BASE}/runs", json={"period": "2026-11"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


def test_unknown_fields_rejected(ctx: Ctx, hr_specialist: TestClient) -> None:
    r = ctx.post(hr_specialist, f"{BASE}/runs", {"period": "2026-11", "status": "approved"})
    assert r.status_code == 422


# --- statutory report ---------------------------------------------------------


def _seeded_run(ctx: Ctx, period: str = "2026-10") -> int:
    with ctx.db() as db:
        return db.execute(select(HrPayrollRun.id).where(HrPayrollRun.period == period)).scalar_one()


def test_statutory_report_totals_equal_payslip_sums(ctx: Ctx, hr_admin: TestClient) -> None:
    run_id = _seeded_run(ctx)
    report = hr_admin.get(f"{BASE}/runs/{run_id}/statutory-report").json()
    rows, total = report["rows"][:-1], report["rows"][-1]
    assert total["department_id"] is None
    with ctx.db() as db:
        slips = db.execute(select(HrPayslip).where(HrPayslip.run_id == run_id)).scalars().all()
        run = db.get(HrPayrollRun, run_id)
        assert run is not None
    assert total["headcount"] == len(slips) == sum(r["headcount"] for r in rows)
    for col in domain.REPORT_COLUMNS[1:]:
        assert D(total[col]) == sum(D(r[col]) for r in rows), col
        assert D(total[col]) == sum(getattr(s, col) for s in slips), col
    assert D(total["gross"]) == run.total_gross
    assert D(total["net"]) == run.total_net


def test_statutory_report_csv_download_is_audited(ctx: Ctx, hr_admin: TestClient) -> None:
    run_id = _seeded_run(ctx)
    with ctx.db() as db, db.begin():  # a hostile department name must not run as a formula
        db.execute(
            update(HrDepartment)
            .where(HrDepartment.code == "ENG")
            .values(name='=HYPERLINK("http://x.example","Engineering")')
        )
    r = hr_admin.get(f"{BASE}/runs/{run_id}/statutory-report?format=csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:3] == ["period", "department", "headcount"]
    eng = [row for row in rows if "HYPERLINK" in row[1]]
    assert eng and eng[0][1].startswith("'=")
    assert rows[-1][1] == "Total"
    json_total = hr_admin.get(f"{BASE}/runs/{run_id}/statutory-report").json()["rows"][-1]
    assert rows[-1][3] == json_total["gross"]
    event = audit(ctx, "hr.payroll.report_exported")[-1]
    assert event.details == {"format": "csv", "period": "2026-10"}


def test_statutory_report_needs_approved_run_and_report_permission(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    run = new_run(ctx, hr_specialist)
    r = hr_admin.get(f"{BASE}/runs/{run['id']}/statutory-report")
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_not_approved"
    assert hr_specialist.get(f"{BASE}/runs/{_seeded_run(ctx)}/statutory-report").status_code == 403


# --- bonuses ------------------------------------------------------------------


def test_bonus_is_linked_to_the_run_that_uses_it(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    body = {"employee_id": ayla, "period": "2026-11", "amount": "2500.00", "reason": "Award"}
    bonus = ctx.post(hr_specialist, f"{BASE}/bonuses", body).json()
    assert bonus["locked"] is False
    run = calculate(ctx, hr_specialist, new_run(ctx, hr_specialist)["id"])
    with ctx.db() as db:
        row = db.get(HrBonus, bonus["id"])
        assert row is not None and row.payroll_run_id == run["id"]
    slip = hr_specialist.get(f"{BASE}/payslips/{payslip_id(ctx, run['id'], ayla)}").json()
    assert "2500.00" in [ln["amount"] for ln in slip["lines"] if ln["code"] == "BONUS"]


def test_money_inputs_validated(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    for amount in ("0", "-5.25", "1.001", "12345678901234.00"):
        body = {"employee_id": ayla, "period": "2026-11", "amount": amount, "reason": "x"}
        r = ctx.post(hr_specialist, f"{BASE}/bonuses", body)
        assert r.status_code == 422, amount
        assert len(amount) < 4 or amount not in r.text  # the input is never echoed
