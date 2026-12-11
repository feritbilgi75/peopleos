"""Module 2 onboarding and offboarding: checklist rules (pure).

No web, database or schema-library imports. The service passes plain values in and gets
plain values or a ``ChecklistRuleError`` back. This file knows:

- the vocabularies (kinds, categories, statuses),
- how a template turns into tasks, documents and access grants,
- who gets each task, and when it is due,
- which task status moves are allowed,
- what blocks closing a case, and the progress text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

KINDS = ("onboarding", "offboarding")
CATEGORIES = ("task", "document", "access_grant", "access_revoke")
OWNER_KINDS = ("hr", "manager", "self", "department")
TASK_STATUSES = ("open", "done", "blocked", "skipped")
DOCUMENT_STATUSES = ("missing", "received", "verified", "waived")
GRANT_STATUSES = ("requested", "active", "revoked")
CASE_STATUSES = ("draft", "pending_approval", "active", "completed", "cancelled", "rejected")
OPEN_CASE_STATUSES = ("draft", "pending_approval", "active")
CLOSED_CASE_STATUSES = ("completed", "cancelled", "rejected")
# Same codes as the HRIS termination reasons. Module 2 may not import Module 1 rules.
EXIT_REASONS = ("resignation", "retirement", "end_of_contract", "dismissal", "redundancy")
# The PeopleOS sign-in itself. Not a template choice: when Module 1 ends the job, the identity
# port closes the account and the case records it as an access row revoked automatically.
# Every other system (e-mail, VPN, badge, ...) is a record that a person updates by hand.
SIGN_IN_SYSTEM = "peopleos"
SIGN_IN_SYSTEM_NAME = "PeopleOS sign-in"
DOCUMENT_TYPES = (
    "id_copy",
    "signed_contract",
    "bank_details",
    "tax_form",
    "diploma",
    "equipment_return_form",
    "exit_interview_form",
    "confidentiality_agreement",
)
RESOLVED_DOCUMENT_STATUSES = frozenset({"verified", "waived"})
CLOSED_TASK_STATUSES = frozenset({"done", "skipped"})

MAX_ITEMS = 60
MIN_OFFSET_DAYS = -90
MAX_OFFSET_DAYS = 365
MAX_TITLE = 120
MAX_NOTE = 500
# Company domain of the fictional organisation. Work addresses are made from the name.
WORK_EMAIL_DOMAIN = "corvane.example"
DEFAULT_LOCATION = "To be confirmed"


class ChecklistRuleError(Exception):
    """A rule was broken. ``code`` is stable, ``field`` names the input."""

    def __init__(self, message: str, *, code: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.field = field


@dataclass(frozen=True)
class ItemSpec:
    """One line of a template."""

    title: str
    category: str
    owner_kind: str
    owner_department_id: int | None
    offset_days: int
    system_key: str | None
    document_type: str | None


@dataclass(frozen=True)
class Assignee:
    employee_id: int | None
    role: str | None  # "hr" when the task goes to the whole HR group


@dataclass(frozen=True)
class TaskDraft:
    title: str
    category: str
    assignee: Assignee
    due_date: date
    system_key: str | None


@dataclass(frozen=True)
class DocumentDraft:
    document_type: str
    due_date: date


@dataclass(frozen=True)
class CasePlan:
    tasks: list[TaskDraft]
    documents: list[DocumentDraft]
    grant_systems: list[str]  # access to record as requested (joiners)
    revoke_systems: list[str]  # systems whose access must be revoked (leavers)


# --- Template validation ----------------------------------------------------------------


def validate_items(kind: str, items: Sequence[ItemSpec]) -> None:
    if kind not in KINDS:
        raise ChecklistRuleError("Unknown checklist kind.", code="invalid_kind", field="kind")
    if not items:
        raise ChecklistRuleError(
            "A template needs at least one item.", code="no_items", field="items"
        )
    if len(items) > MAX_ITEMS:
        raise ChecklistRuleError(
            f"A template can have at most {MAX_ITEMS} items.", code="too_many_items", field="items"
        )
    for i, it in enumerate(items):
        where = f"items[{i}]"
        if not it.title.strip() or len(it.title) > MAX_TITLE:
            raise ChecklistRuleError(
                f"A title has 1 to {MAX_TITLE} characters.", code="invalid_title", field=where
            )
        if it.category not in CATEGORIES:
            raise ChecklistRuleError("Unknown item category.", code="invalid_category", field=where)
        if it.owner_kind not in OWNER_KINDS:
            raise ChecklistRuleError("Unknown owner.", code="invalid_owner", field=where)
        if it.owner_kind == "department" and it.owner_department_id is None:
            raise ChecklistRuleError(
                "Pick the department that owns this item.", code="owner_department", field=where
            )
        if not MIN_OFFSET_DAYS <= it.offset_days <= MAX_OFFSET_DAYS:
            raise ChecklistRuleError(
                f"Offset days run from {MIN_OFFSET_DAYS} to {MAX_OFFSET_DAYS}.",
                code="invalid_offset",
                field=where,
            )
        if it.category in ("access_grant", "access_revoke") and not it.system_key:
            raise ChecklistRuleError(
                "An access item needs a system.", code="system_required", field=where
            )
        if it.category == "document" and it.document_type not in DOCUMENT_TYPES:
            raise ChecklistRuleError(
                "A document item needs a known document type.",
                code="document_type_required",
                field=where,
            )
        if kind == "onboarding" and it.category == "access_revoke":
            raise ChecklistRuleError(
                "Joiners do not get revoke items.", code="category_not_for_kind", field=where
            )
        if kind == "offboarding" and it.category == "access_grant":
            raise ChecklistRuleError(
                "Leavers do not get grant items.", code="category_not_for_kind", field=where
            )


def pick_template(
    candidates: Sequence[tuple[int, int | None]], department_id: int | None
) -> int | None:
    """Template id for a person. ``candidates`` are (template id, department id) of active
    templates of the right kind. A department template wins over the general one."""
    general: int | None = None
    for template_id, dept in candidates:
        if dept is not None and dept == department_id:
            return template_id
        if dept is None and general is None:
            general = template_id
    return general


# --- Plans ------------------------------------------------------------------------------


def due_date(effective: date, offset_days: int) -> date:
    """Offsets count from the start date (joiners) or the last working day (leavers)."""
    return effective + timedelta(days=offset_days)


def resolve_assignee(
    owner_kind: str,
    *,
    person_id: int | None,
    manager_id: int | None,
    department_head_id: int | None,
) -> Assignee:
    """Done once, when the case is activated. Missing owners fall back to the HR group."""
    hr = Assignee(None, "hr")
    if owner_kind == "manager":
        return Assignee(manager_id, None) if manager_id is not None else hr
    if owner_kind == "self":
        return Assignee(person_id, None) if person_id is not None else hr
    if owner_kind == "department":
        return Assignee(department_head_id, None) if department_head_id is not None else hr
    return hr


def plan_case(
    kind: str,
    items: Sequence[ItemSpec],
    effective: date,
    *,
    person_id: int | None,
    manager_id: int | None,
    head_of: Callable[[int | None], int | None],
    active_systems: Sequence[str] = (),
    system_names: dict[str, str] | None = None,
    system_owner: Callable[[str], int | None] | None = None,
) -> CasePlan:
    """Turn template items into tasks, documents and access records.

    Leavers get one revoke task per active access grant, even when the template does not
    list that system. A template revoke item for a system that is already in the list is
    not repeated.
    """
    names = system_names or {}
    tasks: list[TaskDraft] = []
    documents: list[DocumentDraft] = []
    grant_systems: list[str] = []
    revoke_systems: list[str] = []
    for it in items:
        due = due_date(effective, it.offset_days)
        if it.category == "document":
            assert it.document_type is not None
            documents.append(DocumentDraft(it.document_type, due))
            continue
        who = resolve_assignee(
            it.owner_kind,
            person_id=person_id,
            manager_id=manager_id,
            department_head_id=head_of(it.owner_department_id),
        )
        if it.category == "access_grant" and it.system_key:
            if it.system_key in grant_systems:
                continue
            grant_systems.append(it.system_key)
        if it.category == "access_revoke" and it.system_key:
            if it.system_key in revoke_systems:
                continue
            revoke_systems.append(it.system_key)
        tasks.append(TaskDraft(it.title, it.category, who, due, it.system_key))
    if kind == "offboarding":
        for key in active_systems:
            if key in revoke_systems:
                continue
            revoke_systems.append(key)
            owner_dept = system_owner(key) if system_owner else None
            who = resolve_assignee(
                "department" if owner_dept is not None else "hr",
                person_id=person_id,
                manager_id=manager_id,
                department_head_id=head_of(owner_dept),
            )
            label = names.get(key, key)
            tasks.append(
                TaskDraft(f"Revoke access to {label}", "access_revoke", who, effective, key)
            )
    return CasePlan(tasks, documents, grant_systems, revoke_systems)


# --- Task status ------------------------------------------------------------------------


def check_task_move(old: str, new: str, *, is_hr: bool, category: str, note: str) -> None:
    """Allowed moves: open -> done | blocked | skipped, blocked -> open | done | skipped.
    ``done`` and ``skipped`` are final. Only HR skips. Access tasks need an evidence note."""
    if new not in TASK_STATUSES:
        raise ChecklistRuleError("Unknown task status.", code="invalid_status", field="status")
    if old in CLOSED_TASK_STATUSES:
        raise ChecklistRuleError(
            "This task is closed and cannot change.", code="task_closed", field="status"
        )
    if new == old:
        raise ChecklistRuleError(
            "The task already has this status.", code="no_change", field="status"
        )
    if new == "skipped" and not is_hr:
        raise ChecklistRuleError("Only HR can skip a task.", code="skip_hr_only", field="status")
    text = note.strip()
    if new in ("blocked", "skipped") and not text:
        raise ChecklistRuleError("Say why in the note.", code="note_required", field="note")
    if new == "done" and category in ("access_grant", "access_revoke") and len(text) < 3:
        raise ChecklistRuleError(
            "Access tasks need a note that says what was done and where it can be checked.",
            code="evidence_required",
            field="note",
        )
    if len(text) > MAX_NOTE:
        raise ChecklistRuleError(
            f"A note has at most {MAX_NOTE} characters.", code="note_too_long", field="note"
        )


def is_overdue(status: str, due: date | None, today: date) -> bool:
    return status in ("open", "blocked") and due is not None and due < today


# --- Closing a case and progress --------------------------------------------------------


def close_blockers(
    kind: str,
    *,
    open_tasks: int,
    unresolved_documents: int,
    active_systems: Collection[str],
    effective: date,
    today: date,
) -> tuple[str, str] | None:
    """(code, message) for the first thing that stops closing, or None when the case can close.
    Access is checked first: a leaver with live access can never be closed."""
    if kind == "offboarding" and active_systems:
        return ("access_still_active", "Revoke access before closing the case.")
    if open_tasks:
        return ("tasks_open", f"{open_tasks} task(s) are still open.")
    if unresolved_documents:
        return ("documents_open", f"{unresolved_documents} document(s) are not verified or waived.")
    if kind == "offboarding" and effective > today:
        return ("exit_date_not_reached", "The last working day has not come yet.")
    return None


def progress(tasks: Sequence[str], documents: Sequence[str]) -> tuple[int, int]:
    """(done, total) over tasks (done or skipped) and documents (verified or waived)."""
    done = sum(1 for s in tasks if s in CLOSED_TASK_STATUSES)
    done += sum(1 for s in documents if s in RESOLVED_DOCUMENT_STATUSES)
    return done, len(tasks) + len(documents)


def progress_text(done: int, total: int) -> str:
    return f"{done} of {total} done" if total else "No items yet"


# --- Names ------------------------------------------------------------------------------


def split_name(display_name: str) -> tuple[str, str]:
    parts = display_name.strip().rsplit(" ", 1)
    if len(parts) == 1:
        return parts[0], parts[0]
    return parts[0].strip(), parts[1].strip()


def _ascii(text: str) -> str:
    folded = text.lower().replace("ı", "i")
    plain = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", plain)


def work_email(first: str, last: str, attempt: int = 0) -> str:
    """first.last@domain, with a number from the second attempt on (clash with another person)."""
    local = f"{_ascii(first) or 'new'}.{_ascii(last) or 'starter'}"
    suffix = str(attempt + 1) if attempt else ""
    return f"{local}{suffix}@{WORK_EMAIL_DOMAIN}"


# --- Files on tasks and documents -------------------------------------------------------

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES_PER_ITEM = 10
MAX_FILENAME = 120
# Extension -> content type. The first bytes must agree; the client's header is ignored.
FILE_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
_PNG = b"\x89PNG\r\n\x1a\n"


def sniff(data: bytes) -> str | None:
    """Content type from the first bytes. Plain text is UTF-8 without control bytes."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(_PNG):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if any(ord(ch) < 32 and ch not in "\t\r\n" for ch in text):
        return None
    return "text/plain"


def safe_filename(name: str | None) -> str:
    """The last path part, letters, digits, dot, dash, underscore and space only."""
    base = re.split(r"[\\/]", name or "")[-1].strip()
    cleaned = re.sub(r"[^\w .\-]", "_", base, flags=re.ASCII).strip(" .")
    return cleaned[-MAX_FILENAME:] if cleaned else ""


def check_file(filename: str | None, data: bytes) -> tuple[str, str]:
    """(clean name, content type), or a ``ChecklistRuleError``."""
    name = safe_filename(filename)
    if not name:
        raise ChecklistRuleError("Give the file a name.", code="file_name", field="file")
    if not data:
        raise ChecklistRuleError("The file is empty.", code="file_empty", field="file")
    if len(data) > MAX_FILE_BYTES:
        raise ChecklistRuleError("The file is larger than 2 MB.", code="file_too_large")
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    expected = FILE_TYPES.get(ext)
    if expected is None:
        raise ChecklistRuleError(
            "Only PDF, TXT, PNG and JPG files are accepted.", code="file_type", field="file"
        )
    if sniff(data) != expected:
        raise ChecklistRuleError(
            "The file content does not match its type.", code="file_content", field="file"
        )
    return name, expected
