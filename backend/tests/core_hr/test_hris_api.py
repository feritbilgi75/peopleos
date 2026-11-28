"""Module 1 HRIS API (MODULE1_PLAN.md section 3.1): hire, edit, terminate, file sections.

Roles in the demo organisation: employee = Ayla (reports to the manager), manager = Mert
Kaya, hr_specialist = Selin, hr_admin = Deniz. Every person is fictional.
"""

from __future__ import annotations

import hashlib
import io
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr import events
from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.hris.models import HrContract, HrDocument, HrJobHistory
from app.modules.core_hr.models import HrEmployee
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

HR = "/api/v1/hr/employees"
TODAY = date(2026, 11, 24)  # the frozen test clock

PDF = b"%PDF-1.4\n%fictional test file\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x01\x02\r\n\x03" * 20


def patch(ctx: Ctx, c: TestClient, url: str, body: dict):  # type: ignore[no-untyped-def]
    return c.patch(url, json=body, headers=ctx.csrf(c))


def delete(ctx: Ctx, c: TestClient, url: str):  # type: ignore[no-untyped-def]
    return c.delete(url, headers=ctx.csrf(c))


def upload(  # type: ignore[no-untyped-def]
    ctx: Ctx,
    c: TestClient,
    employee_id: int,
    data: bytes = PDF,
    *,
    filename: str = "offer.pdf",
    category: str = "contract",
    visibility: str = "employee",
    title: str = "Signed offer",
):
    return c.post(
        f"{HR}/{employee_id}/documents",
        files={"file": (filename, io.BytesIO(data), "application/octet-stream")},
        data={"category": category, "visibility": visibility, "title": title},
        headers=ctx.csrf(c),
    )


def audit_rows(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def department_id(ctx: Ctx, c: TestClient, code: str = "ENG") -> int:
    rows = c.get("/api/v1/directory/departments").json()
    return next(d["id"] for d in rows if d["code"] == code)


def hire_body(ctx: Ctx, c: TestClient, **over: object) -> dict[str, object]:
    body: dict[str, object] = {
        "first_name": "Noor",
        "last_name": "Vance",
        "work_email": "noor.vance@corvane.example",
        "job_title": "Data Engineer",
        "department_id": department_id(ctx, c),
        "manager_id": ctx.employee_id("manager"),
        "location": "Remote",
        "employment_type": "full_time",
        "birth_date": "1991-04-09",
        "phone": "+90 532 555 0101",
        "home_city": "Izmir",
        "contract_type": "permanent",
        "start_date": "2026-11-02",
    }
    body.update(over)
    return body


def hire(ctx: Ctx, c: TestClient, **over: object) -> dict:
    r = ctx.post(c, HR, hire_body(ctx, c, **over))
    assert r.status_code == 201, r.text
    return r.json()


# --- Hire ------------------------------------------------------------------------------


def test_hire_creates_employee_contract_and_history(ctx: Ctx, hr_specialist: TestClient) -> None:
    created = hire(ctx, hr_specialist)
    emp_id = created["id"]
    assert created["employee_number"].startswith("CV-")
    assert created["status"] == "active"
    assert created["hire_date"] == "2026-11-02"

    search = hr_specialist.get("/api/v1/directory/employees", params={"q": "Noor Vance"}).json()
    assert [e["id"] for e in search["items"]] == [emp_id]

    contracts = hr_specialist.get(f"{HR}/{emp_id}/contracts").json()
    assert [c["status"] for c in contracts] == ["active"]
    assert contracts[0]["weekly_hours"] == "40.0"
    history = hr_specialist.get(f"{HR}/{emp_id}/job-history").json()
    assert [(h["change_type"], h["job_title"]) for h in history] == [("hire", "Data Engineer")]
    assert history[0]["effective_date"] == "2026-11-02"
    assert len(audit_rows(ctx, events.EMPLOYEE_HIRED)) == 1


def test_hire_numbers_are_unique_and_sequential(ctx: Ctx, hr_specialist: TestClient) -> None:
    a = hire(ctx, hr_specialist)
    b = hire(ctx, hr_specialist, work_email="second.person@corvane.example")
    assert int(b["employee_number"][3:]) == int(a["employee_number"][3:]) + 1


def test_hire_rejects_duplicate_work_email(ctx: Ctx, hr_specialist: TestClient) -> None:
    hire(ctx, hr_specialist)
    again = ctx.post(
        hr_specialist, HR, hire_body(ctx, hr_specialist, work_email="NOOR.Vance@corvane.example")
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "email_taken"
    with ctx.db() as db:
        assert db.query(HrEmployee).filter(HrEmployee.last_name == "Vance").count() == 1


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"contract_type": "fixed_term"}, "end_date"),
        ({"contract_type": "permanent", "end_date": "2027-06-30"}, "end_date"),
        ({"contract_type": "fixed_term", "end_date": "2026-10-01"}, "end_date"),
        ({"weekly_hours": "0"}, None),
        ({"probation_end": "2026-10-01"}, "probation_end"),
        ({"department_id": 99999}, "department_id"),
        ({"manager_id": 99999}, "manager_id"),
        ({"employment_type": "volunteer"}, None),
        ({"phone": "call me"}, None),
        ({"position": "no such field"}, None),
    ],
)
def test_hire_validation_returns_422(
    ctx: Ctx, hr_specialist: TestClient, override: dict[str, object], field: str | None
) -> None:
    r = ctx.post(hr_specialist, HR, hire_body(ctx, hr_specialist, **override))
    assert r.status_code == 422, r.text
    if field:
        assert r.json()["error"]["details"] == {"field": field}


def test_fixed_term_contract_requires_end_date(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = hire(ctx, hr_specialist)["id"]
    r = ctx.post(
        hr_specialist,
        f"{HR}/{emp_id}/contracts",
        {"contract_type": "fixed_term", "start_date": "2026-12-01", "weekly_hours": "40"},
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"] == {"field": "end_date"}
    ok = ctx.post(
        hr_specialist,
        f"{HR}/{emp_id}/contracts",
        {
            "contract_type": "fixed_term",
            "start_date": "2026-12-01",
            "end_date": "2027-11-30",
            "weekly_hours": "40",
        },
    )
    assert ok.status_code == 201


def test_hire_needs_employee_write_permission(
    ctx: Ctx, employee: TestClient, manager: TestClient
) -> None:
    for c in (employee, manager):
        r = ctx.post(c, HR, hire_body(ctx, c))
        assert r.status_code == 403
    assert len(audit_rows(ctx, "access.denied")) == 2


def test_hire_requires_csrf_token(ctx: Ctx, hr_specialist: TestClient) -> None:
    r = hr_specialist.post(HR, json=hire_body(ctx, hr_specialist))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


# --- Update and job history ------------------------------------------------------------


def test_update_writes_job_history_row_per_change(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = ctx.employee_id("employee")
    new_dept = department_id(ctx, hr_specialist, "PRD")
    boss = ctx.employee_id("hr_admin")

    r = patch(ctx, hr_specialist, f"{HR}/{emp_id}", {"job_title": "Senior Software Engineer"})
    assert r.status_code == 200
    r = patch(ctx, hr_specialist, f"{HR}/{emp_id}", {"department_id": new_dept})
    assert r.status_code == 200
    r = patch(ctx, hr_specialist, f"{HR}/{emp_id}", {"manager_id": boss})
    assert r.status_code == 200
    # Location is not a job change: no history row, but the audit trail records the field name.
    patch(ctx, hr_specialist, f"{HR}/{emp_id}", {"location": "Madrid Office"})

    everything = hr_specialist.get(f"{HR}/{emp_id}/job-history").json()
    assert everything[-1]["change_type"] == "hire"  # from the seed; the edits sit above it
    history = everything[:-1]
    assert [h["change_type"] for h in history] == ["manager_change", "transfer", "title_change"]
    assert history[0]["manager_id"] == boss
    assert history[1]["department_id"] == new_dept
    assert history[2]["job_title"] == "Senior Software Engineer"
    updated = audit_rows(ctx, events.EMPLOYEE_UPDATED)
    assert [r.details["fields"] for r in updated] == [
        ["job_title"],
        ["department_id"],
        ["manager_id"],
        ["location"],
    ]


def test_update_with_no_change_writes_nothing(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = ctx.employee_id("employee")
    current = hr_specialist.get(f"{HR}/{emp_id}").json()["job_title"]
    r = patch(ctx, hr_specialist, f"{HR}/{emp_id}", {"job_title": current})
    assert r.status_code == 200
    assert audit_rows(ctx, events.EMPLOYEE_UPDATED) == []


def test_promotion_flag_sets_promotion_type(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = ctx.employee_id("employee")
    r = patch(
        ctx,
        hr_specialist,
        f"{HR}/{emp_id}",
        {"job_title": "Staff Engineer", "is_promotion": True, "note": "Annual round"},
    )
    assert r.status_code == 200
    top = hr_specialist.get(f"{HR}/{emp_id}/job-history").json()[0]
    assert (top["change_type"], top["note"]) == ("promotion", "Annual round")
    no_title = patch(
        ctx, hr_specialist, f"{HR}/{emp_id}", {"location": "Remote", "is_promotion": True}
    )
    assert no_title.status_code == 422


def test_update_effective_date_rules(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = ctx.employee_id("employee")
    future = patch(
        ctx, hr_specialist, f"{HR}/{emp_id}", {"job_title": "Lead", "effective_date": "2027-01-01"}
    )
    assert future.status_code == 422
    early = patch(
        ctx, hr_specialist, f"{HR}/{emp_id}", {"job_title": "Lead", "effective_date": "1999-01-01"}
    )
    assert early.status_code == 422


def test_patch_rejects_unknown_and_null_fields(ctx: Ctx, hr_specialist: TestClient) -> None:
    emp_id = ctx.employee_id("employee")
    for body in ({"annual_base": 9_000_000}, {"status": "terminated"}, {"job_title": None}):
        assert patch(ctx, hr_specialist, f"{HR}/{emp_id}", body).status_code == 422
    after = hr_specialist.get(f"{HR}/{emp_id}").json()
    assert after["status"] == "active"


def test_manager_change_rejects_cycle(ctx: Ctx, hr_specialist: TestClient) -> None:
    mert, ayla = ctx.employee_id("manager"), ctx.employee_id("employee")
    # Ayla reports to Mert, so Mert cannot report to Ayla (or to himself).
    loop = patch(ctx, hr_specialist, f"{HR}/{mert}", {"manager_id": ayla})
    assert loop.status_code == 422
    assert loop.json()["error"]["code"] == "manager_cycle"
    self_loop = patch(ctx, hr_specialist, f"{HR}/{ayla}", {"manager_id": ayla})
    assert self_loop.json()["error"]["code"] == "manager_cycle"
    with ctx.db() as db:
        assert db.get(HrEmployee, mert).manager_id != ayla  # type: ignore[union-attr]


def test_manager_must_be_active_and_exist(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    leaver = hire(ctx, hr_admin)["id"]
    r = ctx.post(
        hr_admin,
        f"{HR}/{leaver}/terminate",
        {"termination_date": "2026-11-10", "reason": "resignation"},
    )
    assert r.status_code == 200
    gone = patch(ctx, hr_admin, f"{HR}/{ayla}", {"manager_id": leaver})
    assert gone.json()["error"]["code"] == "manager_inactive"
    missing = patch(ctx, hr_admin, f"{HR}/{ayla}", {"manager_id": 99999})
    assert missing.json()["error"]["code"] == "manager_not_found"


def test_hr_cannot_edit_own_job_record(ctx: Ctx, hr_specialist: TestClient) -> None:
    me = ctx.employee_id("hr_specialist")
    r = patch(ctx, hr_specialist, f"{HR}/{me}", {"job_title": "Chief People Officer"})
    assert r.status_code == 403
    denied = [
        x for x in audit_rows(ctx, "access.denied") if x.details.get("reason") == "self_change"
    ]
    assert len(denied) == 1
    assert hr_specialist.get(f"{HR}/{me}").json()["job_title"] != "Chief People Officer"


def test_employee_and_manager_cannot_edit(
    ctx: Ctx, employee: TestClient, manager: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    for c in (employee, manager):
        assert patch(ctx, c, f"{HR}/{ayla}", {"job_title": "Boss"}).status_code == 403


def test_update_unknown_employee_is_404(ctx: Ctx, hr_specialist: TestClient) -> None:
    assert patch(ctx, hr_specialist, f"{HR}/99999", {"location": "Remote"}).status_code == 404


# --- Terminate -------------------------------------------------------------------------


def terminate_body(**over: object) -> dict[str, object]:
    body: dict[str, object] = {"termination_date": "2026-11-20", "reason": "resignation"}
    body.update(over)
    return body


def test_terminate_requires_hr_admin(
    ctx: Ctx, hr_specialist: TestClient, hr_admin: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    for c in (hr_specialist, employee):
        assert ctx.post(c, f"{HR}/{ayla}/terminate", terminate_body()).status_code == 403
    with ctx.db() as db:
        assert db.get(HrEmployee, ayla).status == "active"  # type: ignore[union-attr]

    r = ctx.post(hr_admin, f"{HR}/{ayla}/terminate", terminate_body(note="Moved abroad"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["status"], body["termination_date"]) == ("terminated", "2026-11-20")
    assert (body["termination_reason"], body["termination_type"]) == ("resignation", "voluntary")

    with ctx.db() as db:
        contract = db.execute(select(HrContract).where(HrContract.employee_id == ayla)).scalar_one()
        assert contract.status == "ended"
        assert contract.end_date == date(2026, 11, 20)
        emp = db.get(HrEmployee, ayla)
        assert emp is not None and emp.manager_id is None
    history = hr_admin.get(f"{HR}/{ayla}/job-history").json()
    assert history[0]["change_type"] == "termination"
    assert history[0]["termination_type"] == "voluntary"
    assert history[0]["manager_name"] == "Mert Kaya"  # the line is kept in the history row
    assert len(audit_rows(ctx, events.EMPLOYEE_TERMINATED)) == 1


def test_terminate_validates_date_reason_and_repeats(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    url = f"{HR}/{ayla}/terminate"
    early = ctx.post(hr_admin, url, terminate_body(termination_date="2001-01-01"))
    assert early.status_code == 422
    assert early.json()["error"]["details"] == {"field": "termination_date"}
    late = ctx.post(hr_admin, url, terminate_body(termination_date="2027-01-01"))
    assert late.status_code == 422
    assert late.json()["error"]["details"] == {"field": "termination_date"}
    assert ctx.post(hr_admin, url, terminate_body(reason="bored")).status_code == 422
    assert ctx.post(hr_admin, url, terminate_body()).status_code == 200
    again = ctx.post(hr_admin, url, terminate_body())
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_terminated"


def test_hr_admin_cannot_terminate_self(ctx: Ctx, hr_admin: TestClient) -> None:
    me = ctx.employee_id("hr_admin")
    r = ctx.post(hr_admin, f"{HR}/{me}/terminate", terminate_body())
    assert r.status_code == 403
    assert any(x.details.get("reason") == "self_change" for x in audit_rows(ctx, "access.denied"))


def test_terminating_a_manager_moves_reports_up_one_level(ctx: Ctx, hr_admin: TestClient) -> None:
    mert, ayla = ctx.employee_id("manager"), ctx.employee_id("employee")
    with ctx.db() as db:
        head = db.get(HrEmployee, mert).manager_id  # type: ignore[union-attr]
    assert ctx.post(hr_admin, f"{HR}/{mert}/terminate", terminate_body()).status_code == 200
    with ctx.db() as db:
        assert db.get(HrEmployee, ayla).manager_id == head  # type: ignore[union-attr]
        reports = SqlCoreHRDirectory(db).reports_of(mert)
        assert reports == frozenset()
    moved = hr_admin.get(f"{HR}/{ayla}/job-history").json()[0]
    assert (moved["change_type"], moved["manager_id"]) == ("manager_change", head)


def test_terminated_employee_excluded_from_search_but_readable(
    ctx: Ctx, hr_admin: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    ctx.post(hr_admin, f"{HR}/{ayla}/terminate", terminate_body())
    found = hr_admin.get("/api/v1/directory/employees", params={"q": "Ayla Demir", "limit": 100})
    assert ayla not in [e["id"] for e in found.json()["items"]]
    assert hr_admin.get(f"/api/v1/directory/employees/{ayla}").status_code == 200
    assert hr_admin.get(f"{HR}/{ayla}").json()["status"] == "terminated"


def test_edits_on_terminated_employee_return_409(ctx: Ctx, hr_admin: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    ctx.post(hr_admin, f"{HR}/{ayla}/terminate", terminate_body())
    assert (
        patch(ctx, hr_admin, f"{HR}/{ayla}", {"location": "Remote"}).json()["error"]["code"]
        == "terminated"
    )
    contract = {"contract_type": "permanent", "start_date": "2026-11-23", "weekly_hours": "40"}
    assert ctx.post(hr_admin, f"{HR}/{ayla}/contracts", contract).status_code == 409
    qual = {
        "kind": "certificate",
        "title": "First aid",
        "issuer": "Red Cross",
        "awarded_on": "2025-01-01",
    }
    assert ctx.post(hr_admin, f"{HR}/{ayla}/qualifications", qual).status_code == 409


def test_only_hr_sees_termination_details(
    ctx: Ctx, hr_admin: TestClient, manager: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    ctx.post(hr_admin, f"{HR}/{ayla}/terminate", terminate_body(note="Private note"))
    seen = manager.get(f"{HR}/{ayla}").json()
    assert seen["status"] == "terminated"
    assert "termination_reason" not in seen and "termination_date" not in seen
    # The leaver left Mert's team, so the history is closed to him. HR still has the note.
    assert manager.get(f"{HR}/{ayla}/job-history").status_code == 403
    assert hr_admin.get(f"{HR}/{ayla}/job-history").json()[0]["note"] == "Private note"


# --- Employee file and contracts -------------------------------------------------------


def test_employee_file_views_by_relationship(
    ctx: Ctx, employee: TestClient, manager: TestClient, hr_specialist: TestClient
) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    own = employee.get(f"{HR}/{ayla}").json()
    assert own["view"] == "full" and own["relationship"] == "self" and own["birth_date"]
    team = manager.get(f"{HR}/{ayla}").json()
    assert team["view"] == "full" and team["relationship"] == "report"
    other = employee.get(f"{HR}/{mert}").json()
    assert other["view"] == "basic" and "birth_date" not in other and "phone" not in other
    assert hr_specialist.get(f"{HR}/{ayla}").json()["view"] == "full"
    assert employee.get(f"{HR}/99999").status_code == 404


def test_employee_reads_own_contract_not_others(
    ctx: Ctx, employee: TestClient, hr_specialist: TestClient
) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    own = employee.get(f"{HR}/{ayla}/contracts")
    assert own.status_code == 200 and own.json()
    before = len(audit_rows(ctx, "access.denied"))
    other = employee.get(f"{HR}/{mert}/contracts")
    assert other.status_code == 403
    denied = audit_rows(ctx, "access.denied")
    assert len(denied) == before + 1
    assert denied[-1].target == f"employee:{mert}:contracts"
    assert denied[-1].details == {"reason": "not_self_or_hr"}
    # Own reads are not "sensitive reads"; an HR read of someone else's contract is.
    assert audit_rows(ctx, "data.sensitive_read") == []
    assert hr_specialist.get(f"{HR}/{ayla}/contracts").status_code == 200
    assert len(audit_rows(ctx, "data.sensitive_read")) == 1


def test_manager_reads_report_job_history_not_contract(ctx: Ctx, manager: TestClient) -> None:
    ayla, head = ctx.employee_id("employee"), None
    with ctx.db() as db:
        head = db.get(HrEmployee, ctx.employee_id("manager")).manager_id  # type: ignore[union-attr]
    assert manager.get(f"{HR}/{ayla}/job-history").status_code == 200
    assert manager.get(f"{HR}/{ayla}/qualifications").status_code == 200
    assert manager.get(f"{HR}/{ayla}/contracts").status_code == 403
    assert manager.get(f"{HR}/{ayla}/documents").status_code == 403
    # Someone who is not on Mert's team stays closed to him.
    assert head is not None
    assert manager.get(f"{HR}/{head}/job-history").status_code == 403


def test_employee_cannot_read_other_job_history_or_qualifications(
    ctx: Ctx, employee: TestClient
) -> None:
    mert = ctx.employee_id("manager")
    assert employee.get(f"{HR}/{mert}/job-history").status_code == 403
    assert employee.get(f"{HR}/{mert}/qualifications").status_code == 403
    assert employee.get(f"{HR}/{ctx.employee_id('employee')}/job-history").status_code == 200


def test_new_contract_ends_the_previous_one(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    r = ctx.post(
        hr_specialist,
        f"{HR}/{ayla}/contracts",
        {"contract_type": "permanent", "start_date": "2026-11-01", "weekly_hours": "32.5"},
    )
    assert r.status_code == 201 and r.json()["status"] == "active"
    rows = hr_specialist.get(f"{HR}/{ayla}/contracts").json()
    assert [c["status"] for c in rows] == ["active", "ended"]
    assert rows[1]["end_date"] == "2026-10-31"
    too_early = ctx.post(
        hr_specialist,
        f"{HR}/{ayla}/contracts",
        {"contract_type": "permanent", "start_date": "2026-10-01", "weekly_hours": "40"},
    )
    assert too_early.status_code == 422
    assert len(audit_rows(ctx, events.CONTRACT_CREATED)) == 1


def test_hr_cannot_add_contract_for_self(ctx: Ctx, hr_specialist: TestClient) -> None:
    me = ctx.employee_id("hr_specialist")
    r = ctx.post(
        hr_specialist,
        f"{HR}/{me}/contracts",
        {"contract_type": "permanent", "start_date": "2026-11-01", "weekly_hours": "40"},
    )
    assert r.status_code == 403


def test_database_allows_only_one_active_contract(ctx: Ctx) -> None:
    from sqlalchemy.exc import IntegrityError

    ayla = ctx.employee_id("employee")
    with ctx.db() as db, pytest.raises(IntegrityError):
        db.add(
            HrContract(
                employee_id=ayla,
                contract_type="permanent",
                start_date=date(2026, 1, 1),
                weekly_hours=40,
                status="active",
                created_at=ctx.clock.now(),
            )
        )
        db.flush()


# --- Qualifications --------------------------------------------------------------------


def test_qualifications_add_list_remove(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    body = {
        "kind": "certificate",
        "title": "AWS Solutions Architect",
        "issuer": "Example Cloud Academy",
        "awarded_on": "2025-03-01",
        "expires_on": "2028-03-01",
    }
    created = ctx.post(hr_specialist, f"{HR}/{ayla}/qualifications", body)
    assert created.status_code == 201
    qid = created.json()["id"]
    listed = hr_specialist.get(f"{HR}/{ayla}/qualifications").json()
    assert [q["title"] for q in listed] == ["AWS Solutions Architect"]
    assert delete(ctx, hr_specialist, f"{HR}/{ayla}/qualifications/{qid}").status_code == 204
    assert hr_specialist.get(f"{HR}/{ayla}/qualifications").json() == []
    assert delete(ctx, hr_specialist, f"{HR}/{ayla}/qualifications/{qid}").status_code == 404
    assert len(audit_rows(ctx, events.QUALIFICATION_ADDED)) == 1
    assert len(audit_rows(ctx, events.QUALIFICATION_REMOVED)) == 1


@pytest.mark.parametrize(
    "override",
    [
        {"awarded_on": "2030-01-01"},
        {"expires_on": "2019-01-01"},
        {"kind": "medal"},
        {"title": "x"},
    ],
)
def test_qualification_validation(
    ctx: Ctx, hr_specialist: TestClient, override: dict[str, str]
) -> None:
    body = {
        "kind": "degree",
        "title": "BSc Computer Science",
        "issuer": "Example University",
        "awarded_on": "2019-06-30",
    }
    body.update(override)
    r = ctx.post(hr_specialist, f"{HR}/{ctx.employee_id('employee')}/qualifications", body)
    assert r.status_code == 422


def test_employee_cannot_add_qualification(ctx: Ctx, employee: TestClient) -> None:
    body = {
        "kind": "degree",
        "title": "MSc",
        "issuer": "Example University",
        "awarded_on": "2020-01-01",
    }
    assert (
        ctx.post(employee, f"{HR}/{ctx.employee_id('employee')}/qualifications", body).status_code
        == 403
    )


# --- Documents -------------------------------------------------------------------------


def test_document_upload_rejects_wrong_magic_bytes(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    # A script renamed to .pdf, and a real PNG renamed to .exe, are judged by content only.
    fake = upload(ctx, hr_specialist, ayla, b"#!/bin/sh\necho hi\n", filename="cv.pdf")
    assert fake.status_code == 422
    assert fake.json()["error"]["code"] == "file_type"
    assert upload(ctx, hr_specialist, ayla, b"", filename="empty.pdf").status_code == 422
    real = upload(ctx, hr_specialist, ayla, PNG, filename="scan.exe")
    assert real.status_code == 201
    assert real.json()["content_type"] == "image/png"
    with ctx.db() as db:
        assert db.query(HrDocument).count() == 1


def test_document_upload_rejects_oversize_file(ctx: Ctx, hr_specialist: TestClient) -> None:
    big = PDF + b"0" * (2 * 1024 * 1024)
    r = upload(ctx, hr_specialist, ctx.employee_id("employee"), big)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"
    exact = PDF + b"0" * (2 * 1024 * 1024 - len(PDF))
    assert upload(ctx, hr_specialist, ctx.employee_id("employee"), exact).status_code == 201


def test_document_upload_requires_multipart_and_fields(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    plain = hr_specialist.post(
        f"{HR}/{ayla}/documents", json={"category": "other"}, headers=ctx.csrf(hr_specialist)
    )
    assert plain.status_code == 422
    assert upload(ctx, hr_specialist, ayla, category="selfie").status_code == 422
    assert upload(ctx, hr_specialist, ayla, visibility="everyone").status_code == 422


def test_document_roundtrip_keeps_bytes_and_cleans_filename(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    created = upload(ctx, hr_specialist, ayla, PNG, filename="..\\..\\evil/../my scan<1>.png")
    assert created.status_code == 201, created.text
    doc = created.json()
    assert doc["filename"] == "my scan_1_.png"
    assert doc["sha256"] == hashlib.sha256(PNG).hexdigest()
    assert doc["size_bytes"] == len(PNG)
    assert "content" not in doc
    got = employee.get(f"{HR}/{ayla}/documents/{doc['id']}")
    assert got.status_code == 200
    assert got.content == PNG
    assert got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"] == 'attachment; filename="my scan_1_.png"'
    # Reading your own file is not audited as a download.
    assert audit_rows(ctx, events.DOCUMENT_DOWNLOADED) == []


def test_hr_only_document_hidden_from_employee(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    shown = upload(ctx, hr_specialist, ayla, title="Shown").json()
    hidden = upload(ctx, hr_specialist, ayla, title="Hidden", visibility="hr_only").json()
    assert [d["title"] for d in employee.get(f"{HR}/{ayla}/documents").json()] == ["Shown"]
    assert {d["title"] for d in hr_specialist.get(f"{HR}/{ayla}/documents").json()} == {
        "Shown",
        "Hidden",
    }
    # Direct access by id looks the same as a missing document.
    assert employee.get(f"{HR}/{ayla}/documents/{hidden['id']}").status_code == 404
    assert employee.get(f"{HR}/{ayla}/documents/{shown['id']}").status_code == 200


def test_other_people_cannot_list_or_download_documents(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient, manager: TestClient
) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    doc = upload(ctx, hr_specialist, ayla).json()
    assert manager.get(f"{HR}/{ayla}/documents").status_code == 403
    assert manager.get(f"{HR}/{ayla}/documents/{doc['id']}").status_code == 403
    assert employee.get(f"{HR}/{mert}/documents").status_code == 403
    reasons = {r.details["reason"] for r in audit_rows(ctx, "access.denied")}
    assert reasons == {"not_self_or_hr"}


def test_only_document_managers_can_upload_or_delete(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient, manager: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    assert upload(ctx, employee, ayla).status_code == 403
    assert upload(ctx, manager, ayla).status_code == 403
    doc = upload(ctx, hr_specialist, ayla).json()
    assert delete(ctx, employee, f"{HR}/{ayla}/documents/{doc['id']}").status_code == 403


def test_document_download_by_hr_is_audited(ctx: Ctx, hr_specialist: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    doc = upload(ctx, hr_specialist, ayla).json()
    assert hr_specialist.get(f"{HR}/{ayla}/documents/{doc['id']}").status_code == 200
    rows = audit_rows(ctx, events.DOCUMENT_DOWNLOADED)
    assert len(rows) == 1
    assert rows[0].target == f"employee:{ayla}:document:{doc['id']}"
    assert len(audit_rows(ctx, events.DOCUMENT_UPLOADED)) == 1


def test_soft_deleted_document_is_hidden_but_bytes_stay(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    doc = upload(ctx, hr_specialist, ayla).json()
    assert delete(ctx, hr_specialist, f"{HR}/{ayla}/documents/{doc['id']}").status_code == 204
    assert hr_specialist.get(f"{HR}/{ayla}/documents").json() == []
    assert hr_specialist.get(f"{HR}/{ayla}/documents/{doc['id']}").status_code == 404
    assert delete(ctx, hr_specialist, f"{HR}/{ayla}/documents/{doc['id']}").status_code == 404
    with ctx.db() as db:
        row = db.get(HrDocument, doc["id"])
        assert row is not None and row.deleted_at is not None and row.content == PDF
    assert len(audit_rows(ctx, events.DOCUMENT_DELETED)) == 1


def test_documents_of_wrong_employee_id_are_not_reachable(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    doc = upload(ctx, hr_specialist, ayla).json()
    assert hr_specialist.get(f"{HR}/{mert}/documents/{doc['id']}").status_code == 404


# --- Audit and logs --------------------------------------------------------------------


def test_audit_details_never_contain_field_values(ctx: Ctx, hr_admin: TestClient) -> None:
    secret_title = "Zebra Wrangler 7731"
    secret_phone = "+90 599 000 7731"
    created = hire(ctx, hr_admin, work_email="zed.marker@corvane.example", first_name="Zedmarker")
    ayla = ctx.employee_id("employee")
    patch(ctx, hr_admin, f"{HR}/{ayla}", {"job_title": secret_title, "phone": secret_phone})
    ctx.post(hr_admin, f"{HR}/{created['id']}/terminate", terminate_body(note="note 7731"))
    upload(ctx, hr_admin, ayla, title="title 7731", filename="file7731.pdf")
    with ctx.db() as db:
        rows = db.execute(select(AuditEventRow)).scalars().all()
    hr_rows = [r for r in rows if r.event_type.startswith("hr.")]
    assert {r.event_type for r in hr_rows} >= {
        events.EMPLOYEE_HIRED,
        events.EMPLOYEE_UPDATED,
        events.EMPLOYEE_TERMINATED,
        events.DOCUMENT_UPLOADED,
    }
    for r in rows:
        text = f"{r.details} {r.target} {r.actor_label}"
        for needle in (
            "note 7731",
            "title 7731",
            "file7731",
            "000 7731",
            "Zedmarker",
            "zed.marker",
            "Zebra",
        ):
            assert needle not in text, f"{needle} leaked into {r.event_type}"
    updated = next(r for r in hr_rows if r.event_type == events.EMPLOYEE_UPDATED)
    assert updated.details == {"fields": ["job_title", "phone"]}


def test_logs_contain_no_personal_values(
    ctx: Ctx, hr_admin: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    ayla = ctx.employee_id("employee")
    with caplog.at_level(logging.DEBUG):
        created = hire(
            ctx, hr_admin, work_email="log.probe@corvane.example", phone="+90 598 111 4242"
        )
        patch(
            ctx,
            hr_admin,
            f"{HR}/{ayla}",
            {"job_title": "Probe Title 4242", "home_city": "Probeville"},
        )
        upload(ctx, hr_admin, ayla, title="Probe doc 4242", filename="probe4242.pdf")
        ctx.post(hr_admin, f"{HR}/{created['id']}/terminate", terminate_body(note="probe 4242"))
        hr_admin.get(f"{HR}/{ayla}/contracts")
    text = caplog.text + " ".join(str(r.__dict__) for r in caplog.records)
    for needle in (
        "111 4242",
        "Probe doc",
        "probe4242",
        "probe 4242",
        "log.probe",
        "Probeville",
        "Probe Title",
        "1991-04-09",
        "Noor",
    ):
        assert needle not in text


def test_unauthenticated_requests_are_rejected(ctx: Ctx) -> None:
    anonymous = ctx.new_client()
    assert anonymous.get(f"{HR}/1").status_code == 401
    assert anonymous.get(f"{HR}/1/contracts").status_code == 401
    assert anonymous.get(f"{HR}/1/documents/1").status_code == 401


def test_system_admin_and_auditor_have_no_hris_access(ctx: Ctx) -> None:
    for role in ("system_admin", "auditor"):
        c = ctx.as_role(role)
        assert c.get(f"{HR}/{ctx.employee_id('employee')}").status_code == 403
        assert ctx.post(c, HR, hire_body(ctx, ctx.as_role("hr_admin"))).status_code == 403


# --- Ports -----------------------------------------------------------------------------


def test_lifecycle_port_hire_and_terminate_write_the_same_events(ctx: Ctx) -> None:
    from app.modules.core_hr.hris.adapters import SqlEmployeeLifecycle
    from app.modules.core_hr.ports import HireCommand

    admin_user = ctx.user_id("hr_admin")
    cmd = HireCommand(
        first_name="Port",
        last_name="Hire",
        work_email="port.hire@corvane.example",
        job_title="Analyst",
        department_id=1,
        manager_id=ctx.employee_id("manager"),
        position_id=None,
        location="Remote",
        employment_type="full_time",
        contract_type="fixed_term",
        start_date=date(2026, 11, 2),
        end_date=date(2027, 10, 31),
    )
    with ctx.db() as db, db.begin():
        port = SqlEmployeeLifecycle(db, ctx.clock)
        dto = port.hire(cmd, actor_user_id=admin_user)
        port.terminate(dto.id, date(2026, 11, 20), "end_of_contract", actor_user_id=admin_user)
    assert dto.employee_number.startswith("CV-") and dto.job_title == "Analyst"
    hired = audit_rows(ctx, events.EMPLOYEE_HIRED)
    assert len(hired) == 1 and hired[0].actor_user_id == admin_user
    assert hired[0].actor_label == "Deniz Arslan"
    assert len(audit_rows(ctx, events.EMPLOYEE_TERMINATED)) == 1
    with ctx.db() as db:
        row = db.execute(
            select(HrJobHistory).where(
                HrJobHistory.employee_id == dto.id, HrJobHistory.change_type == "termination"
            )
        ).scalar_one()
        assert row.termination_type == "involuntary"
        assert db.get(HrEmployee, dto.id).status == "terminated"  # type: ignore[union-attr]


def test_lifecycle_port_rejects_unknown_reason_and_employee(ctx: Ctx) -> None:
    from app.core.exceptions import NotFound
    from app.modules.core_hr.hris.adapters import SqlEmployeeLifecycle
    from app.modules.core_hr.hris.domain import InvalidInput

    with ctx.db() as db:
        port = SqlEmployeeLifecycle(db, ctx.clock)
        with pytest.raises(InvalidInput):
            port.terminate(ctx.employee_id("employee"), date(2026, 11, 1), "bored", actor_user_id=1)
        with pytest.raises(NotFound):
            port.terminate(99999, date(2026, 11, 1), "resignation", actor_user_id=1)


def test_qualification_port_returns_added_rows(ctx: Ctx, hr_specialist: TestClient) -> None:
    from app.modules.core_hr.hris.adapters import SqlQualificationDirectory

    ayla = ctx.employee_id("employee")
    ctx.post(
        hr_specialist,
        f"{HR}/{ayla}/qualifications",
        {
            "kind": "language",
            "title": "German B2",
            "issuer": "Example Institute",
            "awarded_on": "2024-05-01",
        },
    )
    with ctx.db() as db:
        rows = SqlQualificationDirectory(db).qualifications(ayla)
        assert [(q.kind, q.title, q.expires_on) for q in rows] == [("language", "German B2", None)]
        assert SqlQualificationDirectory(db).qualifications(99999) == []
