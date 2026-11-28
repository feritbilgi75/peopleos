"""R8 / QA-PRIV-002: pay and bank values never reach logs, audit rows or error bodies.

One test drives the whole payroll flow with distinctive amounts, then searches every
log line, every audit row and every error response for them.
"""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.logging import JsonFormatter
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import HrDeduction, HrPayslip
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.modules.core_hr.payroll.service import PayrollService
from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role
from tests.conftest import EMAILS, Ctx

BASE = "/api/v1/hr/payroll"
SALARY = "987654.32"
BONUS = "12345.67"
DEDUCTION = "4321.09"
HUGE = "8888888.88"
BANK = domain.tr_iban("0001234567890123456789")


@pytest.fixture
def captured_logs() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("peopleos")
    old_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)


def _bank_request(ctx: Ctx) -> None:
    emp_id = ctx.employee_id("employee")
    p = Principal(
        user_id=ctx.user_id("employee"),
        email=EMAILS["employee"],
        display_name="Ayla",
        role=Role.EMPLOYEE,
        employee_id=emp_id,
        session_id=0,
    )
    with ctx.db() as db, db.begin():
        svc = PayrollService(
            PayrollRepository(db), AuditService(db, ctx.clock), ctx.clock, RequestMeta()
        )
        svc.request_bank_change(p, employee_id=emp_id, iban=BANK, holder_name="Ayla Demir")


def test_payroll_logs_contain_no_amounts(ctx: Ctx, captured_logs: io.StringIO) -> None:
    hr = ctx.as_role("hr_specialist")
    admin = ctx.as_role("hr_admin")
    emp = ctx.as_role("employee")
    mgr = ctx.as_role("manager")
    ayla = ctx.employee_id("employee")
    errors: list[str] = []

    def ok(r) -> dict:  # type: ignore[no-untyped-def]
        assert r.status_code < 300, r.text
        return r.json()

    def fail(r) -> None:  # type: ignore[no-untyped-def]
        assert r.status_code >= 400
        errors.append(r.text)

    pay = {
        "effective_from": "2026-11-01",
        "annual_base": SALARY,
        "pay_grade": "E3",
        "bonus_target_pct": "9.00",
        "reason": "Review",
    }
    ok(ctx.post(hr, f"{BASE}/employees/{ayla}/pay-changes", pay))
    ok(
        ctx.post(
            hr,
            f"{BASE}/bonuses",
            {"employee_id": ayla, "period": "2026-11", "amount": BONUS, "reason": "Award"},
        )
    )
    ded = {
        "employee_id": ayla,
        "kind": "advance",
        "monthly_amount": DEDUCTION,
        "start_period": "2026-11",
        "end_period": "2026-11",
    }
    ok(ctx.post(hr, f"{BASE}/deductions", ded))
    _bank_request(ctx)
    change = next(c for c in ok(hr.get("/api/v1/hr/bank-changes")) if c["employee_id"] == ayla)
    ok(ctx.post(admin, f"/api/v1/hr/bank-changes/{change['id']}/decide", {"decision": "approve"}))

    # Error paths: own pay change, bad amounts, negative net, IDOR, four eyes.
    selin = ctx.employee_id("hr_specialist")
    fail(ctx.post(hr, f"{BASE}/employees/{selin}/pay-changes", {**pay, "annual_base": HUGE}))
    fail(
        ctx.post(
            hr,
            f"{BASE}/bonuses",
            {"employee_id": ayla, "period": "2026-11", "amount": f"-{HUGE}", "reason": "x"},
        )
    )
    huge_ded = {**ded, "monthly_amount": HUGE, "kind": "garnishment"}
    ok(ctx.post(hr, f"{BASE}/deductions", huge_ded))
    run = ok(ctx.post(hr, f"{BASE}/runs", {"period": "2026-11"}))
    fail(ctx.post(hr, f"{BASE}/runs/{run['id']}/calculate"))  # negative net
    with ctx.db() as db, db.begin():
        db.query(HrDeduction).filter(HrDeduction.monthly_amount == Decimal(HUGE)).delete()
    run = ok(ctx.post(admin, f"{BASE}/runs/{run['id']}/calculate"))
    fail(ctx.post(admin, f"{BASE}/runs/{run['id']}/approve", {"version": run["version"]}))
    run = ok(ctx.post(hr, f"{BASE}/runs/{run['id']}/calculate"))
    ok(ctx.post(admin, f"{BASE}/runs/{run['id']}/approve", {"version": run["version"]}))
    ok(hr.get(f"{BASE}/runs/{run['id']}"))
    ok(admin.get(f"{BASE}/runs/{run['id']}/statutory-report"))
    admin.get(f"{BASE}/runs/{run['id']}/statutory-report?format=csv")
    mine = ok(emp.get(f"{BASE}/payslips/me"))[0]
    slip = ok(emp.get(f"{BASE}/payslips/{mine['id']}"))
    fail(mgr.get(f"{BASE}/payslips/{mine['id']}"))
    fail(mgr.get(f"{BASE}/employees/{ayla}/pay-history"))

    with ctx.db() as db:
        net = str(db.execute(select(HrPayslip.net).where(HrPayslip.id == mine["id"])).scalar_one())
        audit_rows = db.execute(select(AuditEventRow)).scalars().all()
    assert slip["net"] == net

    secrets = [
        SALARY,
        BONUS,
        DEDUCTION,
        HUGE,
        net,
        BANK,
        BANK[4:],
        slip["gross"],
        slip["income_tax"],
    ]
    logs = captured_logs.getvalue()
    assert '"path": "/api/v1/hr/payroll/runs' in logs  # logging did happen
    audit_text = "\n".join(
        json.dumps({"t": r.event_type, "target": r.target, "details": r.details})
        for r in audit_rows
    )
    assert "hr.pay.changed" in audit_text and "hr.payroll.approved" in audit_text
    assert len(errors) == 6
    for secret in secrets:
        assert secret not in logs, f"log leaks {secret}"
        assert secret not in audit_text, f"audit leaks {secret}"
        for body in errors:
            assert secret not in body, f"error body leaks {secret}"
