"""Document processing (FR-WORKFLOW-012, T51) and department steps (FR-WORKFLOW-013)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.models import HrDepartment
from app.modules.experience.workflows import documents as docs
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from tests.conftest import EMAILS, PASSWORD, Ctx

API = "/api/v1/workflows"
EQUIPMENT = {"item": "Laptop", "estimated_cost": 42000, "reason": "The old one stopped working."}
GENERAL = {"subject": "Parking permit", "details": "Please renew my permit."}

MEDICAL = (
    "Sağlık raporu / Medical report\n"
    "Hastane: Corvane Demo Clinic\n"
    "Doktor: Dr. Example\n"
    "Report no: RPT-2026-117\n"
    "İstirahat: 08.12.2026 - 10.12.2026\n"
)
INVOICE = (
    "INVOICE\n"
    "Invoice no: INV-2026-0042\n"
    "Date: 2026-12-03\n"
    "Monitor 27 inch    1.050,00 TRY\n"
    "VAT                  200,00 TRY\n"
    "Total              1.250,00 TRY\n"
)


# --- helpers --------------------------------------------------------------------------


def _team_approver(ctx: Ctx, code: str, email: str) -> None:
    """Give the head of department ``code`` a manager account (fictional test data)."""
    with ctx.db() as db, db.begin():
        head_id = db.execute(
            select(HrDepartment.head_employee_id).where(HrDepartment.code == code)
        ).scalar_one()
        pw = db.execute(
            select(UserAccount.password_hash).where(UserAccount.email == EMAILS["employee"])
        ).scalar_one()
        db.add(
            UserAccount(
                email=email,
                display_name=f"{code} approver",
                password_hash=pw,
                role="manager",
                employee_id=head_id,
                is_active=True,
                failed_attempts=0,
                created_at=ctx.clock.now(),
            )
        )


def _login(ctx: Ctx, email: str) -> TestClient:
    c = ctx.new_client()
    r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


def _submit(ctx: Ctx, c: TestClient, key: str, payload: dict):  # type: ignore[no-untyped-def,type-arg]
    return ctx.post(c, f"{API}/requests", {"definition_key": key, "payload": payload})


def _decide(ctx: Ctx, c: TestClient, task_id: int, action: str = "approve"):  # type: ignore[no-untyped-def]
    return ctx.post(c, f"{API}/tasks/{task_id}/decision", {"action": action})


def _upload(ctx: Ctx, c: TestClient, instance_id: int, name: str, data: bytes):  # type: ignore[no-untyped-def]
    return c.post(
        f"{API}/requests/{instance_id}/documents",
        files={"file": (name, data, "application/octet-stream")},
        headers=ctx.csrf(c),
    )


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(select(AuditEventRow).where(AuditEventRow.event_type == event_type))
            .scalars()
            .all()
        )


def _general_request(ctx: Ctx, c: TestClient) -> int:
    r = _submit(ctx, c, "general_request", GENERAL)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


# --- FR-WORKFLOW-013: department queues ----------------------------------------------


def test_equipment_purchase_goes_manager_then_it_then_finance(ctx: Ctx) -> None:
    _team_approver(ctx, "ITS", "it.test@corvane.example")
    _team_approver(ctx, "FIN", "fin.test@corvane.example")
    it, fin = _login(ctx, "it.test@corvane.example"), _login(ctx, "fin.test@corvane.example")
    defs = {d["key"]: d for d in ctx.as_role("employee").get(f"{API}/definitions").json()}
    steps = defs["equipment_purchase"]["steps"]
    assert [s["assignee"] for s in steps] == ["manager", "dept:ITS", "dept:FIN"]
    assert steps[1]["assignee_label"] == "IT & Security team"

    ayla = ctx.as_role("employee")
    inst = _submit(ctx, ayla, "equipment_purchase", EQUIPMENT)
    assert inst.status_code == 201, inst.text
    iid = inst.json()["id"]
    mert = ctx.as_role("manager")
    assert _decide(ctx, mert, mert.get(f"{API}/inbox").json()[0]["task_id"]).status_code == 200

    # Now only the IT queue sees it; Finance and the People team do not.
    assert fin.get(f"{API}/inbox").json() == []
    assert ctx.as_role("hr_specialist").get(f"{API}/inbox").json() == []
    it_inbox = it.get(f"{API}/inbox").json()
    assert [i["instance"]["id"] for i in it_inbox] == [iid]
    it_task = it_inbox[0]["task_id"]
    detail = ayla.get(f"{API}/requests/{iid}").json()
    assert detail["tasks"][-1]["assignee_label"] == "IT & Security team"

    # Finance cannot decide the IT step: 403 and an access.denied row.
    assert _decide(ctx, fin, it_task).status_code == 403
    assert any(e.details.get("reason") == "not_assignee" for e in _events(ctx, "access.denied"))

    assert _decide(ctx, it, it_task).status_code == 200
    assert it.get(f"{API}/inbox").json() == []
    fin_inbox = fin.get(f"{API}/inbox").json()
    assert len(fin_inbox) == 1 and fin_inbox[0]["task_name"] == "Finance approval"
    done = _decide(ctx, fin, fin_inbox[0]["task_id"])
    assert done.status_code == 200 and done.json()["state"] == "approved"


def test_department_step_without_an_approver_is_refused_at_submit(ctx: Ctx) -> None:
    r = _submit(ctx, ctx.as_role("employee"), "equipment_purchase", EQUIPMENT)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_approver"


def test_the_only_team_approver_cannot_approve_their_own_request(ctx: Ctx) -> None:
    _team_approver(ctx, "ITS", "it.test@corvane.example")
    _team_approver(ctx, "FIN", "fin.test@corvane.example")
    it = _login(ctx, "it.test@corvane.example")
    r = _submit(ctx, it, "equipment_purchase", EQUIPMENT)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_approver"


def test_builder_routes_a_step_to_a_department_queue(ctx: Ctx) -> None:
    admin = ctx.as_role("hr_admin")
    teams = {t["code"]: t for t in admin.get(f"{API}/teams").json()}
    assert teams["FIN"]["name"] == "Finance" and teams["ENG"]["approvers"] >= 1
    assert ctx.as_role("employee").get(f"{API}/teams").status_code == 403
    body = {
        "name": "Travel booking",
        "category": "general",
        "fields": [{"name": "trip", "label": "Trip", "type": "text"}],
        "steps": [{"name": "Finance check", "assignee": "dept:FIN"}],
    }
    r = ctx.post(admin, f"{API}/definitions", body)
    assert r.status_code == 201, r.text
    assert r.json()["steps"][0]["assignee_label"] == "Finance team"
    bad = {**body, "steps": [{"name": "Nobody", "assignee": "dept:NOPE"}]}
    assert ctx.post(admin, f"{API}/definitions", bad).status_code == 422


# --- FR-WORKFLOW-012: documents ---------------------------------------------------------


def test_medical_report_is_classified_and_dates_are_suggested(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    r = _upload(ctx, ayla, iid, "../../sick note.txt", MEDICAL.encode())
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["filename"] == "sick note.txt"  # path dropped
    assert d["kind"] == "medical_report" and d["review_status"] == "suggested"
    fields = {f["name"]: f["value"] for f in d["fields"]}
    assert fields["rest_start"] == "2026-12-08" and fields["rest_end"] == "2026-12-10"
    assert fields["rest_days"] == "3" and fields["reference"] == "RPT-2026-117"
    # The audit row has kind, size and result only: no file name, content or values.
    (event,) = _events(ctx, "workflow.document_added")
    assert event.details == {
        "kind": "medical_report",
        "content_type": "text/plain",
        "size_bytes": len(MEDICAL.encode()),
        "result": "accepted",
    }


def test_invoice_is_classified_and_total_is_suggested(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    d = _upload(ctx, ayla, iid, "invoice.csv", INVOICE.replace("    ", ",").encode()).json()
    assert d["kind"] == "expense_receipt", d
    fields = {f["name"]: f["value"] for f in d["fields"]}
    assert fields["total_amount"] == "1250.00" and fields["currency"] == "TRY"
    assert fields["document_date"] == "2026-12-03" and fields["reference"] == "INV-2026-0042"


def test_unclear_text_is_other() -> None:
    assert docs.classify("Hello, here is my note.")[0] == "other"


def test_upload_allow_list_size_and_harmful_content(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)

    def code(name: str, data: bytes) -> tuple[int, str]:
        r = _upload(ctx, ayla, iid, name, data)
        return r.status_code, r.json()["error"]["code"]

    assert code("report.pdf", b"%PDF-1.7 ...") == (422, "pdf_unreadable")  # more in *_pdf_*
    assert code("report.docx", b"PK\x03\x04") == (422, "file_type")
    assert code("photo.png", b"\x89PNG\r\n\x1a\n") == (422, "file_type")
    assert code("setup.exe", b"MZ\x90\x00") == (422, "executable_content")
    assert code("invoice.exe.txt", b"total 10.00 TRY") == (422, "executable_content")
    assert code("note.txt", b"MZ\x90\x00\x03") == (422, "executable_content")
    assert code("note.txt", b"%PDF-1.4 disguised") == (422, "not_text")
    assert code("note.txt", b"\xff\xfe\x00b\x00a\x00d") == (422, "not_text")
    assert code("note.txt", b"hello\x00world") == (422, "not_text")
    assert code("note.txt", b"<script>alert(1)</script>") == (422, "executable_content")
    assert code("run.txt", b"#!/bin/sh\nrm -rf /") == (422, "executable_content")
    assert code("sheet.csv", b'item,cost\nmonitor,=HYPERLINK("x")') == (422, "executable_content")
    assert code("sheet.csv", b"item,cost\n@SUM(A1),1") == (422, "executable_content")
    assert code("empty.txt", b"") == (422, "file_empty")
    big = _upload(ctx, ayla, iid, "big.txt", b"a" * (docs.MAX_DOCUMENT_BYTES + 1))
    assert big.status_code == 413
    # Negative numbers in a CSV are data, not formulas.
    assert _upload(ctx, ayla, iid, "ok.csv", b"item,cost\nrefund,-12.50").status_code == 201
    rejected = _events(ctx, "workflow.document_rejected")
    assert len(rejected) == 15
    assert all(set(e.details) == {"result", "size_bytes"} for e in rejected)


def test_per_request_quota(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    for n in range(docs.MAX_DOCUMENTS_PER_REQUEST):
        assert _upload(ctx, ayla, iid, f"n{n}.txt", b"note").status_code == 201
    r = _upload(ctx, ayla, iid, "one-more.txt", b"note")
    assert r.status_code == 422 and r.json()["error"]["code"] == "quota_exceeded"


def test_only_requester_approvers_and_hr_see_documents(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)  # routed to the People team, not to the manager
    doc = _upload(ctx, ayla, iid, "invoice.txt", INVOICE.encode()).json()
    mert = ctx.as_role("manager")  # Ayla's manager: may see the request, not its files
    assert mert.get(f"{API}/requests/{iid}").status_code == 200
    assert mert.get(f"{API}/requests/{iid}").json()["can_view_documents"] is False
    assert mert.get(f"{API}/requests/{iid}/documents").status_code == 403
    assert mert.get(f"{API}/documents/{doc['id']}/content").status_code == 403
    assert _upload(ctx, mert, iid, "x.txt", b"note").status_code == 403
    reasons = {e.details.get("reason") for e in _events(ctx, "access.denied")}
    assert {"not_participant", "not_requester"} <= reasons

    assert len(ayla.get(f"{API}/requests/{iid}/documents").json()) == 1
    hr = ctx.as_role("hr_specialist")
    assert len(hr.get(f"{API}/requests/{iid}/documents").json()) == 1
    content = hr.get(f"{API}/documents/{doc['id']}/content")
    assert content.status_code == 200 and content.content == INVOICE.encode()
    assert content.headers["x-content-type-options"] == "nosniff"


def test_approver_confirms_or_corrects_the_suggestion(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    doc = _upload(ctx, ayla, iid, "invoice.txt", INVOICE.encode()).json()
    review = f"{API}/documents/{doc['id']}/review"
    keep = [{"name": f["name"], "value": f["value"]} for f in doc["fields"]]

    # The requester cannot verify their own document.
    assert ctx.post(ayla, review, {"kind": "expense_receipt", "fields": keep}).status_code == 403

    hr = ctx.as_role("hr_specialist")
    ok = ctx.post(hr, review, {"kind": "expense_receipt", "fields": keep})
    assert ok.status_code == 200 and ok.json()["review_status"] == "confirmed"
    changed = [*keep[:-1], {"name": "reference", "value": "INV-2026-0043"}]
    fixed = ctx.post(hr, review, {"kind": "expense_receipt", "fields": changed}).json()
    assert fixed["review_status"] == "corrected"
    assert {f["name"]: f["value"] for f in fixed["fields"]}["reference"] == "INV-2026-0043"
    assert {f["name"]: f["value"] for f in fixed["suggested_fields"]}[
        "reference"
    ] == "INV-2026-0042"
    (last, *_) = reversed(_events(ctx, "workflow.document_reviewed"))
    assert last.details == {"kind": "expense_receipt", "result": "corrected"}


def test_documents_cannot_be_added_to_a_closed_request(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    assert ctx.post(ayla, f"{API}/requests/{iid}/cancel", {}).status_code == 200
    r = _upload(ctx, ayla, iid, "late.txt", b"note")
    assert r.status_code == 409 and r.json()["error"]["code"] == "request_closed"
