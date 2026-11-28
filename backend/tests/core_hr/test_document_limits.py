"""Document title length and per-employee quota (Module 1 audit, findings 4 and 5)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.modules.core_hr.hris import domain as rules
from app.modules.core_hr.hris.models import HrDocument
from tests.conftest import Ctx
from tests.core_hr.test_ess_api import PDF, upload_for, upload_mine
from tests.core_hr.test_hris_api import upload

API = "/api/v1/hr"


def _fill(ctx: Ctx, employee_id: int, *, files: int, size_each: int) -> None:
    """Add ``files`` small rows that claim ``size_each`` bytes, as if uploaded earlier."""
    with ctx.db() as db:
        for i in range(files):
            db.add(
                HrDocument(
                    employee_id=employee_id,
                    category="other",
                    title=f"Filler {i}",
                    filename="filler.pdf",
                    content_type="application/pdf",
                    size_bytes=size_each,
                    sha256="0" * 64,
                    content=PDF,
                    visibility="employee",
                    uploaded_at=datetime(2026, 11, 1, tzinfo=UTC),
                )
            )
        db.commit()


def _kept(ctx: Ctx, employee_id: int) -> int:
    with ctx.db() as db:
        return len(
            db.execute(
                select(HrDocument.id).where(
                    HrDocument.employee_id == employee_id, HrDocument.deleted_at.is_(None)
                )
            ).all()
        )


# --- finding 4: title length -----------------------------------------------------------


def test_document_title_over_160_characters_is_a_422_not_a_500(
    ctx: Ctx, hr_specialist: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    before = _kept(ctx, ayla)
    long_title = "T" * (rules.MAX_DOCUMENT_TITLE + 1)
    for r in (
        upload(ctx, hr_specialist, ayla, title=long_title),
        upload_mine(ctx, employee, title=long_title),
    ):
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "title_too_long"
    assert _kept(ctx, ayla) == before
    exact = "T" * rules.MAX_DOCUMENT_TITLE
    assert upload(ctx, hr_specialist, ayla, title=exact).status_code == 201
    assert upload_mine(ctx, employee, title=exact).status_code == 201


def test_long_filename_without_a_title_does_not_overflow_the_title_column(
    ctx: Ctx, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    r = upload(ctx, hr_specialist, ayla, title="", filename="n" * 300 + ".pdf")
    assert r.status_code == 201, r.text
    assert len(r.json()["title"]) <= rules.MAX_DOCUMENT_TITLE


# --- finding 5: quota ------------------------------------------------------------------


def test_employee_cannot_keep_more_than_the_file_limit(
    ctx: Ctx, employee: TestClient, hr_specialist: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    room = rules.MAX_DOCUMENTS_PER_EMPLOYEE - _kept(ctx, ayla)
    _fill(ctx, ayla, files=room - 1, size_each=10)
    assert upload_mine(ctx, employee).status_code == 201  # the last free slot
    for r in (upload_mine(ctx, employee), upload_for(ctx, hr_specialist, ayla)):
        assert r.status_code == 409, r.text
        assert r.json()["error"]["code"] == "quota_exceeded"
    assert _kept(ctx, ayla) == rules.MAX_DOCUMENTS_PER_EMPLOYEE
    # Deleting a file frees a slot.
    mine = employee.get(f"{API}/me/documents").json()
    deletable = next(d for d in mine if d["can_delete"])
    assert (
        employee.delete(
            f"{API}/me/documents/{deletable['id']}", headers=ctx.csrf(employee)
        ).status_code
        == 204
    )
    assert upload_mine(ctx, employee).status_code == 201


def _bytes_kept(ctx: Ctx, employee_id: int) -> int:
    with ctx.db() as db:
        return sum(
            db.execute(
                select(HrDocument.size_bytes).where(
                    HrDocument.employee_id == employee_id, HrDocument.deleted_at.is_(None)
                )
            ).scalars()
        )


def test_employee_cannot_keep_more_than_the_byte_limit(ctx: Ctx, employee: TestClient) -> None:
    ayla = ctx.employee_id("employee")
    free = rules.MAX_DOCUMENT_BYTES_PER_EMPLOYEE - _bytes_kept(ctx, ayla)
    _fill(ctx, ayla, files=1, size_each=free - len(PDF) + 1)  # leaves one byte too little
    r = upload_mine(ctx, employee)
    assert r.status_code == 409 and r.json()["error"]["code"] == "quota_exceeded"
    assert _bytes_kept(ctx, ayla) == rules.MAX_DOCUMENT_BYTES_PER_EMPLOYEE - len(PDF) + 1
    # Another employee is not affected by Ayla's usage.
    assert upload_mine(ctx, ctx.as_role("manager")).status_code == 201


def test_a_file_that_fits_the_byte_limit_exactly_is_accepted(
    ctx: Ctx, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    free = rules.MAX_DOCUMENT_BYTES_PER_EMPLOYEE - _bytes_kept(ctx, ayla)
    _fill(ctx, ayla, files=1, size_each=free - len(PDF))
    assert upload_mine(ctx, employee).status_code == 201
    assert _bytes_kept(ctx, ayla) == rules.MAX_DOCUMENT_BYTES_PER_EMPLOYEE
