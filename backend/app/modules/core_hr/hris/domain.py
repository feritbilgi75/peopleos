"""HRIS rules as pure functions: vocabularies, validation, file checks and access policy.

No web, database or schema-library imports (checked by tests/architecture). The service
passes plain values in and gets a decision or an ``AppError`` back.
"""

from __future__ import annotations

import ntpath
import posixpath
import re
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.exceptions import AppError, Conflict
from app.modules.core_hr.policy import relationship
from app.platform.identity.permissions import Permission, Principal

CONTRACT_TYPES = ("permanent", "fixed_term", "internship")
EMPLOYMENT_TYPES = ("full_time", "part_time", "contractor")
CHANGE_TYPES = (
    "hire",
    "promotion",
    "transfer",
    "title_change",
    "manager_change",
    "termination",
)
QUALIFICATION_KINDS = ("degree", "certificate", "language", "licence")
DOCUMENT_CATEGORIES = ("contract", "id_copy", "certificate", "payslip", "other")
DOCUMENT_VISIBILITY = ("employee", "hr_only")

# Termination reason code -> type. Module 3 labels leavers with the type.
TERMINATION_REASONS: Mapping[str, str] = {
    "resignation": "voluntary",
    "retirement": "voluntary",
    "end_of_contract": "involuntary",
    "dismissal": "involuntary",
    "redundancy": "involuntary",
}

DEFAULT_WEEKLY_HOURS: Mapping[str, Decimal] = {
    "full_time": Decimal("40"),
    "part_time": Decimal("20"),
    "contractor": Decimal("40"),
}
# Full-time equivalent per employment type: the one rule behind both the HRIS spell
# (EmploymentSpellDTO.fte) and the organisation headcount (``fte_of``). A contractor works
# a full 40-hour week (DEFAULT_WEEKLY_HOURS), so the working-time ratio is 1.0.
FTE: Mapping[str, Decimal] = {
    "full_time": Decimal("1.0"),
    "part_time": Decimal("0.5"),
    "contractor": Decimal("1.0"),
}


def fte_of(employment_type: str) -> Decimal:
    """Full-time equivalent of one person of this employment type."""
    return FTE.get(employment_type, Decimal("1.0"))


MAX_WEEKLY_HOURS = Decimal("60")
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_DOCUMENT_TITLE = 160  # the ``hr_document.title`` column is String(160)
MAX_DOCUMENTS_PER_EMPLOYEE = 25  # files kept in the database, per employee
MAX_DOCUMENT_BYTES_PER_EMPLOYEE = 25 * 1024 * 1024
EMPLOYEE_NUMBER_PREFIX = "CV-"  # fictional company Corvane

# Used only when another module hires through the port, which carries no personal fields.
PLACEHOLDER_BIRTH_DATE = date(1900, 1, 1)

# Employee fields HR may edit, and the job-history type each one produces.
JOB_FIELDS: Mapping[str, str] = {
    "job_title": "title_change",
    "department_id": "transfer",
    "manager_id": "manager_change",
}
EDITABLE_FIELDS = frozenset(
    {
        "job_title",
        "department_id",
        "manager_id",
        "location",
        "employment_type",
        "birth_date",
        "phone",
        "home_city",
        "emergency_contact_name",
        "emergency_contact_phone",
    }
)


class InvalidInput(AppError):
    """422: a value breaks a business rule. ``field`` names the offending input."""

    status_code = 422
    code = "invalid_input"

    def __init__(self, message: str, *, code: str | None = None, field: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


class Terminated(Conflict):
    code = "terminated"


class QuotaExceeded(Conflict):
    code = "quota_exceeded"


def ensure_active(status: str) -> None:
    if status == "terminated":
        raise Terminated("This employee has left the company. The record is read only.")


# --- Validation -------------------------------------------------------------------------


def validate_contract(
    contract_type: str,
    start_date: date,
    end_date: date | None,
    weekly_hours: Decimal,
    probation_end: date | None,
) -> None:
    if contract_type not in CONTRACT_TYPES:
        raise InvalidInput("Unknown contract type.", field="contract_type")
    if end_date is not None and end_date < start_date:
        raise InvalidInput("The end date is before the start date.", field="end_date")
    if contract_type == "fixed_term" and end_date is None:
        raise InvalidInput("A fixed-term contract needs an end date.", field="end_date")
    if contract_type == "permanent" and end_date is not None:
        raise InvalidInput("A permanent contract has no end date.", field="end_date")
    if not Decimal(0) < weekly_hours <= MAX_WEEKLY_HOURS:
        raise InvalidInput("Weekly hours must be above 0 and at most 60.", field="weekly_hours")
    if probation_end is not None and probation_end < start_date:
        raise InvalidInput("The probation end is before the start date.", field="probation_end")
    if probation_end is not None and end_date is not None and probation_end > end_date:
        raise InvalidInput("The probation end is after the contract end.", field="probation_end")


def validate_qualification(
    kind: str, awarded_on: date, expires_on: date | None, today: date
) -> None:
    if kind not in QUALIFICATION_KINDS:
        raise InvalidInput("Unknown qualification kind.", field="kind")
    if awarded_on > today:
        raise InvalidInput("The award date is in the future.", field="awarded_on")
    if expires_on is not None and expires_on < awarded_on:
        raise InvalidInput("The expiry date is before the award date.", field="expires_on")


def termination_type(reason_code: str) -> str:
    try:
        return TERMINATION_REASONS[reason_code]
    except KeyError:
        raise InvalidInput("Unknown termination reason.", field="reason") from None


def validate_termination(hire_date: date, on: date) -> None:
    if on < hire_date:
        raise InvalidInput(
            "The termination date is before the hire date.", field="termination_date"
        )


def validate_effective_date(effective: date, hire_date: date, today: date) -> None:
    if effective < hire_date:
        raise InvalidInput("The effective date is before the hire date.", field="effective_date")
    if effective > today:
        raise InvalidInput("The effective date is in the future.", field="effective_date")


def creates_manager_cycle(
    employee_id: int, new_manager_id: int, manager_of: Callable[[int], int | None]
) -> bool:
    """True when ``new_manager_id`` is the employee or sits below them in the line."""
    seen: set[int] = set()
    current: int | None = new_manager_id
    while current is not None:
        if current == employee_id:
            return True
        if current in seen:  # a cycle already in the data must not hang the check
            return True
        seen.add(current)
        current = manager_of(current)
    return False


def changed_fields(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Names of the fields whose value differs, in a stable order."""
    return sorted(name for name, value in after.items() if before.get(name) != value)


def job_change_types(changed: list[str], *, promotion: bool) -> list[str]:
    """One job-history type per changed job field. A title change may be a promotion."""
    types = [JOB_FIELDS[name] for name in JOB_FIELDS if name in changed]
    if promotion:
        types = ["promotion" if t == "title_change" else t for t in types]
    return types


# --- Uploaded files ---------------------------------------------------------------------

_PNG = b"\x89PNG\r\n\x1a\n"


def sniff_file_type(data: bytes) -> str | None:
    """Content type from the first bytes, never from the file name or client header."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(_PNG):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


_EXTENSION = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}


def safe_filename(raw: str | None, content_type: str) -> str:
    """Drop any path, control characters and odd symbols. Never empty, at most 120 chars."""
    base = ntpath.basename(posixpath.basename((raw or "").replace("\x00", "")))
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")[:120]
    return base or f"document{_EXTENSION[content_type]}"


# --- Access policy ----------------------------------------------------------------------


def is_hr(p: Principal) -> bool:
    return p.has(Permission.EMPLOYEE_READ_ALL)


def read_denial(
    p: Principal, target_id: int, team: frozenset[int], *, team_may_read: bool
) -> str | None:
    """Denial reason for reading a file section, or None when allowed.

    ``team_may_read`` is True for sections a line manager sees (job history,
    qualifications) and False for contracts and documents.
    """
    if is_hr(p):
        return None
    rel = relationship(p, target_id, team)
    if rel == "self":
        return None
    if team_may_read and rel == "report" and p.has(Permission.EMPLOYEE_READ_TEAM):
        return None
    return "not_self_team_or_hr" if team_may_read else "not_self_or_hr"


def write_denial(p: Principal, target_id: int) -> str | None:
    """HR may not change their own job record, contract or termination."""
    if p.employee_id is not None and p.employee_id == target_id:
        return "self_change"
    return None


def visible_visibilities(p: Principal, target_id: int) -> frozenset[str]:
    """Which document visibilities the caller may list or download."""
    if is_hr(p):
        return frozenset(DOCUMENT_VISIBILITY)
    if p.employee_id is not None and p.employee_id == target_id:
        return frozenset({"employee"})
    return frozenset()


class PayloadTooLarge(AppError):
    status_code = 413
    code = "file_too_large"
