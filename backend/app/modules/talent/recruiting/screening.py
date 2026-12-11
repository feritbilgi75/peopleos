"""Module 2 recruitment and applicant tracking: pure CV screening (explainable, no AI).

``screen`` sees only the CV text and the requisition's terms. Its signature has no name,
e-mail, source, age or any other personal field, so none can reach the score. The score is
the matched share of term weight. It is advice for a person: it never moves a stage and
never rejects anyone, even when a required skill is missing.

``check_cv_file`` turns an uploaded CV file into that text (bottom of this file). The type
comes from the first bytes, not the name: ``%PDF-`` is a PDF, anything else must be UTF-8
text. A PDF is read with ``pypdf`` (pure Python; it never runs scripts or opens links) under
tight limits. Encrypted PDFs, PDFs with active content (JavaScript, launch, URI or submit
actions, embedded files, open actions), PDFs with more than 20 pages, broken PDFs and PDFs
with no text layer (scans; there is no OCR) are refused with 422. The same rules as the
workflow documents of Module 4, written here again because modules do not share code.
"""

from __future__ import annotations

import io
import logging
import ntpath
import posixpath
import re
import warnings
from collections.abc import Sequence
from dataclasses import dataclass

from pypdf import Configuration, PdfReader, apply_configuration
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, PdfObject

from app.core.exceptions import AppError

RULES_VERSION = "kw-1"
SNIPPET_RADIUS = 40
MAX_SNIPPETS = 2

NO_TEXT_NOTE = "No text to screen."
NO_TERMS_NOTE = "This requisition has no skills or keywords to match."


@dataclass(frozen=True)
class SkillTerm:
    """A requisition skill: its name, known synonyms, weight (1-5) and whether it is required."""

    key: str
    name: str
    synonyms: tuple[str, ...]
    weight: int
    required: bool = False


@dataclass(frozen=True)
class KeywordTerm:
    """An extra free term the hiring manager added."""

    term: str
    weight: int


@dataclass(frozen=True)
class TermResult:
    kind: str  # "skill" | "keyword"
    label: str
    weight: int
    required: bool
    matched: bool
    matched_on: str | None
    snippets: tuple[str, ...]


@dataclass(frozen=True)
class ScreeningResult:
    score: float  # 0-100, one decimal
    rules_version: str
    matched_weight: int
    total_weight: int
    terms: tuple[TermResult, ...]
    missing_required: tuple[str, ...]
    note: str | None


def _pattern(term: str) -> re.Pattern[str]:
    # Whole-word match that also works for terms such as "C++" or "node.js".
    return re.compile(rf"(?<!\w){re.escape(term.strip())}(?!\w)", re.IGNORECASE)


def _snippet(text: str, start: int, end: int) -> str:
    lo = max(0, start - SNIPPET_RADIUS)
    hi = min(len(text), end + SNIPPET_RADIUS)
    body = " ".join(text[lo:hi].split())
    return f"{'…' if lo > 0 else ''}{body}{'…' if hi < len(text) else ''}"


def _find(text: str, forms: Sequence[str]) -> tuple[str | None, tuple[str, ...]]:
    """The first form that matched, and up to two snippets (one per distinct place)."""
    first: str | None = None
    snippets: list[str] = []
    spans: list[tuple[int, int]] = []
    for form in forms:
        if not form.strip():
            continue
        for m in _pattern(form).finditer(text):
            if first is None:
                first = form
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue
            spans.append((m.start(), m.end()))
            if len(snippets) < MAX_SNIPPETS:
                snippets.append(_snippet(text, m.start(), m.end()))
    return first, tuple(snippets)


def _score(matched: int, total: int) -> float:
    if total <= 0:
        return 0.0
    # Integer arithmetic, half up: the same input always gives the same score.
    tenths = (matched * 2000 + total) // (2 * total)
    return tenths / 10


def screen(
    cv_text: str, skills: Sequence[SkillTerm], keywords: Sequence[KeywordTerm]
) -> ScreeningResult:
    text = cv_text or ""
    has_text = bool(text.strip())
    results: list[TermResult] = []
    for s in skills:
        forms = [s.name, *s.synonyms]
        used, snippets = _find(text, forms) if has_text else (None, ())
        results.append(
            TermResult("skill", s.name, s.weight, s.required, used is not None, used, snippets)
        )
    for k in keywords:
        used, snippets = _find(text, [k.term]) if has_text else (None, ())
        results.append(
            TermResult("keyword", k.term, k.weight, False, used is not None, used, snippets)
        )

    total = sum(r.weight for r in results)
    matched = sum(r.weight for r in results if r.matched)
    missing = tuple(r.label for r in results if r.required and not r.matched)
    note = NO_TEXT_NOTE if not has_text else (NO_TERMS_NOTE if total == 0 else None)
    return ScreeningResult(
        score=_score(matched, total),
        rules_version=RULES_VERSION,
        matched_weight=matched,
        total_weight=total,
        terms=tuple(results),
        missing_required=missing,
        note=note,
    )


# --- CV files (FR-ATS-002 file upload) ------------------------------------------------------

# pypdf reports parser trouble through its own logger. Those lines could echo bits of a CV,
# so they are switched off: the result code is what the service records.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)

MAX_CV_FILE_BYTES = 2 * 1024 * 1024
MAX_CV_FILENAME = 100
MAX_CV_PDF_PAGES = 20
MAX_CV_PDF_TEXT = 100_000  # characters read from a PDF before the 20 000 CV limit cuts it
MAX_CV_PDF_OBJECTS = 20_000  # objects visited by the active-content check
CV_ACCEPTED = "Only .txt and text-based .pdf files are accepted."
CV_PDF = "application/pdf"
CV_TEXT = "text/plain"
_CV_EXTENSIONS = {".txt": CV_TEXT, ".pdf": CV_PDF}
_PDF_MAGIC = b"%PDF-"
# Names that make a PDF do something on its own: scripts, launching programs, opening links
# or submitting forms, carrying files, or acting when opened. Checked as dictionary keys and
# as name values (``/S /Launch``) on every object reachable from the trailer.
_PDF_ACTIVE_NAMES = frozenset(
    {
        "/JS", "/JavaScript", "/Launch", "/EmbeddedFile", "/EmbeddedFiles", "/OpenAction",
        "/AA", "/URI", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE", "/RichMedia", "/XFA",
    }
)  # fmt: skip
# Quick first pass over the raw bytes; the object walk also sees compressed object streams
# and escaped names (``/J#53``).
_PDF_ACTIVE_RAW = re.compile(
    rb"/(?:JS|JavaScript|Launch|EmbeddedFiles?|OpenAction|URI|SubmitForm|ImportData|GoToR"
    rb"|GoToE|RichMedia|XFA)(?![A-Za-z0-9])"
)
_PDF_LIMITS = Configuration(
    maximum_declared_stream_length=MAX_CV_FILE_BYTES,
    array_based_stream_maximum_output_length=8 * 1024 * 1024,
    zlib_maximum_output_length=8 * 1024 * 1024,
    zlib_maximum_recovery_input_length=MAX_CV_FILE_BYTES,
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
# First bytes of executables and of binary formats that are not text.
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe")
_BINARY_MAGIC = (b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"\xd0\xcf\x11\xe0")
_ACTIVE_TEXT = re.compile(
    r"<\s*script|<\?php|<%|<\s*html|<\s*iframe|<\s*svg|<\s*object|<\s*embed"
    r"|javascript\s*:|vbscript\s*:|\bon(?:error|load)\s*=",
    re.IGNORECASE,
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class CvFileRejected(AppError):
    status_code = 422
    code = "cv_file_rejected"

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message, code=code)
        self.field = "file"


class CvFileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


@dataclass(frozen=True)
class CheckedCvFile:
    filename: str
    content_type: str  # detected from the bytes
    text: str
    pages: int | None = None  # PDF only


def safe_cv_filename(raw: str | None) -> str:
    """Drop any path, control characters and odd symbols. Never empty."""
    base = ntpath.basename(posixpath.basename((raw or "").replace("\x00", "")))
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if len(base) > MAX_CV_FILENAME:
        stem, dot, ext = base.rpartition(".")
        base = f"{stem[: MAX_CV_FILENAME - len(ext) - 1]}.{ext}" if dot else base[:MAX_CV_FILENAME]
    return base or "cv.txt"


def check_cv_file(raw_name: str | None, data: bytes) -> CheckedCvFile:
    """Check one CV upload and extract its text. Raises ``CvFileRejected`` (422) or
    ``CvFileTooLarge`` (413). The type is read from the first bytes; the name must agree."""
    name = safe_cv_filename(raw_name)
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in _CV_EXTENSIONS:
        raise CvFileRejected(CV_ACCEPTED, code="file_type")
    if not data:
        raise CvFileRejected("The file is empty.", code="file_empty")
    if len(data) > MAX_CV_FILE_BYTES:
        raise CvFileTooLarge("The file is larger than 2 MB.")
    if data.startswith(_EXECUTABLE_MAGIC):
        raise CvFileRejected("Executable files are not accepted.", code="executable_content")
    detected = CV_PDF if data.startswith(_PDF_MAGIC) else CV_TEXT
    if detected != _CV_EXTENSIONS[ext]:
        raise CvFileRejected(
            "The file content does not match its name. " + CV_ACCEPTED, code="file_type_mismatch"
        )
    if detected == CV_PDF:
        text, pages = read_cv_pdf(data)
        return CheckedCvFile(name, CV_PDF, text, pages)
    if data.startswith(_BINARY_MAGIC):
        raise CvFileRejected("The file is not plain text.", code="not_text")
    try:
        text = data.removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CvFileRejected("The file must be UTF-8 text.", code="not_text") from exc
    if _CONTROL.search(text):
        raise CvFileRejected("The file contains binary data.", code="not_text")
    if text.lstrip().startswith("#!") or _ACTIVE_TEXT.search(text):
        raise CvFileRejected(
            "The file contains script or markup, which is not accepted.", code="executable_content"
        )
    if not text.strip():
        raise CvFileRejected("The file has no text.", code="file_empty")
    return CheckedCvFile(name, CV_TEXT, text)


def _unreadable() -> CvFileRejected:
    return CvFileRejected(
        "The PDF could not be read. Save it again as a PDF and retry.", code="pdf_unreadable"
    )


def _active() -> CvFileRejected:
    return CvFileRejected(
        "The PDF contains scripts, links, actions or attached files, which are not accepted.",
        code="pdf_active_content",
    )


def _has_active_content(reader: PdfReader) -> bool:
    """Walk every object reachable from the trailer (streams are not decoded). A tree larger
    than ``MAX_CV_PDF_OBJECTS`` is refused as unreadable: a fast failure, not a long walk."""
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
        if visited > MAX_CV_PDF_OBJECTS:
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


def read_cv_pdf(data: bytes) -> tuple[str, int]:
    """(extracted text, page count) of a text-based PDF, or ``CvFileRejected``.

    Order: magic bytes, raw scan for active content, parse, encryption, page limit, object
    walk for active content, text extraction. Every parser failure is a 422, never a 500.
    """
    if not data.startswith(_PDF_MAGIC):
        raise CvFileRejected("The file is not a PDF.", code="not_pdf")
    if _PDF_ACTIVE_RAW.search(data):
        raise _active()
    try:
        with warnings.catch_warnings(), apply_configuration(_PDF_LIMITS):
            warnings.simplefilter("ignore")
            reader = PdfReader(io.BytesIO(data), strict=False, root_object_recovery_limit=1_000)
            if reader.is_encrypted:
                raise CvFileRejected(
                    "Password-protected or encrypted PDFs are not accepted.", code="pdf_encrypted"
                )
            pages = len(reader.pages)
            if pages == 0:
                raise _unreadable()
            if pages > MAX_CV_PDF_PAGES:
                raise CvFileRejected(
                    f"The PDF has more than {MAX_CV_PDF_PAGES} pages.", code="pdf_too_many_pages"
                )
            if _has_active_content(reader):
                raise _active()
            parts: list[str] = []
            size = 0
            for page in reader.pages:
                part = page.extract_text() or ""
                parts.append(part[: MAX_CV_PDF_TEXT - size])
                size += len(parts[-1])
                if size >= MAX_CV_PDF_TEXT:
                    break
    except CvFileRejected:
        raise
    except Exception as exc:  # any parser error in a hostile file is "unreadable"
        raise _unreadable() from exc
    text = _CONTROL.sub(" ", "\n".join(parts))
    if not text.strip():
        raise CvFileRejected(
            "The PDF has no text layer (for example a scan). There is no OCR: upload a PDF "
            "with selectable text or a .txt file.",
            code="pdf_no_text",
        )
    return text, pages
