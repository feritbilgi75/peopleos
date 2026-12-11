"""CV files on applications (FR-ATS-002 file upload, CS411 2.2.1 CV screening).

Upload a .txt or text-based .pdf, read the extracted text, correct it, screen it, download
and delete the file. Hostile, broken, oversized and mislabelled files get 422 or 413 with an
``application.cv_rejected`` audit row. Only HR and the requisition's hiring manager reach a
file; anyone else gets 403 or 404 with ``access.denied``. Erasing the candidate deletes it.

The PDFs are written by hand (no extra test dependency). All text is fictional.
"""

from __future__ import annotations

import io
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select

from app.modules.talent.recruiting.models import TaApplicationCv
from tests.conftest import Ctx
from tests.talent.test_recruiting_api import (
    API,
    _apply,
    _audit,
    _candidate,
    _denials,
    _employee,
    _move,
    _open_requisition,
)

CV_LINES = ["Kerem Ostrava - backend engineer", "Python, Kubernetes and SQL services."]


def _escape(s: str) -> bytes:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def make_pdf(pages: list[list[str]], *, catalog_extra: bytes = b"") -> bytes:
    """A valid PDF 1.7 file with one text content stream per page ([] draws a box only)."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(len(pages)).encode() + b" >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, lines in enumerate(pages):
        if lines:
            body = b" T* ".join(b"(" + _escape(x) + b") Tj" for x in lines)
            stream = b"BT /F1 11 Tf 14 TL 72 760 Td " + body + b" ET"
        else:
            stream = b"q 0.5 g 72 72 200 200 re f Q"
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents "
            + str(5 + 2 * i).encode()
            + b" 0 R >>"
        )
        objects.append(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    out += f"startxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def encrypted_pdf() -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf([CV_LINES])))
    writer.encrypt(user_password="", owner_password="owner", algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _upload(ctx: Ctx, c: TestClient, app_id: int, name: str, data: bytes) -> Any:
    return c.post(
        f"{API}/applications/{app_id}/cv",
        files={"file": (name, data, "application/octet-stream")},
        headers=ctx.csrf(c),
    )


@pytest.fixture
def app_id(ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient) -> int:
    """An application with no CV text yet, on the manager's open requisition."""
    req = _open_requisition(ctx, hiring_manager, hr_admin)
    return _apply(ctx, hr, req, cv="")


def _rejections(ctx: Ctx) -> list[str]:
    return [(e.details or {}).get("code", "") for e in _audit(ctx, "application.cv_rejected")]


# --- Upload, extract, screen --------------------------------------------------------------


def test_text_file_is_extracted_screened_and_audited_without_content(
    ctx: Ctx, hr: TestClient, app_id: int
) -> None:
    text = "\n".join(CV_LINES)
    r = _upload(ctx, hr, app_id, "kerem-cv.txt", text.encode())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["cv_text"] == text
    assert body["cv_file"]["filename"] == "kerem-cv.txt"
    assert body["cv_file"]["content_type"] == "text/plain"
    assert body["cv_file"]["size_bytes"] == len(text.encode())
    assert body["cv_file"]["text_truncated"] is False and body["can_edit_cv"] is True

    shot = ctx.post(hr, f"{API}/applications/{app_id}/screen").json()
    matched = {t["label"]: t["matched"] for t in shot["terms"]}
    assert matched["kubernetes"] is True
    assert shot["score"] > 0

    rows = _audit(ctx, "application.cv_uploaded")
    assert len(rows) == 1 and rows[0].target == f"application:{app_id}"
    assert rows[0].details == {
        "content_type": "text/plain",
        "size_bytes": len(text.encode()),
        "pages": None,
    }
    assert "Kerem" not in str(rows[0].details)


def test_pdf_by_hiring_manager_is_extracted_and_downloads_unchanged(
    ctx: Ctx, hiring_manager: TestClient, app_id: int
) -> None:
    pdf = make_pdf([CV_LINES, ["Mentoring and code review."]])
    r = _upload(ctx, hiring_manager, app_id, "cv.pdf", pdf)
    assert r.status_code == 201, r.text
    body = r.json()
    assert "Kubernetes" in body["cv_text"] and "Mentoring" in body["cv_text"]
    assert body["cv_file"]["content_type"] == "application/pdf"
    assert body["cv_file"]["pages"] == 2

    d = hiring_manager.get(f"{API}/applications/{app_id}/cv")
    assert d.status_code == 200
    assert d.content == pdf
    assert d.headers["content-type"] == "application/pdf"
    assert d.headers["content-disposition"] == 'attachment; filename="cv.pdf"'
    assert d.headers["x-content-type-options"] == "nosniff"
    assert d.headers["cache-control"] == "no-store"
    assert len(_audit(ctx, "application.cv_downloaded")) == 1


def test_new_upload_replaces_the_file_and_text(ctx: Ctx, hr: TestClient, app_id: int) -> None:
    assert _upload(ctx, hr, app_id, "a.txt", b"First version, Python.").status_code == 201
    r = _upload(ctx, hr, app_id, "b.txt", b"Second version, SQL.")
    assert r.status_code == 201
    assert r.json()["cv_text"] == "Second version, SQL."
    with ctx.db() as db:
        rows = db.execute(select(TaApplicationCv)).scalars().all()
        assert [x.filename for x in rows] == ["b.txt"]


def test_long_text_is_cut_to_the_cv_limit_and_flagged(
    ctx: Ctx, hr: TestClient, app_id: int
) -> None:
    r = _upload(ctx, hr, app_id, "long.txt", ("Python " * 4000).encode())
    assert r.status_code == 201, r.text
    assert len(r.json()["cv_text"]) == 20_000
    assert r.json()["cv_file"]["text_truncated"] is True


def test_corrected_text_is_what_the_screening_reads(ctx: Ctx, hr: TestClient, app_id: int) -> None:
    assert _upload(ctx, hr, app_id, "cv.txt", b"Gardening and cooking.").status_code == 201
    first = ctx.post(hr, f"{API}/applications/{app_id}/screen").json()
    assert first["score"] == 0

    r = ctx.put(hr, f"{API}/applications/{app_id}/cv-text", {"cv_text": "Python and SQL."})
    assert r.status_code == 200, r.text
    assert r.json()["cv_text"] == "Python and SQL."
    assert r.json()["cv_file"] is not None  # the file stays
    second = ctx.post(hr, f"{API}/applications/{app_id}/screen").json()
    assert second["score"] > first["score"]
    rows = _audit(ctx, "application.cv_text_updated")
    assert rows[0].details == {"length": len("Python and SQL.")}

    too_long = ctx.put(hr, f"{API}/applications/{app_id}/cv-text", {"cv_text": "x" * 20_001})
    assert too_long.status_code == 422


def test_delete_removes_the_file_and_keeps_the_text(ctx: Ctx, hr: TestClient, app_id: int) -> None:
    assert _upload(ctx, hr, app_id, "cv.txt", b"Python services.").status_code == 201
    r = hr.delete(f"{API}/applications/{app_id}/cv", headers=ctx.csrf(hr))
    assert r.status_code == 200, r.text
    assert r.json()["cv_file"] is None and r.json()["cv_text"] == "Python services."
    assert hr.get(f"{API}/applications/{app_id}/cv").status_code == 404
    assert hr.delete(f"{API}/applications/{app_id}/cv", headers=ctx.csrf(hr)).status_code == 404
    assert len(_audit(ctx, "application.cv_deleted")) == 1


# --- Refused files ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("cv.pdf", make_pdf([CV_LINES], catalog_extra=b"/OpenAction << /S /JavaScript /JS (x) >>"),
         "pdf_active_content"),
        ("cv.pdf", make_pdf([CV_LINES], catalog_extra=b"/OpenAction << /S /Launch /F (c.exe) >>"),
         "pdf_active_content"),
        ("cv.pdf", make_pdf([CV_LINES], catalog_extra=b"/Names << /EmbeddedFiles << >> >>"),
         "pdf_active_content"),
        ("cv.pdf", encrypted_pdf(), "pdf_encrypted"),
        ("cv.pdf", make_pdf([[]]), "pdf_no_text"),
        ("cv.pdf", make_pdf([["Page"]] * 21), "pdf_too_many_pages"),
        ("cv.pdf", b"%PDF-1.7\n1 0 obj << /Type /Catalog broken", "pdf_unreadable"),
        ("cv.pdf", b"Plain text that claims to be a PDF.", "file_type_mismatch"),
        ("cv.txt", make_pdf([CV_LINES]), "file_type_mismatch"),
        ("cv.docx", b"Python", "file_type"),
        ("cv.txt", b"\x89PNG\r\n\x1a\n....", "not_text"),
        ("cv.txt", b"MZ\x90\x00 executable", "executable_content"),
        ("cv.txt", b"<script>alert(1)</script>", "executable_content"),
        ("cv.txt", b"\xff\xfe not utf-8", "not_text"),
        ("cv.txt", b"", "file_empty"),
    ],
)  # fmt: skip
def test_bad_files_are_422_and_audited(
    ctx: Ctx, hr: TestClient, app_id: int, name: str, data: bytes, code: str
) -> None:
    r = _upload(ctx, hr, app_id, name, data)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == code
    assert _rejections(ctx) == [code]
    with ctx.db() as db:
        assert db.execute(select(TaApplicationCv)).first() is None
    assert hr.get(f"{API}/applications/{app_id}").json()["cv_text"] == ""


def test_file_over_2_mb_is_413(ctx: Ctx, hr: TestClient, app_id: int) -> None:
    r = _upload(ctx, hr, app_id, "big.txt", b"a" * (2 * 1024 * 1024 + 1))
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"
    big_body = _upload(ctx, hr, app_id, "big.txt", b"a" * (3 * 1024 * 1024))
    assert big_body.status_code == 413


def test_upload_needs_multipart_and_csrf(ctx: Ctx, hr: TestClient, app_id: int) -> None:
    r = ctx.post(hr, f"{API}/applications/{app_id}/cv", {"cv_text": "Python"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "multipart_required"
    no_csrf = hr.post(f"{API}/applications/{app_id}/cv", files={"file": ("a.txt", b"Python")})
    assert no_csrf.status_code == 403


# --- Who may touch a CV -------------------------------------------------------------------


def test_employee_without_recruit_read_gets_403(
    ctx: Ctx, hr: TestClient, employee: TestClient, app_id: int
) -> None:
    assert _upload(ctx, hr, app_id, "cv.txt", b"Python services.").status_code == 201
    assert _upload(ctx, employee, app_id, "cv.txt", b"Python").status_code == 403
    assert employee.get(f"{API}/applications/{app_id}/cv").status_code == 403
    gone = employee.delete(f"{API}/applications/{app_id}/cv", headers=ctx.csrf(employee))
    assert gone.status_code == 403
    put = ctx.put(employee, f"{API}/applications/{app_id}/cv-text", {"cv_text": "x"})
    assert put.status_code == 403
    assert len(_audit(ctx, "access.denied")) >= 4


def test_manager_of_another_requisition_gets_404_with_access_denied(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, hiring_manager: TestClient
) -> None:
    deniz = ctx.employee_id("hr_admin")
    rid = _open_requisition(
        ctx,
        hr,
        hr_admin,
        manager_role="hr_admin",
        hiring_manager_employee_id=deniz,
        department_id=_employee(ctx, "hr_admin").department_id,
    )
    app_id = _apply(ctx, hr, rid, cv="")
    assert _upload(ctx, hr, app_id, "cv.txt", b"Python services.").status_code == 201

    assert _upload(ctx, hiring_manager, app_id, "cv.txt", b"Python").status_code == 404
    assert hiring_manager.get(f"{API}/applications/{app_id}/cv").status_code == 404
    gone = hiring_manager.delete(
        f"{API}/applications/{app_id}/cv", headers=ctx.csrf(hiring_manager)
    )
    assert gone.status_code == 404
    put = ctx.put(hiring_manager, f"{API}/applications/{app_id}/cv-text", {"cv_text": "x"})
    assert put.status_code == 404

    denials = _denials(ctx, "out_of_scope")
    assert len(denials) == 4
    assert {d.target for d in denials} == {f"application:{app_id}"}
    with ctx.db() as db:
        row = db.execute(select(TaApplicationCv)).scalar_one()
        assert row.data == b"Python services."  # untouched
    assert _audit(ctx, "application.cv_downloaded") == []


# --- Erasure ------------------------------------------------------------------------------


def test_candidate_erasure_deletes_the_cv_file(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    req = _open_requisition(ctx, hiring_manager, hr_admin)
    cand = _candidate(ctx, hr, "Kerem Ostrava", "kerem.ostrava@mail.example")
    app_id = _apply(ctx, hr, req, cand, cv="")
    assert _upload(ctx, hr, app_id, "cv.pdf", make_pdf([CV_LINES])).status_code == 201
    assert _move(ctx, hr, app_id, "rejected", "Not a fit now.").status_code == 200

    r = ctx.post(hr, f"{API}/candidates/{cand}/erase")
    assert r.status_code == 200, r.text
    with ctx.db() as db:
        assert db.execute(select(TaApplicationCv)).first() is None
    assert hr.get(f"{API}/applications/{app_id}/cv").status_code == 404
    detail = hr.get(f"{API}/applications/{app_id}").json()
    assert detail["cv_text"] == "" and detail["cv_file"] is None
    assert detail["can_edit_cv"] is False
    # An erased candidate gets no new file or text.
    again = _upload(ctx, hr, app_id, "cv.txt", b"Python")
    assert again.status_code == 409 and again.json()["error"]["code"] == "candidate_erased"
    put = ctx.put(hr, f"{API}/applications/{app_id}/cv-text", {"cv_text": "Python"})
    assert put.status_code == 409
