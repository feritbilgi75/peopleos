"""Document processing for workflow requests (pure domain; FR-WORKFLOW-012, T51).

Rule-based, not AI: an allow-list check of the upload, then keyword scoring to suggest a
document kind, then regular expressions to suggest dates, amounts and reference numbers.
The result is a *suggestion*. It is shown as "suggested, not verified" until an approver
confirms or corrects it. Nothing here logs or audits the content or the extracted values.

Accepted: plain text (.txt, .csv) and text-based PDF (.pdf). A PDF is read with ``pypdf``
(pure Python; it never runs scripts or opens links) under tight limits: 20 pages, small
decompression budgets, no external decoders. Encrypted PDFs, PDFs with active content
(JavaScript, launch, URI or submit actions, embedded files, open actions) and PDFs with no
text layer (scans; there is no OCR) are refused. The stored file is the original upload;
only the extracted text is classified.
"""

from __future__ import annotations

import io
import logging
import ntpath
import posixpath
import re
import warnings
from dataclasses import dataclass
from datetime import date

from pypdf import Configuration, PdfReader, apply_configuration
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, PdfObject

from app.core.exceptions import AppError

# pypdf reports parser trouble through its own logger. Those lines could echo bits of a
# file, so they are switched off: the result code is what the service records.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024  # same limit as HRIS documents
MAX_DOCUMENTS_PER_REQUEST = 5
MAX_DOCUMENTS_PER_USER = 20
MAX_DOCUMENT_BYTES_PER_USER = 10 * 1024 * 1024
MAX_FILENAME = 100
MAX_FIELD_VALUE = 80

ALLOWED_TYPES = {".txt": "text/plain", ".csv": "text/csv", ".pdf": "application/pdf"}
ACCEPTED_TEXT = "Only .txt, .csv and text-based .pdf files are accepted."
MAX_PDF_PAGES = 20
MAX_PDF_TEXT = 100_000  # characters of extracted text that are classified; the rest is cut
MAX_PDF_OBJECTS = 20_000  # objects visited by the active-content check
_PDF_MAGIC = b"%PDF-"
# Names that make a PDF do something on its own: scripts, launching programs, opening
# links or submitting forms, carrying files, or acting when opened. Checked as dictionary
# keys and as name values (``/S /Launch``) on every object reachable from the trailer.
_PDF_ACTIVE_NAMES = frozenset(
    {
        "/JS", "/JavaScript", "/Launch", "/EmbeddedFile", "/EmbeddedFiles", "/OpenAction",
        "/AA", "/URI", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE", "/RichMedia", "/XFA",
    }
)  # fmt: skip
# Quick first pass over the raw bytes; the object walk above also sees compressed object
# streams and escaped names (``/J#53``).
_PDF_ACTIVE_RAW = re.compile(
    rb"/(?:JS|JavaScript|Launch|EmbeddedFiles?|OpenAction|URI|SubmitForm|ImportData|GoToR"
    rb"|GoToE|RichMedia|XFA)(?![A-Za-z0-9])"
)
# Resource limits for one PDF (pypdf defaults are 75 MB per stream).
_PDF_LIMITS = Configuration(
    maximum_declared_stream_length=MAX_DOCUMENT_BYTES,
    array_based_stream_maximum_output_length=8 * 1024 * 1024,
    zlib_maximum_output_length=8 * 1024 * 1024,
    zlib_maximum_recovery_input_length=MAX_DOCUMENT_BYTES,
    lzw_maximum_output_length=8 * 1024 * 1024,
    run_length_maximum_output_length=8 * 1024 * 1024,
    brotli_maximum_output_length=8 * 1024 * 1024,
    jbig2_maximum_output_length=1024 * 1024,
    jbig2dec_binary=None,  # never start an external decoder
    image_maximum_buffer_size=8 * 1024 * 1024,
    array_maximum_element_count=20_000,
    dictionary_maximum_element_count=20_000,
    stream_decoding_work_maximum_length=32 * 1024 * 1024,
    stream_parsing_work_maximum_count=500_000,
    page_tree_maximum_entries=1_000,
    page_tree_maximum_depth=20,
    page_tree_maximum_page_entries=1_000,
    xform_maximum_invocations_per_extraction=200,
    xmp_maximum_input_length=1024 * 1024,
    outline_maximum_entries=5_000,
)
# Any of these anywhere in the name ("invoice.exe.txt") is refused.
EXECUTABLE_EXTENSIONS = frozenset(
    {
        "exe", "dll", "com", "bat", "cmd", "msi", "scr", "ps1", "psm1", "vbs", "vbe", "js",
        "jse", "mjs", "wsf", "hta", "jar", "sh", "bash", "py", "pl", "rb", "php", "html",
        "htm", "xhtml", "svg", "lnk", "app", "apk", "iso", "docm", "xlsm", "pptm",
    }
)  # fmt: skip
# First bytes of executables and of binary formats that are not text.
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe")
_BINARY_MAGIC = (b"%PDF", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"\xd0\xcf\x11\xe0")
_ACTIVE_CONTENT = re.compile(
    r"<\s*script|<\?php|<%|<\s*html|<\s*iframe|<\s*svg|<\s*object|<\s*embed"
    r"|javascript\s*:|vbscript\s*:|\bon(?:error|load)\s*=",
    re.IGNORECASE,
)
# Spreadsheet formula injection: a CSV cell that a spreadsheet would run.
_FORMULA_CELL = re.compile(r"^\s*(?:[=@]|[+\-]\s*[A-Za-z(])")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class DocumentRejected(AppError):
    status_code = 422
    code = "document_rejected"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message, code=code)
        self.field = "file"


class DocumentTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


@dataclass(frozen=True)
class CheckedDocument:
    filename: str
    content_type: str
    text: str
    pages: int | None = None  # PDF only


def safe_filename(raw: str | None) -> str:
    """Drop any path, control characters and odd symbols. Never empty."""
    base = ntpath.basename(posixpath.basename((raw or "").replace("\x00", "")))
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if len(base) > MAX_FILENAME:
        stem, dot, ext = base.rpartition(".")
        base = f"{stem[: MAX_FILENAME - len(ext) - 1]}.{ext}" if dot else base[:MAX_FILENAME]
    return base or "document.txt"


def check_upload(raw_name: str | None, data: bytes) -> CheckedDocument:
    """Allow-list check of one upload. Raises ``DocumentRejected`` or ``DocumentTooLarge``."""
    name = safe_filename(raw_name)
    parts = [x.lower() for x in name.split(".")[1:]]
    if any(x in EXECUTABLE_EXTENSIONS for x in parts):
        raise DocumentRejected("Executable files are not accepted.", code="executable_content")
    ext = f".{parts[-1]}" if parts else ""
    if ext not in ALLOWED_TYPES:
        raise DocumentRejected(ACCEPTED_TEXT, code="file_type")
    if not data:
        raise DocumentRejected("The file is empty.", code="file_empty")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge("The file is larger than 2 MB.")
    if data.startswith(_EXECUTABLE_MAGIC):
        raise DocumentRejected("Executable files are not accepted.", code="executable_content")
    if ext == ".pdf":
        text, pages = read_pdf(data)
        return CheckedDocument(name, ALLOWED_TYPES[ext], text, pages)
    if data.startswith(_BINARY_MAGIC):
        raise DocumentRejected(
            "The file is not plain text. A .txt or .csv file must contain text.", code="not_text"
        )
    try:
        text = data.removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentRejected("The file must be UTF-8 text.", code="not_text") from exc
    if _CONTROL.search(text):
        raise DocumentRejected("The file contains binary data.", code="not_text")
    if text.lstrip().startswith("#!") or _ACTIVE_CONTENT.search(text):
        raise DocumentRejected(
            "The file contains script or markup, which is not accepted.", code="executable_content"
        )
    if ext == ".csv" and any(
        _FORMULA_CELL.match(cell) for line in text.splitlines() for cell in line.split(",")
    ):
        raise DocumentRejected(
            "The file contains spreadsheet formulas, which are not accepted.",
            code="executable_content",
        )
    return CheckedDocument(name, ALLOWED_TYPES[ext], text)


# --- PDF ----------------------------------------------------------------------------------


def _unreadable() -> DocumentRejected:
    return DocumentRejected(
        "The PDF could not be read. Save it again as a PDF and retry.", code="pdf_unreadable"
    )


def _has_active_content(reader: PdfReader) -> bool:
    """Walk every object reachable from the trailer (streams are not decoded).

    Raises ``DocumentRejected`` (pdf_unreadable) if the tree is larger than
    ``MAX_PDF_OBJECTS``: a fast failure instead of a long walk.
    """
    seen: set[tuple[int, int]] = set()
    stack: list[PdfObject] = [reader.trailer]
    visited = 0
    while stack:
        obj = stack.pop()
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in seen:
                continue
            seen.add(key)
            resolved = obj.get_object()
            if resolved is None:
                continue
            obj = resolved
        visited += 1
        if visited > MAX_PDF_OBJECTS:
            raise _unreadable()
        if isinstance(obj, NameObject):
            if str(obj) in _PDF_ACTIVE_NAMES:
                return True
        elif isinstance(obj, DictionaryObject):
            for k in obj:
                if str(k) in _PDF_ACTIVE_NAMES:
                    return True
                if k != "/Encrypt":
                    stack.append(obj.raw_get(k))
        elif isinstance(obj, ArrayObject):
            stack.extend(obj)
    return False


def read_pdf(data: bytes) -> tuple[str, int]:
    """(extracted text, page count) of a text-based PDF, or ``DocumentRejected``.

    Order: magic bytes, raw scan for active content, parse, encryption, page limit, object
    walk for active content, text extraction. Every parser failure is a 422, never a 500.
    """
    if not data.startswith(_PDF_MAGIC):
        raise DocumentRejected("The file is not a PDF.", code="not_pdf")
    if _PDF_ACTIVE_RAW.search(data):
        raise _active()
    try:
        with warnings.catch_warnings(), apply_configuration(_PDF_LIMITS):
            warnings.simplefilter("ignore")
            reader = PdfReader(io.BytesIO(data), strict=False, root_object_recovery_limit=1_000)
            if reader.is_encrypted:
                raise DocumentRejected(
                    "Password-protected or encrypted PDFs are not accepted.", code="pdf_encrypted"
                )
            pages = len(reader.pages)
            if pages == 0:
                raise _unreadable()
            if pages > MAX_PDF_PAGES:
                raise DocumentRejected(
                    f"The PDF has more than {MAX_PDF_PAGES} pages.", code="pdf_too_many_pages"
                )
            if _has_active_content(reader):
                raise _active()
            parts: list[str] = []
            size = 0
            for page in reader.pages:
                part = page.extract_text() or ""
                parts.append(part[: MAX_PDF_TEXT - size])
                size += len(parts[-1])
                if size >= MAX_PDF_TEXT:
                    break
    except DocumentRejected:
        raise
    except Exception as exc:  # any parser error in a hostile file is "unreadable"
        raise _unreadable() from exc
    text = _CONTROL.sub(" ", "\n".join(parts))
    if not text.strip():
        raise DocumentRejected(
            "The PDF has no text layer (for example a scan). There is no OCR: upload a PDF "
            "with selectable text or a .txt file.",
            code="pdf_no_text",
        )
    return text, pages


def _active() -> DocumentRejected:
    return DocumentRejected(
        "The PDF contains scripts, links, actions or attached files, which are not accepted.",
        code="pdf_active_content",
    )


# --- Classification -----------------------------------------------------------------------

KINDS: dict[str, str] = {
    "medical_report": "Medical report",
    "expense_receipt": "Receipt or invoice",
    "contract": "Contract or signed form",
    "other": "Identity or other document",
}
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "medical_report": (
        "medical report", "sick note", "doctor", "physician", "diagnosis", "hospital",
        "clinic", "patient", "unfit for work", "sağlık raporu", "hastane", "doktor",
        "hekim", "istirahat", "tanı", "hasta", "poliklinik",
    ),
    "expense_receipt": (
        "invoice", "receipt", "total", "subtotal", "vat", "amount due", "paid", "payment",
        "fatura", "fiş", "toplam", "kdv", "tutar", "ödeme", "ara toplam",
    ),
    "contract": (
        "agreement", "contract", "signature", "signed", "hereby", "parties", "terms",
        "sözleşme", "imza", "taraflar", "madde", "işbu",
    ),
}  # fmt: skip
MIN_SCORE = 2  # fewer distinct keyword hits than this: "other"


def classify(text: str) -> tuple[str, tuple[str, ...]]:
    """(kind, matched keywords). Ties go to the order of ``_KEYWORDS``."""
    lowered = text.casefold()
    best, best_hits = "other", tuple[str, ...]()
    for kind, words in _KEYWORDS.items():
        hits = tuple(w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", lowered))
        if len(hits) > len(best_hits):
            best, best_hits = kind, hits
    if len(best_hits) < MIN_SCORE:
        return "other", best_hits
    return best, best_hits


# --- Extraction ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedField:
    name: str
    label: str
    value: str


_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_DATE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_CURRENCY = r"(?:TRY|TL|EUR|USD|GBP|₺|€|\$|£)"
_AMOUNT = re.compile(
    rf"(?P<c1>{_CURRENCY})?\s?"
    r"(?P<num>\d{1,3}(?:[., \u00a0]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2}|\d+)"
    rf"\s?(?P<c2>{_CURRENCY})?(?!\w)"
)
_TOTAL_LINE = re.compile(r"total|toplam|amount due|ödenecek|grand", re.IGNORECASE)
_REFERENCE = re.compile(
    r"\b(?P<what>invoice|receipt|report|contract|fatura|rapor|belge|sözleşme)"
    r"\s*(?:no|number|nr|numarası|#)\.?\s*[:#]?\s*(?P<ref>[A-Z0-9][A-Z0-9/-]{2,24})",
    re.IGNORECASE,
)
_CURRENCY_CODE = {"₺": "TRY", "TL": "TRY", "€": "EUR", "$": "USD", "£": "GBP"}
MAX_DATES = 5


def _dates(text: str) -> list[date]:
    found: list[tuple[int, date]] = []
    for m in _ISO_DATE.finditer(text):
        try:
            found.append((m.start(), date(int(m[1]), int(m[2]), int(m[3]))))
        except ValueError:
            continue
    for m in _DMY_DATE.finditer(text):  # day first, as written in Türkiye and most of Europe
        try:
            found.append((m.start(), date(int(m[3]), int(m[2]), int(m[1]))))
        except ValueError:
            continue
    out: list[date] = []
    for _, d in sorted(found):
        if d not in out:
            out.append(d)
    return out[:MAX_DATES]


def _number(raw: str) -> str | None:
    s = raw.replace(" ", "").replace("\u00a0", "")
    if re.search(r"[.,]\d{2}$", s):  # last separator with two digits is the decimal mark
        whole, frac = s[:-3], s[-2:]
    else:
        whole, frac = s, "00"
    whole = whole.replace(".", "").replace(",", "")
    if not whole.isdigit() or len(whole) > 12:
        return None
    return f"{int(whole)}.{frac}"


def _amounts(text: str) -> list[tuple[str, str | None, bool]]:
    """(amount, currency, on a total line). Dates are removed first so 12.03 is no amount.
    A bare integer counts only next to a currency sign."""
    out = []
    for line in text.splitlines():
        clean = _DMY_DATE.sub(" ", _ISO_DATE.sub(" ", line))
        for m in _AMOUNT.finditer(clean):
            cur = m["c1"] or m["c2"]
            num = m["num"]
            if cur is None and not re.search(r"[.,]\d{2}$", num):
                continue
            value = _number(num)
            if value is not None:
                code = _CURRENCY_CODE.get(cur, cur) if cur else None
                out.append((value, code, bool(_TOTAL_LINE.search(line))))
    return out


def extract(kind: str, text: str) -> list[ExtractedField]:
    """Suggested fields for ``kind``. Short values only; no national ID numbers or names."""
    fields: list[ExtractedField] = []
    dates = _dates(text)
    ref = _REFERENCE.search(text)
    if kind == "medical_report":
        if len(dates) >= 2:
            start, end = min(dates), max(dates)
            fields += [
                ExtractedField("rest_start", "Rest from", start.isoformat()),
                ExtractedField("rest_end", "Rest until", end.isoformat()),
                ExtractedField("rest_days", "Calendar days", str((end - start).days + 1)),
            ]
        elif dates:
            fields.append(ExtractedField("report_date", "Report date", dates[0].isoformat()))
        if ref:
            fields.append(ExtractedField("reference", "Report number", ref["ref"]))
    elif kind == "expense_receipt":
        amounts = _amounts(text)
        totals = [a for a in amounts if a[2]]
        pick = totals[-1] if totals else max(amounts, key=lambda a: float(a[0]), default=None)
        if pick is not None:
            fields.append(ExtractedField("total_amount", "Total amount", pick[0]))
            currency = pick[1] or next((a[1] for a in amounts if a[1]), None)
            if currency:
                fields.append(ExtractedField("currency", "Currency", currency))
        if dates:
            fields.append(ExtractedField("document_date", "Date", dates[0].isoformat()))
        if ref:
            fields.append(ExtractedField("reference", "Invoice or receipt number", ref["ref"]))
    elif kind == "contract":
        if dates:
            fields.append(ExtractedField("effective_date", "Date", dates[0].isoformat()))
        signed = re.search(r"\b(signed|signature|imza|imzalı)\b", text, re.IGNORECASE)
        fields.append(ExtractedField("signed", "Mentions a signature", "yes" if signed else "no"))
        if ref:
            fields.append(ExtractedField("reference", "Contract number", ref["ref"]))
    else:
        fields += [
            ExtractedField(f"date_{i}", "Date", d.isoformat()) for i, d in enumerate(dates, 1)
        ]
        if ref:
            fields.append(ExtractedField("reference", "Reference number", ref["ref"]))
    return [ExtractedField(f.name, f.label, f.value[:MAX_FIELD_VALUE]) for f in fields]


@dataclass(frozen=True)
class Analysis:
    kind: str
    matched: tuple[str, ...]
    fields: tuple[ExtractedField, ...]


def analyse(text: str) -> Analysis:
    kind, matched = classify(text)
    return Analysis(kind, matched, tuple(extract(kind, text)))
