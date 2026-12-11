"""Text-based PDF documents on workflow requests (FR-WORKFLOW-012, T51, T53).

The PDFs are written by hand below (no extra test dependency): a catalog, a page tree, a
Helvetica font and one content stream per page. Hostile variants add an action, a link,
an embedded file or an encryption dictionary.
"""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select

from app.modules.experience.workflows import documents as docs
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/workflows"
GENERAL = {"subject": "Parking permit", "details": "Please renew my permit."}

MEDICAL = [
    "Medical report",
    "Hospital: Corvane Demo Clinic",
    "Doctor: Dr. Example",
    "Report no: RPT-2026-117",
    "Rest: 08.12.2026 - 10.12.2026",
]
INVOICE = [
    "INVOICE",
    "Invoice no: INV-2026-0042",
    "Date: 2026-12-03",
    "Monitor 27 inch 1.050,00 TRY",
    "VAT 200,00 TRY",
    "Total 1.250,00 TRY",
]


# --- a minimal PDF writer -------------------------------------------------------------


def _escape(s: str) -> bytes:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _content(lines: list[str]) -> bytes:
    if not lines:  # a "scan": drawing only, no text operators
        return b"q 0.5 g 72 72 200 200 re f Q"
    body = b" T* ".join(b"(" + _escape(x) + b") Tj" for x in lines)
    return b"BT /F1 11 Tf 14 TL 72 760 Td " + body + b" ET"


def make_pdf(
    pages: list[list[str]],
    *,
    catalog_extra: bytes = b"",
    page_extra: bytes = b"",
) -> bytes:
    """A valid PDF 1.7 file with one text content stream per page."""
    n = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n)).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(n).encode() + b" >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, lines in enumerate(pages):
        stream = _content(lines)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents "
            + str(5 + 2 * i).encode()
            + b" 0 R "
            + page_extra
            + b" >>"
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
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf([MEDICAL])))
    writer.encrypt(user_password="", owner_password="owner", algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


# --- helpers --------------------------------------------------------------------------


def _upload(ctx: Ctx, c: TestClient, instance_id: int, name: str, data: bytes):  # type: ignore[no-untyped-def]
    return c.post(
        f"{API}/requests/{instance_id}/documents",
        files={"file": (name, data, "application/pdf")},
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
    r = ctx.post(c, f"{API}/requests", {"definition_key": "general_request", "payload": GENERAL})
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def _code(data: bytes) -> str:
    with pytest.raises(docs.DocumentRejected) as err:
        docs.check_upload("file.pdf", data)
    return err.value.code


# --- reading --------------------------------------------------------------------------


def test_text_is_read_from_every_page() -> None:
    text, pages = docs.read_pdf(make_pdf([MEDICAL[:2], MEDICAL[2:]]))
    assert pages == 2
    for line in MEDICAL:
        assert line in text


def test_extracted_text_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, "MAX_PDF_TEXT", 12)
    text, _ = docs.read_pdf(make_pdf([MEDICAL, INVOICE]))
    assert len(text) <= 12


def test_medical_report_pdf_is_classified_dates_suggested_and_verified(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    data = make_pdf([MEDICAL])
    r = _upload(ctx, ayla, iid, "../scans/sick note.pdf", data)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["filename"] == "sick note.pdf" and d["content_type"] == "application/pdf"
    assert d["kind"] == "medical_report" and d["review_status"] == "suggested"
    fields = {f["name"]: f["value"] for f in d["fields"]}
    assert fields["rest_start"] == "2026-12-08" and fields["rest_end"] == "2026-12-10"
    assert fields["rest_days"] == "3" and fields["reference"] == "RPT-2026-117"
    # Audit: type, size, pages and result only. No name, text or values.
    (event,) = _events(ctx, "workflow.document_added")
    assert event.details == {
        "kind": "medical_report",
        "content_type": "application/pdf",
        "size_bytes": len(data),
        "pages": 1,
        "result": "accepted",
    }

    # The download is the original file, as an attachment that is not sniffed.
    hr = ctx.as_role("hr_specialist")
    content = hr.get(f"{API}/documents/{d['id']}/content")
    assert content.status_code == 200 and content.content == data
    assert content.headers["content-type"] == "application/pdf"
    assert content.headers["content-disposition"].startswith("attachment;")
    assert content.headers["x-content-type-options"] == "nosniff"

    # Human in the loop: the requester cannot verify, HR confirms.
    keep = [{"name": f["name"], "value": f["value"]} for f in d["fields"]]
    review = f"{API}/documents/{d['id']}/review"
    assert ctx.post(ayla, review, {"kind": "medical_report", "fields": keep}).status_code == 403
    ok = ctx.post(hr, review, {"kind": "medical_report", "fields": keep})
    assert ok.status_code == 200 and ok.json()["review_status"] == "confirmed"


def test_invoice_pdf_total_currency_date_and_number(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    d = _upload(ctx, ayla, iid, "invoice.pdf", make_pdf([INVOICE])).json()
    assert d["kind"] == "expense_receipt", d
    fields = {f["name"]: f["value"] for f in d["fields"]}
    assert fields["total_amount"] == "1250.00" and fields["currency"] == "TRY"
    assert fields["document_date"] == "2026-12-03" and fields["reference"] == "INV-2026-0042"


# --- refusals -------------------------------------------------------------------------


def test_scanned_pdf_without_text_is_refused() -> None:
    assert _code(make_pdf([[]])) == "pdf_no_text"


def test_encrypted_pdf_is_refused() -> None:
    assert _code(encrypted_pdf()) == "pdf_encrypted"


@pytest.mark.parametrize(
    ("catalog_extra", "page_extra"),
    [
        (b"/OpenAction << /S /JavaScript /JS (app.alert(1)) >>", b""),
        (b"/OpenAction << /S /Launch /F (calc.exe) >>", b""),
        (b"/Names << /EmbeddedFiles << /Names [] >> >>", b""),
        (b"", b"/Annots [<< /Type /Annot /Subtype /Link /Rect [0 0 9 9] "
              b"/A << /S /URI /URI (https://example.test) >> >>]"),
    ],
)  # fmt: skip
def test_pdf_with_active_content_is_refused(catalog_extra: bytes, page_extra: bytes) -> None:
    pdf = make_pdf([MEDICAL], catalog_extra=catalog_extra, page_extra=page_extra)
    assert _code(pdf) == "pdf_active_content"


def test_escaped_script_names_are_found_by_the_object_walk() -> None:
    # "/J#53" is "/JS" and "/J#61vaScript" is "/JavaScript" once decoded; the raw byte scan
    # does not see them, the walk over the parsed objects does.
    pdf = make_pdf([MEDICAL], catalog_extra=b"/AA << /O << /S /J#61vaScript /J#53 (x) >> >>")
    assert not docs._PDF_ACTIVE_RAW.search(pdf)
    assert _code(pdf) == "pdf_active_content"


def test_broken_and_fake_pdfs_are_refused() -> None:
    assert _code(b"%PDF-1.7\n\x00\x01 not really a pdf") == "pdf_unreadable"
    assert _code(make_pdf([MEDICAL])[:120]) == "pdf_unreadable"
    assert _code(b"Medical report, doctor, hospital") == "not_pdf"
    assert _code(b"\x89PNG\r\n\x1a\n") == "not_pdf"


def test_pdf_with_more_than_twenty_pages_is_refused() -> None:
    assert len(docs.read_pdf(make_pdf([["page"]] * docs.MAX_PDF_PAGES))[0]) > 0
    assert _code(make_pdf([["page"]] * (docs.MAX_PDF_PAGES + 1))) == "pdf_too_many_pages"


def test_refusal_is_a_422_with_an_audit_row_without_content(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    bad = make_pdf([MEDICAL], catalog_extra=b"/OpenAction << /S /JavaScript /JS (x) >>")
    for name, data, code in [
        ("evil.pdf", bad, "pdf_active_content"),
        ("locked.pdf", encrypted_pdf(), "pdf_encrypted"),
        ("scan.pdf", make_pdf([[]]), "pdf_no_text"),
        ("broken.pdf", b"%PDF-1.4\ngarbage", "pdf_unreadable"),
        ("fake.pdf", b"just text", "not_pdf"),
    ]:
        r = _upload(ctx, ayla, iid, name, data)
        assert (r.status_code, r.json()["error"]["code"]) == (422, code)
    rejected = _events(ctx, "workflow.document_rejected")
    assert len(rejected) == 5
    assert all(set(e.details) == {"result", "size_bytes"} for e in rejected)


# --- quota and access, same as text files ------------------------------------------------


def test_pdfs_count_towards_the_per_request_quota(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    pdf = make_pdf([INVOICE])
    for n in range(docs.MAX_DOCUMENTS_PER_REQUEST):
        assert _upload(ctx, ayla, iid, f"n{n}.pdf", pdf).status_code == 201
    r = _upload(ctx, ayla, iid, "one-more.pdf", pdf)
    assert r.status_code == 422 and r.json()["error"]["code"] == "quota_exceeded"


def test_only_the_requester_attaches_a_pdf(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    iid = _general_request(ctx, ayla)
    mert = ctx.as_role("manager")
    assert _upload(ctx, mert, iid, "x.pdf", make_pdf([INVOICE])).status_code == 403
    reasons = {e.details.get("reason") for e in _events(ctx, "access.denied")}
    assert "not_requester" in reasons
