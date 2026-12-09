"""Document processing for workflow requests (pure domain; FR-WORKFLOW-012, T51).

Rule-based, not AI: an allow-list check of the upload, then keyword scoring to suggest a
document kind, then regular expressions to suggest dates, amounts and reference numbers.
The result is a *suggestion*. It is shown as "suggested, not verified" until an approver
confirms or corrects it. Nothing here logs or audits the content or the extracted values.

Only plain text is accepted (.txt, .csv). PDF would need a parser that is not in the lock
file, so it is refused rather than half-read.
"""

from __future__ import annotations

import ntpath
import posixpath
import re
from dataclasses import dataclass
from datetime import date

from app.core.exceptions import AppError

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024  # same limit as HRIS documents
MAX_DOCUMENTS_PER_REQUEST = 5
MAX_DOCUMENTS_PER_USER = 20
MAX_DOCUMENT_BYTES_PER_USER = 10 * 1024 * 1024
MAX_FILENAME = 100
MAX_FIELD_VALUE = 80

ALLOWED_TYPES = {".txt": "text/plain", ".csv": "text/csv"}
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
        raise DocumentRejected("Only .txt and .csv files are accepted.", code="file_type")
    if not data:
        raise DocumentRejected("The file is empty.", code="file_empty")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge("The file is larger than 2 MB.")
    if data.startswith(_EXECUTABLE_MAGIC):
        raise DocumentRejected("Executable files are not accepted.", code="executable_content")
    if data.startswith(_BINARY_MAGIC):
        raise DocumentRejected(
            "The file is not plain text. Only .txt and .csv files are accepted.", code="not_text"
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
