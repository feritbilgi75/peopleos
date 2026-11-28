"""Bank account changes (plan 3.5, tables owned by payroll): four eyes and IBAN masking.

ESS owns the request endpoint, so these tests request a change through the service.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.exceptions import Conflict
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import HrBankAccount, HrBankChange, HrPayslip
from app.modules.core_hr.payroll.repository import PayrollRepository
from app.modules.core_hr.payroll.service import PayrollService, Unprocessable
from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role
from tests.conftest import EMAILS, Ctx

NEW_IBAN = domain.tr_iban("0006100519786457841326")


def _request(ctx: Ctx, role: str, iban: str, holder: str | None = None) -> int:
    emp_id = ctx.employee_id(role)
    p = Principal(
        user_id=ctx.user_id(role),
        email=EMAILS[role],
        display_name=role,
        role=Role(role),
        employee_id=emp_id,
        session_id=0,
    )
    with ctx.db() as db, db.begin():
        svc = PayrollService(
            PayrollRepository(db), AuditService(db, ctx.clock), ctx.clock, RequestMeta()
        )
        emp = PayrollRepository(db).employee(emp_id)
        assert emp is not None
        row = svc.request_bank_change(
            p,
            employee_id=emp_id,
            iban=iban,
            holder_name=holder or f"{emp.first_name} {emp.last_name}",
        )
        return row.id


def _pending_of(ctx: Ctx, role: str) -> int:
    with ctx.db() as db:
        return db.execute(
            select(HrBankChange.id).where(
                HrBankChange.employee_id == ctx.employee_id(role), HrBankChange.status == "pending"
            )
        ).scalar_one()


def test_iban_checksum_validated(ctx: Ctx) -> None:
    broken = NEW_IBAN[:-1] + str((int(NEW_IBAN[-1]) + 1) % 10)
    for bad in (broken, "TR12", "DE89370400440532013000"):
        try:
            _request(ctx, "employee", bad)
        except Unprocessable as e:
            assert e.code == "iban_invalid"
        else:  # pragma: no cover - the assertion below explains the failure
            raise AssertionError(f"{bad} accepted")


def test_holder_name_must_match(ctx: Ctx) -> None:
    try:
        _request(ctx, "employee", NEW_IBAN, holder="Somebody Else")
    except Unprocessable as e:
        assert e.code == "holder_mismatch"
    else:  # pragma: no cover
        raise AssertionError("holder mismatch accepted")
    _request(ctx, "employee", NEW_IBAN.lower(), holder="  AYLA   demir ")  # case and spaces ignored


def test_only_one_pending_change(ctx: Ctx) -> None:
    _request(ctx, "employee", NEW_IBAN)
    try:
        _request(ctx, "employee", NEW_IBAN)
    except Conflict as e:
        assert e.code == "change_pending"
    else:  # pragma: no cover
        raise AssertionError("second pending change accepted")


def test_iban_always_masked_in_responses(ctx: Ctx, hr_specialist: TestClient) -> None:
    _request(ctx, "employee", NEW_IBAN)
    r = hr_specialist.get("/api/v1/hr/bank-changes")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 4  # three seeded and the new one
    with ctx.db() as db:
        full = [c.iban for c in db.execute(select(HrBankChange)).scalars()]
        full += [a.iban for a in db.execute(select(HrBankAccount)).scalars()]
    for iban in full:
        assert iban not in r.text
        assert iban[4:] not in r.text
    mine = next(x for x in rows if x["employee_id"] == ctx.employee_id("employee"))
    assert mine["iban_masked"] == domain.mask_iban(NEW_IBAN)
    assert mine["iban_masked"].endswith(f"{NEW_IBAN[-4:-2]} {NEW_IBAN[-2:]}")


def test_hr_cannot_approve_own_bank_change(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    selin_change = _pending_of(ctx, "hr_specialist")  # seeded for this demo
    url = f"/api/v1/hr/bank-changes/{selin_change}/decide"
    r = ctx.post(hr_specialist, url, {"decision": "approve"})
    assert r.status_code == 403
    with ctx.db() as db:
        denial = db.execute(
            select(AuditEventRow).order_by(AuditEventRow.id.desc()).limit(1)
        ).scalar_one()
        assert denial.event_type == "access.denied"
        assert denial.details == {"reason": "self_decision"}
        change = db.get(HrBankChange, selin_change)
        assert change is not None and change.status == "pending"
    r = ctx.post(hr_admin, url, {"decision": "approve", "note": "Checked"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    again = ctx.post(hr_admin, url, {"decision": "reject"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"


def test_bank_change_needs_hr_approval_before_payroll_uses_it(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        account = db.get(HrBankAccount, ayla)
        assert account is not None
        old_last4 = account.iban[-4:]
    assert old_last4 != NEW_IBAN[-4:]
    change_id = _request(ctx, "employee", NEW_IBAN)

    run = ctx.post(hr_specialist, "/api/v1/hr/payroll/runs", {"period": "2026-11"}).json()

    def last4() -> str | None:
        assert (
            ctx.post(hr_specialist, f"/api/v1/hr/payroll/runs/{run['id']}/calculate").status_code
            == 200
        )
        with ctx.db() as db:
            return db.execute(
                select(HrPayslip.bank_last4).where(
                    HrPayslip.run_id == run["id"], HrPayslip.employee_id == ayla
                )
            ).scalar_one()

    assert last4() == old_last4  # pending: payroll still pays the old account
    r = ctx.post(
        hr_specialist, f"/api/v1/hr/bank-changes/{change_id}/decide", {"decision": "approve"}
    )
    assert r.status_code == 200, r.text
    assert last4() == NEW_IBAN[-4:]


def test_rejected_change_leaves_account_alone(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        account = db.get(HrBankAccount, ayla)
        assert account is not None
        before = account.iban
    change_id = _request(ctx, "employee", NEW_IBAN)
    r = ctx.post(hr_admin, f"/api/v1/hr/bank-changes/{change_id}/decide", {"decision": "reject"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    with ctx.db() as db:
        account = db.get(HrBankAccount, ayla)
        assert account is not None and account.iban == before


def test_queue_needs_payroll_manage(ctx: Ctx, employee: TestClient, manager: TestClient) -> None:
    assert employee.get("/api/v1/hr/bank-changes").status_code == 403
    assert manager.get("/api/v1/hr/bank-changes").status_code == 403
