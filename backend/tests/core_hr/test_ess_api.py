"""Module 1 employee self-service over HTTP (MODULE1_PLAN.md section 3.5).

Roles in the demo organisation: employee = Ayla (reports to the manager), manager = Mert
Kaya, hr_specialist = Selin, hr_admin = Deniz. Every person is fictional. The frozen clock
is Tuesday 24 Nov 2026 (week 2026-W48).
"""

from __future__ import annotations

import io
import json
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.modules.core_hr import events
from app.modules.core_hr.hris.models import HrDocument, HrQualification
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.payroll import domain as payroll_domain
from app.modules.core_hr.payroll.models import HrBankAccount, HrBankChange, HrPayslip
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from tests.conftest import EMAILS, Ctx
from tests.core_hr.test_time_support import PAST_WEEK, add_entry, fill_week, week_of, wipe_time

API = "/api/v1/hr"
TODAY = date(2026, 11, 24)
PDF = b"%PDF-1.4\n%fictional test file\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x01\x02\r\n\x03" * 20
NEW_IBAN = payroll_domain.tr_iban("0006100519786457841326")

TEAM_MEMBER_KEYS = {
    "id",
    "first_name",
    "last_name",
    "job_title",
    "department_name",
    "location",
    "work_email",
    "direct",
    "annual_entitled_days",
    "annual_remaining_days",
    "week_status",
    "week_total_minutes",
    "pending_flex",
}


def patch(ctx: Ctx, c: TestClient, url: str, body: dict):  # type: ignore[no-untyped-def]
    return c.patch(url, json=body, headers=ctx.csrf(c))


def delete_(ctx: Ctx, c: TestClient, url: str):  # type: ignore[no-untyped-def]
    return c.delete(url, headers=ctx.csrf(c))


def code(response) -> str:  # type: ignore[no-untyped-def]
    return response.json()["error"]["code"]


def upload_mine(  # type: ignore[no-untyped-def]
    ctx: Ctx,
    c: TestClient,
    data: bytes = PDF,
    *,
    filename: str = "certificate.pdf",
    category: str = "certificate",
    title: str = "First aid certificate",
    **extra: str,
):
    return c.post(
        f"{API}/me/documents",
        files={"file": (filename, io.BytesIO(data), "application/octet-stream")},
        data={"category": category, "title": title, **extra},
        headers=ctx.csrf(c),
    )


def upload_for(  # type: ignore[no-untyped-def]
    ctx: Ctx,
    hr: TestClient,
    employee_id: int,
    *,
    category: str = "contract",
    visibility: str = "employee",
    title: str = "Signed offer",
):
    return hr.post(
        f"{API}/employees/{employee_id}/documents",
        files={"file": ("offer.pdf", io.BytesIO(PDF), "application/octet-stream")},
        data={"category": category, "visibility": visibility, "title": title},
        headers=ctx.csrf(hr),
    )


def audit_rows(ctx: Ctx, event_type: str | None = None) -> list[AuditEventRow]:
    with ctx.db() as db:
        q = select(AuditEventRow).order_by(AuditEventRow.id)
        if event_type:
            q = q.where(AuditEventRow.event_type == event_type)
        return list(db.execute(q).scalars())


def clear_bank_changes(ctx: Ctx, *roles: str) -> None:
    ids = [ctx.employee_id(r) for r in roles]
    with ctx.db() as db, db.begin():
        db.execute(delete(HrBankChange).where(HrBankChange.employee_id.in_(ids)))


def clear_qualifications(ctx: Ctx, role: str) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            delete(HrQualification).where(HrQualification.employee_id == ctx.employee_id(role))
        )


def fill_this_week(ctx: Ctx, c: TestClient) -> None:
    """Hours for Monday and Tuesday: the frozen clock is Tuesday, later days are future."""
    for day in ("2026-11-23", "2026-11-24"):
        assert add_entry(ctx, c, day, "09:00", "12:00").status_code == 201


def request_change(ctx: Ctx, c: TestClient, iban: str = NEW_IBAN, holder: str = "Ayla Demir"):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/me/bank-account/changes", {"iban": iban, "holder_name": holder})


# --- summary ---------------------------------------------------------------------------


def test_me_summary_uses_session_employee(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    body = ayla.get(f"{API}/me").json()
    assert body["profile"]["id"] == ctx.employee_id("employee")
    assert body["profile"]["work_email"] == EMAILS["employee"]
    assert body["profile"]["manager"]["id"] == ctx.employee_id("manager")
    assert body["contract"]["contract_type"] == "permanent"
    assert {b["leave_type"] for b in body["leave_balances"]} == {"annual", "personal", "sick"}
    assert body["week"]["week"] == "2026-W48"
    assert body["latest_payslip"]["period"] == "2026-10"
    assert body["data_notice"].startswith("Fictional demo data")
    other = ctx.as_role("manager").get(f"{API}/me").json()
    assert other["profile"]["id"] == ctx.employee_id("manager")
    assert other["profile"]["id"] != body["profile"]["id"]


def test_me_ignores_an_employee_id_in_the_query(ctx: Ctx) -> None:
    """There is no id to tamper with: a smuggled query parameter changes nothing."""
    ayla = ctx.as_role("employee")
    mert = ctx.employee_id("manager")
    for path in ("me", "me/documents", "me/bank-account"):
        plain = ayla.get(f"{API}/{path}")
        smuggled = ayla.get(f"{API}/{path}", params={"employee_id": mert, "id": mert})
        assert smuggled.status_code == 200
        assert smuggled.json() == plain.json()
    assert ayla.get(f"{API}/me", params={"employee_id": mert}).json()["profile"]["id"] != mert


def test_me_without_employee_record_is_404(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            update(UserAccount)
            .where(UserAccount.email == EMAILS["employee"])
            .values(employee_id=None)
        )
    c = ctx.as_role("employee")
    for path in ("me", "me/bank-account", "me/documents"):
        r = c.get(f"{API}/{path}")
        assert r.status_code == 404, path
        assert code(r) == "no_employee_record"
    assert code(patch(ctx, c, f"{API}/me/personal", {"phone": "+90 532 000 1111"})) == (
        "no_employee_record"
    )
    assert code(request_change(ctx, c)) == "no_employee_record"


def test_me_routes_need_ess_use_and_a_session(ctx: Ctx) -> None:
    assert ctx.new_client().get(f"{API}/me").status_code == 401
    for role in ("system_admin", "auditor"):
        c = ctx.as_role(role)
        for path in ("me", "me/bank-account", "me/documents", "team"):
            assert c.get(f"{API}/{path}").status_code == 403, (role, path)
    denied = [
        r for r in audit_rows(ctx, "access.denied") if r.details == {"reason": "missing_permission"}
    ]
    assert len(denied) == 8


def test_writes_need_the_csrf_header(ctx: Ctx) -> None:
    c = ctx.as_role("employee")
    assert c.patch(f"{API}/me/personal", json={"phone": "+90 532 000 1111"}).status_code == 403
    r = c.post(
        f"{API}/me/bank-account/changes", json={"iban": NEW_IBAN, "holder_name": "Ayla Demir"}
    )
    assert r.status_code == 403
    assert c.delete(f"{API}/me/documents/1").status_code == 403


def test_summary_shows_only_the_own_approved_payslip(ctx: Ctx, hr_specialist: TestClient) -> None:
    run = ctx.post(hr_specialist, f"{API}/payroll/runs", {"period": "2026-11"}).json()
    assert ctx.post(hr_specialist, f"{API}/payroll/runs/{run['id']}/calculate").status_code == 200
    ayla = ctx.as_role("employee")
    latest = ayla.get(f"{API}/me").json()["latest_payslip"]
    assert latest["period"] == "2026-10"  # the November payslip exists but is not approved
    with ctx.db() as db:
        mine = db.execute(
            select(HrPayslip.id).where(
                HrPayslip.employee_id == ctx.employee_id("employee"), HrPayslip.run_id == run["id"]
            )
        ).scalar_one_or_none()
        assert mine is not None and mine != latest["id"]
        others = db.execute(
            select(HrPayslip.id).where(HrPayslip.employee_id != ctx.employee_id("employee"))
        ).scalars()
        assert latest["id"] not in set(others)


# --- personal details ------------------------------------------------------------------


def test_personal_patch_rejects_unknown_fields(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    before = ayla.get(f"{API}/me").json()["profile"]
    for body in (
        {"job_title": "Chief Executive"},
        {"first_name": "Zed"},
        {"annual_base": 1000000},
        {"work_email": "x@corvane.example"},
        {"manager_id": 1},
        {"employee_id": ctx.employee_id("manager"), "phone": "+90 532 000 1111"},
    ):
        r = patch(ctx, ayla, f"{API}/me/personal", body)
        assert r.status_code == 422, body
    assert ayla.get(f"{API}/me").json()["profile"] == before
    with ctx.db() as db:
        assert db.get(HrCompensation, ctx.employee_id("employee")) is not None


def test_personal_patch_updates_phone_and_audits_field_names_only(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    phone, city = "+90 532 111 2233", "Izmir"
    r = patch(ctx, ayla, f"{API}/me/personal", {"phone": phone, "home_city": city})
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == phone and r.json()["home_city"] == city
    assert ayla.get(f"{API}/me").json()["profile"]["phone"] == phone
    seen = hr_specialist.get(f"/api/v1/directory/employees/{ctx.employee_id('employee')}").json()
    assert seen["phone"] == phone and seen["home_city"] == city
    (row,) = audit_rows(ctx, events.PERSONAL_UPDATED)
    assert row.details == {"fields": ["home_city", "phone"]}
    assert row.target == f"employee:{ctx.employee_id('employee')}"
    for each in audit_rows(ctx):
        blob = json.dumps(each.details) + (each.target or "")
        assert phone not in blob and city not in blob


def test_personal_patch_validation(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    url = f"{API}/me/personal"
    assert patch(ctx, ayla, url, {"phone": "call me"}).status_code == 422
    assert patch(ctx, ayla, url, {"phone": "+90 532 000 1111" + "9" * 30}).status_code == 422
    assert patch(ctx, ayla, url, {"emergency_contact_phone": "abc"}).status_code == 422
    empty = patch(ctx, ayla, url, {})
    assert empty.status_code == 422 and code(empty) == "empty_patch"
    for field in ("phone", "home_city"):
        r = patch(ctx, ayla, url, {field: None})
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == field
    blank = patch(ctx, ayla, url, {"home_city": "   "})
    assert blank.status_code == 422 and blank.json()["error"]["details"]["field"] == "home_city"
    assert patch(ctx, ayla, url, {"home_city": "x" * 81}).status_code == 422
    assert audit_rows(ctx, events.PERSONAL_UPDATED) == []


def test_emergency_contact_can_be_set_and_cleared(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    url = f"{API}/me/personal"
    r = patch(
        ctx,
        ayla,
        url,
        {
            "emergency_contact_name": "  Jordan Demir ",
            "emergency_contact_phone": "+90 532 999 8877",
        },
    )
    assert r.status_code == 200
    assert r.json()["emergency_contact_name"] == "Jordan Demir"
    cleared = patch(ctx, ayla, url, {"emergency_contact_name": None, "emergency_contact_phone": ""})
    assert cleared.status_code == 422  # the empty string fails the phone pattern
    cleared = patch(
        ctx, ayla, url, {"emergency_contact_name": None, "emergency_contact_phone": None}
    )
    assert cleared.status_code == 200
    assert cleared.json()["emergency_contact_name"] is None
    assert cleared.json()["emergency_contact_phone"] is None


def test_personal_patch_without_a_change_writes_no_audit_row(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    current = ayla.get(f"{API}/me").json()["profile"]
    r = patch(ctx, ayla, f"{API}/me/personal", {"phone": current["phone"]})
    assert r.status_code == 200
    assert audit_rows(ctx, events.PERSONAL_UPDATED) == []


def test_terminated_employee_cannot_change_personal_data(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == ctx.employee_id("employee"))
            .values(status="terminated", termination_date=TODAY)
        )
    r = patch(ctx, ayla, f"{API}/me/personal", {"phone": "+90 532 111 2233"})
    assert r.status_code == 409 and code(r) == "terminated"
    assert code(request_change(ctx, ayla)) == "terminated"


# --- bank account ----------------------------------------------------------------------


def test_iban_checksum_validated(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    broken = NEW_IBAN[:-1] + str((int(NEW_IBAN[-1]) + 1) % 10)
    for bad in (broken, "TR12 3456 7890", "DE89370400440532013000"):
        r = request_change(ctx, ayla, bad)
        assert r.status_code == 422, bad
        assert code(r) == "iban_invalid"
    assert ayla.get(f"{API}/me/bank-account").json()["changes"] == []
    assert request_change(ctx, ayla, "short").status_code == 422  # schema length check


def test_holder_name_must_match_the_employee(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = request_change(ctx, ayla, holder="Somebody Else")
    assert r.status_code == 422 and code(r) == "holder_mismatch"
    ok = request_change(ctx, ayla, NEW_IBAN.lower(), holder="  AYLA   demir ")
    assert ok.status_code == 201, ok.text


def test_bank_change_is_pending_and_masked(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = request_change(ctx, ayla)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    assert body["iban_masked"] == payroll_domain.mask_iban(NEW_IBAN)
    account = ayla.get(f"{API}/me/bank-account").json()
    assert account["pending_change"]["id"] == body["id"]
    assert account["has_account"] is True
    assert account["iban_masked"] != body["iban_masked"]  # still the old account
    again = request_change(ctx, ayla, payroll_domain.tr_iban("0006100519786457841327"))
    assert again.status_code == 409 and code(again) == "change_pending"
    (row,) = audit_rows(ctx, events.BANK_CHANGE_REQUESTED)
    assert row.details == {"change_id": body["id"]}


def test_iban_always_masked_in_responses(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.as_role("employee")
    responses = [
        request_change(ctx, ayla),
        ayla.get(f"{API}/me/bank-account"),
        ayla.get(f"{API}/me"),
        hr_admin.get(f"{API}/bank-changes"),
    ]
    with ctx.db() as db:
        full = [c.iban for c in db.execute(select(HrBankChange)).scalars()]
        full += [a.iban for a in db.execute(select(HrBankAccount)).scalars()]
    assert NEW_IBAN in full
    for r in responses:
        assert r.status_code in (200, 201)
        for iban in full:
            assert iban not in r.text
            assert iban[4:] not in r.text
    for row in audit_rows(ctx):
        blob = json.dumps(row.details)
        assert all(iban[4:] not in blob for iban in full)


def test_bank_change_needs_hr_approval_before_payroll_uses_it(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient
) -> None:
    """The whole four-eyes path: employee asks, HR approves, the account and payslip follow."""
    ayla_id = ctx.employee_id("employee")
    ayla = ctx.as_role("employee")
    old_masked = ayla.get(f"{API}/me/bank-account").json()["iban_masked"]
    change = request_change(ctx, ayla).json()
    run = ctx.post(hr_specialist, f"{API}/payroll/runs", {"period": "2026-11"}).json()

    def payslip_last4() -> str | None:
        r = ctx.post(hr_specialist, f"{API}/payroll/runs/{run['id']}/calculate")
        assert r.status_code == 200, r.text
        with ctx.db() as db:
            return db.execute(
                select(HrPayslip.bank_last4).where(
                    HrPayslip.run_id == run["id"], HrPayslip.employee_id == ayla_id
                )
            ).scalar_one()

    with ctx.db() as db:
        old_last4 = db.get(HrBankAccount, ayla_id).iban[-4:]  # type: ignore[union-attr]
    assert payslip_last4() == old_last4  # pending: payroll still pays the old account
    assert ayla.get(f"{API}/me/bank-account").json()["iban_masked"] == old_masked
    queue = hr_specialist.get(f"{API}/bank-changes").json()
    assert change["id"] in [q["id"] for q in queue]
    r = ctx.post(
        hr_specialist, f"{API}/bank-changes/{change['id']}/decide", {"decision": "approve"}
    )
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    account = ayla.get(f"{API}/me/bank-account").json()
    assert account["iban_masked"] == payroll_domain.mask_iban(NEW_IBAN)
    assert account["pending_change"] is None
    assert [c["status"] for c in account["changes"]] == ["approved"]
    assert payslip_last4() == NEW_IBAN[-4:]
    assert audit_rows(ctx, events.BANK_CHANGE_APPROVED)


def test_employee_cannot_decide_their_own_bank_change(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    change = request_change(ctx, ayla).json()
    r = ctx.post(ayla, f"{API}/bank-changes/{change['id']}/decide", {"decision": "approve"})
    assert r.status_code == 403
    with ctx.db() as db:
        row = db.get(HrBankChange, change["id"])
        assert row is not None and row.status == "pending"


def test_hr_cannot_approve_own_bank_change(
    ctx: Ctx, hr_admin: TestClient, hr_specialist: TestClient
) -> None:
    clear_bank_changes(ctx, "hr_admin")
    holder = "Deniz Arslan"
    asked = request_change(ctx, hr_admin, holder=holder)
    assert asked.status_code == 201, asked.text
    url = f"{API}/bank-changes/{asked.json()['id']}/decide"
    denied = ctx.post(hr_admin, url, {"decision": "approve"})
    assert denied.status_code == 403
    last = audit_rows(ctx)[-1]
    assert last.event_type == "access.denied" and last.details == {"reason": "self_decision"}
    with ctx.db() as db:
        deniz = ctx.employee_id("hr_admin")
        assert db.get(HrBankAccount, deniz).iban != NEW_IBAN  # type: ignore[union-attr]
        assert db.get(HrBankChange, asked.json()["id"]).status == "pending"  # type: ignore[union-attr]
    ok = ctx.post(hr_specialist, url, {"decision": "approve", "note": "Checked"})
    assert ok.status_code == 200, ok.text
    with ctx.db() as db:
        assert db.get(HrBankAccount, ctx.employee_id("hr_admin")).iban == NEW_IBAN  # type: ignore[union-attr]


def test_rejected_bank_change_is_visible_to_the_employee(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.as_role("employee")
    change = request_change(ctx, ayla).json()
    r = ctx.post(
        hr_admin,
        f"{API}/bank-changes/{change['id']}/decide",
        {"decision": "reject", "note": "Name on the account does not match"},
    )
    assert r.status_code == 200
    account = ayla.get(f"{API}/me/bank-account").json()
    assert account["pending_change"] is None
    assert account["changes"][0]["status"] == "rejected"
    assert account["changes"][0]["note"] == "Name on the account does not match"
    kinds = [a["kind"] for a in ayla.get(f"{API}/me").json()["alerts"]]
    assert "bank_change_rejected" in kinds
    with ctx.db() as db:
        old = db.get(HrBankAccount, ctx.employee_id("employee"))
        assert old is not None and old.iban != NEW_IBAN
    again = request_change(ctx, ayla)  # a new request is possible after a rejection
    assert again.status_code == 201


def test_bank_account_endpoint_for_an_employee_without_an_account(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            delete(HrBankAccount).where(HrBankAccount.employee_id == ctx.employee_id("employee"))
        )
    body = ctx.as_role("employee").get(f"{API}/me/bank-account").json()
    assert body["has_account"] is False
    assert body["iban_masked"] is None and body["holder_name"] is None


# --- documents -------------------------------------------------------------------------


def test_employee_upload_limited_to_own_file_and_categories(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    ayla_id = ctx.employee_id("employee")
    r = upload_mine(ctx, ayla)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["category"] == "certificate" and doc["uploaded_by_me"] and doc["can_delete"]
    with ctx.db() as db:
        row = db.get(HrDocument, doc["id"])
        assert row is not None
        assert row.employee_id == ayla_id and row.visibility == "employee"
        assert row.uploaded_by_user_id == ctx.user_id("employee")
    hr_view = hr_specialist.get(f"{API}/employees/{ayla_id}/documents").json()
    assert doc["id"] in [d["id"] for d in hr_view]
    assert [d["id"] for d in ayla.get(f"{API}/me/documents").json()] == [doc["id"]]
    assert audit_rows(ctx, events.DOCUMENT_UPLOADED)[-1].details == {"category": "certificate"}
    # Categories HR owns are refused. The error names the field.
    for category in ("contract", "id_copy", "payslip", "nonsense"):
        bad = upload_mine(ctx, ayla, category=category)
        assert bad.status_code == 422 and code(bad) == "category_not_allowed", category
        assert bad.json()["error"]["details"]["field"] == "category"
    # An employee cannot make a file HR-only, and cannot aim at another employee.
    sneaky = upload_mine(
        ctx,
        ayla,
        category="other",
        title="Notes",
        visibility="hr_only",
        employee_id=str(ctx.employee_id("manager")),
    )
    assert sneaky.status_code == 201
    with ctx.db() as db:
        row = db.get(HrDocument, sneaky.json()["id"])
        assert row is not None
        assert row.visibility == "employee" and row.employee_id == ayla_id
    manager_files = hr_specialist.get(f"{API}/employees/{ctx.employee_id('manager')}/documents")
    assert manager_files.json() == []


def test_employee_upload_checks_the_file_itself(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    wrong = upload_mine(ctx, ayla, b"MZ not a pdf at all", filename="evil.pdf")
    assert wrong.status_code == 422 and code(wrong) == "file_type"
    empty = upload_mine(ctx, ayla, b"")
    assert empty.status_code == 422
    big = upload_mine(ctx, ayla, PDF + b"0" * (2 * 1024 * 1024))
    assert big.status_code == 413 and code(big) == "file_too_large"
    ok = upload_mine(ctx, ayla, PNG, filename="..\\..\\scan.png", category="other", title="Scan")
    assert ok.status_code == 201 and ok.json()["filename"] == "scan.png"
    assert ok.json()["content_type"] == "image/png"
    json_body = ayla.post(f"{API}/me/documents", json={"x": 1}, headers=ctx.csrf(ayla))
    assert json_body.status_code == 422 and code(json_body) == "multipart_required"


def test_my_documents_list_hides_hr_only_files_and_other_people(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.as_role("employee")
    ayla_id, mert_id = ctx.employee_id("employee"), ctx.employee_id("manager")
    shown = upload_for(ctx, hr_specialist, ayla_id, title="Contract copy").json()
    hidden = upload_for(ctx, hr_specialist, ayla_id, visibility="hr_only", title="Warning").json()
    theirs = upload_for(ctx, hr_specialist, mert_id, title="Mert offer").json()
    rows = ayla.get(f"{API}/me/documents").json()
    assert [d["id"] for d in rows] == [shown["id"]]
    assert rows[0]["uploaded_by_me"] is False and rows[0]["can_delete"] is False
    assert hidden["id"] not in [d["id"] for d in rows] and theirs["id"] not in [
        d["id"] for d in rows
    ]
    mert = ctx.as_role("manager")
    assert [d["id"] for d in mert.get(f"{API}/me/documents").json()] == [theirs["id"]]


def test_download_is_limited_to_own_visible_files(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.as_role("employee")
    ayla_id, mert_id = ctx.employee_id("employee"), ctx.employee_id("manager")
    own = upload_mine(ctx, ayla).json()
    hr_only = upload_for(ctx, hr_specialist, ayla_id, visibility="hr_only").json()
    others = upload_for(ctx, hr_specialist, mert_id).json()
    r = ayla.get(f"{API}/me/documents/{own['id']}")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in r.headers["content-disposition"]
    # Another person's file and an HR-only file look the same as a missing one.
    assert ayla.get(f"{API}/me/documents/{others['id']}").status_code == 404
    assert ayla.get(f"{API}/me/documents/{hr_only['id']}").status_code == 404
    assert ayla.get(f"{API}/me/documents/999999").status_code == 404
    # The same id works for its owner only: the manager cannot read Ayla's file through /me.
    mert = ctx.as_role("manager")
    assert mert.get(f"{API}/me/documents/{own['id']}").status_code == 404
    assert mert.get(f"{API}/me/documents/{others['id']}").status_code == 200
    # Downloading your own file is not an audit event.
    assert audit_rows(ctx, events.DOCUMENT_DOWNLOADED) == []


def test_delete_works_for_own_uploads_only(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.as_role("employee")
    ayla_id, mert_id = ctx.employee_id("employee"), ctx.employee_id("manager")
    own = upload_mine(ctx, ayla).json()
    from_hr = upload_for(ctx, hr_specialist, ayla_id, category="other").json()
    hr_only = upload_for(ctx, hr_specialist, ayla_id, visibility="hr_only").json()
    others = upload_for(ctx, hr_specialist, mert_id).json()
    # A file HR added is not for the employee to remove: 403 and an audit row.
    r = delete_(ctx, ayla, f"{API}/me/documents/{from_hr['id']}")
    assert r.status_code == 403
    last = audit_rows(ctx)[-1]
    assert last.event_type == "access.denied" and last.details == {"reason": "not_own_upload"}
    # Other people's files and HR-only files look missing.
    assert delete_(ctx, ayla, f"{API}/me/documents/{others['id']}").status_code == 404
    assert delete_(ctx, ayla, f"{API}/me/documents/{hr_only['id']}").status_code == 404
    with ctx.db() as db:
        for doc in (from_hr, hr_only, others):
            row = db.get(HrDocument, doc["id"])
            assert row is not None and row.deleted_at is None
    assert delete_(ctx, ayla, f"{API}/me/documents/{own['id']}").status_code == 204
    assert ayla.get(f"{API}/me/documents/{own['id']}").status_code == 404
    assert own["id"] not in [d["id"] for d in ayla.get(f"{API}/me/documents").json()]
    assert audit_rows(ctx, events.DOCUMENT_DELETED)
    assert delete_(ctx, ayla, f"{API}/me/documents/{own['id']}").status_code == 404


# --- alerts, open items, shortcuts -----------------------------------------------------


def test_alerts_flag_expiring_and_expired_certificates(ctx: Ctx, hr_specialist: TestClient) -> None:
    clear_qualifications(ctx, "employee")
    ayla_id = ctx.employee_id("employee")
    for title, expires in (
        ("Forklift licence", TODAY + timedelta(days=20)),
        ("Fire marshal", TODAY - timedelta(days=5)),
        ("Far away", TODAY + timedelta(days=400)),
    ):
        r = ctx.post(
            hr_specialist,
            f"{API}/employees/{ayla_id}/qualifications",
            {
                "kind": "certificate",
                "title": title,
                "issuer": "Corvane Academy",
                "awarded_on": "2023-01-01",
                "expires_on": expires.isoformat(),
            },
        )
        assert r.status_code == 201, r.text
    alerts = ctx.as_role("employee").get(f"{API}/me").json()["alerts"]
    assert [(a["kind"], a["subject"], a["days_left"]) for a in alerts] == [
        ("qualification_expired", "Fire marshal", -5),
        ("qualification_expiring", "Forklift licence", 20),
    ]
    assert alerts[0]["severity"] == "critical" and alerts[1]["severity"] == "warning"
    assert all(a["path"] == "/me/documents" for a in alerts)


def test_alerts_flag_a_fixed_term_contract_that_ends_soon(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla_id = ctx.employee_id("employee")
    r = ctx.post(
        hr_specialist,
        f"{API}/employees/{ayla_id}/contracts",
        {
            "contract_type": "fixed_term",
            "start_date": "2026-01-01",
            "end_date": (TODAY + timedelta(days=30)).isoformat(),
            "weekly_hours": "40.0",
        },
    )
    assert r.status_code == 201, r.text
    body = ctx.as_role("employee").get(f"{API}/me").json()
    assert body["contract"]["contract_type"] == "fixed_term"
    assert ("contract_ending", 30) in [(a["kind"], a["days_left"]) for a in body["alerts"]]


def test_open_items_list_waiting_bank_change_flex_request_and_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    assert ayla.get(f"{API}/me").json()["open_items"] == []
    request_change(ctx, ayla)
    flex = ctx.post(
        ayla,
        f"{API}/flex",
        {"kind": "remote_days", "weekdays": ["MON"], "start_date": "2026-12-07"},
    )
    assert flex.status_code in (200, 201), flex.text
    fill_this_week(ctx, ayla)
    sheet = week_of(ayla, ctx.employee_id("employee"))
    assert (
        ctx.post(ayla, f"{API}/time/timesheets/{sheet['timesheet_id']}/submit").status_code == 200
    )
    items = ayla.get(f"{API}/me").json()["open_items"]
    assert {i["kind"] for i in items} == {"bank_change", "flex_request", "timesheet"}
    assert {i["status"] for i in items} == {"pending", "requested", "submitted"}


def test_shortcuts_lead_to_module_4_and_the_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    first = {s["key"]: s for s in ayla.get(f"{API}/me").json()["shortcuts"]}
    assert first["leave_request"]["path"] == "/requests/new/leave_request"
    assert first["general_request"]["path"] == "/requests/new/general_request"
    assert first["leave_request"]["enabled"] is True
    assert first["submit_timesheet"]["enabled"] is False  # no hours yet
    fill_this_week(ctx, ayla)
    second = {s["key"]: s for s in ayla.get(f"{API}/me").json()["shortcuts"]}
    assert second["submit_timesheet"]["enabled"] is True
    week = ayla.get(f"{API}/me").json()["week"]
    assert week["status"] == "draft" and week["can_submit"] is True
    r = ctx.post(ayla, f"{API}/time/timesheets/{week['timesheet_id']}/submit")
    assert r.status_code == 200
    third = {s["key"]: s for s in ayla.get(f"{API}/me").json()["shortcuts"]}
    assert third["submit_timesheet"]["enabled"] is False


def test_a_rejected_timesheet_raises_an_alert(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    fill_week(ctx, ayla, date(2026, 11, 9))
    sheet = week_of(ayla, ctx.employee_id("employee"), PAST_WEEK)
    assert (
        ctx.post(ayla, f"{API}/time/timesheets/{sheet['timesheet_id']}/submit").status_code == 200
    )
    r = ctx.post(
        mert,
        f"{API}/time/timesheets/{sheet['timesheet_id']}/decide",
        {"decision": "reject", "note": "Friday looks wrong"},
    )
    assert r.status_code == 200, r.text
    alerts = ayla.get(f"{API}/me").json()["alerts"]
    assert [(a["kind"], a["subject"]) for a in alerts] == [("timesheet_rejected", PAST_WEEK)]


# --- manager view ----------------------------------------------------------------------


def test_team_view_lists_reports_only_without_pay(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    r = mert.get(f"{API}/team")
    assert r.status_code == 200, r.text
    body = r.json()
    with ctx.db() as db:
        reports = {
            e.id: e
            for e in db.execute(
                select(HrEmployee).where(HrEmployee.manager_id == ctx.employee_id("manager"))
            ).scalars()
        }
        pay = {c.employee_id: c for c in db.execute(select(HrCompensation)).scalars()}
    assert {m["id"] for m in body["members"]} == set(reports)
    assert ctx.employee_id("manager") not in {m["id"] for m in body["members"]}
    assert ctx.employee_id("hr_specialist") not in {m["id"] for m in body["members"]}
    for member in body["members"]:
        assert set(member) == TEAM_MEMBER_KEYS  # an allow-list: nothing else may appear
        assert member["direct"] is True
    text = r.text.lower()
    for word in ("annual_base", "salary", "compensation", "bonus", "gross", "net_pay", "pay_grade"):
        assert word not in text, word
    for emp_id, person in reports.items():
        comp = pay[emp_id]
        assert str(comp.annual_base) not in r.text
        assert person.birth_date.isoformat() not in r.text
        assert person.phone not in r.text
        assert comp.pay_grade not in r.text


def test_team_view_hides_the_kind_of_an_absence(ctx: Ctx, hr_specialist: TestClient) -> None:
    wipe_time(ctx, "employee", absences=True)
    ayla_id = ctx.employee_id("employee")
    r = ctx.post(
        hr_specialist,
        f"{API}/absences",
        {
            "employee_id": ayla_id,
            "kind": "sick",
            "start_date": "2026-11-25",
            "end_date": "2026-11-26",
            "note": "Medical note kept by HR",
        },
    )
    assert r.status_code == 201, r.text
    team = ctx.as_role("manager").get(f"{API}/team")
    events_ = [e for e in team.json()["calendar"] if e["employee_id"] == ayla_id]
    assert [(e["kind"], e["start_date"], e["end_date"]) for e in events_] == [
        ("absent", "2026-11-25", "2026-11-26")
    ]
    assert "sick" not in team.text and "Medical" not in team.text


def test_team_view_collects_pending_decisions(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla, mert = ctx.as_role("employee"), ctx.as_role("manager")
    fill_week(ctx, ayla, date(2026, 11, 9))
    sheet = week_of(ayla, ctx.employee_id("employee"), PAST_WEEK)
    ctx.post(ayla, f"{API}/time/timesheets/{sheet['timesheet_id']}/submit")
    ctx.post(
        ayla,
        f"{API}/flex",
        {"kind": "remote_days", "weekdays": ["FRI"], "start_date": "2026-12-11"},
    )
    body = mert.get(f"{API}/team").json()
    (pending,) = [
        t for t in body["pending_timesheets"] if t["employee_id"] == ctx.employee_id("employee")
    ]
    assert pending["timesheet_id"] == sheet["timesheet_id"] and pending["week"] == PAST_WEEK
    assert pending["total_minutes"] > 0
    flex = [f for f in body["pending_flex"] if f["employee_id"] == ctx.employee_id("employee")]
    assert flex and flex[0]["weekdays"] == ["FRI"]
    member = next(m for m in body["members"] if m["id"] == ctx.employee_id("employee"))
    assert member["pending_flex"] == 1
    decided = ctx.post(
        mert, f"{API}/time/timesheets/{pending['timesheet_id']}/decide", {"decision": "approve"}
    )
    assert decided.status_code == 200
    after = mert.get(f"{API}/team").json()
    assert pending["timesheet_id"] not in [t["timesheet_id"] for t in after["pending_timesheets"]]


def test_team_view_is_closed_to_everyone_without_a_team(ctx: Ctx) -> None:
    for role in ("employee", "hr_specialist", "hr_admin", "system_admin", "auditor"):
        r = ctx.as_role(role).get(f"{API}/team")
        assert r.status_code == 403, role
    denied = [
        row
        for row in audit_rows(ctx, "access.denied")
        if row.target == "permission:employee:read:team"
    ]
    assert len(denied) == 5


def test_team_scope_follows_the_reporting_line(ctx: Ctx, hr_admin: TestClient) -> None:
    mert = ctx.as_role("manager")
    ayla_id, selin_id = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    before = {m["id"] for m in mert.get(f"{API}/team").json()["members"]}
    assert ayla_id in before
    moved = ctx.put(hr_admin, f"{API}/employees/{ayla_id}/manager", {"manager_id": selin_id})
    assert moved.status_code == 200, moved.text
    after = mert.get(f"{API}/team")
    assert ayla_id not in {m["id"] for m in after.json()["members"]}
    assert "Ayla" not in after.text and "Demir" not in after.text
    assert ayla_id not in {t["employee_id"] for t in after.json()["pending_timesheets"]}
    assert ayla_id not in {e["employee_id"] for e in after.json()["calendar"]}


def test_team_view_for_a_manager_with_no_record_is_404(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            update(UserAccount)
            .where(UserAccount.email == EMAILS["manager"])
            .values(employee_id=None)
        )
    r = ctx.as_role("manager").get(f"{API}/team")
    assert r.status_code == 404 and code(r) == "no_employee_record"


def test_audit_trail_never_holds_personal_values(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.as_role("employee")
    secrets = ["+90 532 765 4321", "Eskisehir", "Jordan Demir", NEW_IBAN, NEW_IBAN[4:]]
    patch(
        ctx,
        ayla,
        f"{API}/me/personal",
        {
            "phone": secrets[0],
            "home_city": secrets[1],
            "emergency_contact_name": secrets[2],
        },
    )
    change = request_change(ctx, ayla).json()
    ctx.post(hr_admin, f"{API}/bank-changes/{change['id']}/decide", {"decision": "approve"})
    upload_mine(ctx, ayla, title="Passport scan 4455")
    wanted = {
        events.PERSONAL_UPDATED,
        events.BANK_CHANGE_REQUESTED,
        events.BANK_CHANGE_APPROVED,
        events.DOCUMENT_UPLOADED,
    }
    rows = [r for r in audit_rows(ctx) if r.event_type in wanted]
    assert {r.event_type for r in rows} == wanted
    for row in rows:
        blob = json.dumps(row.details) + (row.target or "") + (row.actor_label or "")
        for secret in [*secrets, "Passport scan 4455"]:
            assert secret not in blob, (row.event_type, secret)
