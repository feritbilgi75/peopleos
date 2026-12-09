"""Employee self-service rules as pure functions (MODULE1_PLAN.md section 3.5).

No web, database or schema-library imports. The service passes plain values in and gets a
decision or a list back. Alerts hold labels and dates only, never personal values.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

# Fields an employee may change alone. Everything else needs HR (name, title, pay, bank).
PERSONAL_FIELDS = ("phone", "home_city", "emergency_contact_name", "emergency_contact_phone")
# Personal fields that may be cleared with ``null``. Phone and home city must always have a value.
CLEARABLE_FIELDS = frozenset({"emergency_contact_name", "emergency_contact_phone"})

# Fields that need HR's approval (FR-ESS-009). They never change through ``PERSONAL_FIELDS``.
PROFILE_CHANGE_FIELDS = ("first_name", "last_name", "work_email")
NAME_MAX = 80
EMAIL_MAX = 254


def clean_name(value: str) -> str | None:
    """Trim and collapse spaces. ``None`` when nothing usable is left or it is too long."""
    text = " ".join(value.split())
    if not text or len(text) > NAME_MAX or any(not (ch.isalpha() or ch in " '.-") for ch in text):
        return None
    return text


def clean_email(value: str) -> str | None:
    """Lower-cased address, or ``None`` when it does not look like one."""
    text = value.strip().lower()
    local, _, domain = text.partition("@")
    if (
        not local
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or "@" in domain
        or len(text) > EMAIL_MAX
        or any(ch.isspace() for ch in text)
    ):
        return None
    return text


# An employee may add certificates and other files. Contracts, ID copies and payslips are HR's.
UPLOAD_CATEGORIES = ("certificate", "other")

ALERT_WINDOW_DAYS = 60  # certificate and contract dates inside this window raise an alert
PROBATION_WINDOW_DAYS = 30
CALENDAR_BACK_DAYS = 7  # team calendar: a week back ...
CALENDAR_AHEAD_DAYS = 35  # ... and five weeks ahead

# Alert kinds, most urgent group first. The UI maps each kind to a pill text and a link.
ALERT_KINDS = (
    "qualification_expired",
    "qualification_expiring",
    "contract_ending",
    "probation_ending",
    "timesheet_rejected",
    "bank_change_pending",
    "bank_change_rejected",
)


@dataclass(frozen=True)
class QualificationFact:
    title: str
    expires_on: date | None


@dataclass(frozen=True)
class ContractFact:
    contract_type: str
    end_date: date | None
    probation_end: date | None


@dataclass(frozen=True)
class Alert:
    kind: str
    severity: str  # critical | warning | info
    subject: str  # the title of a certificate, or a fixed label; never a personal value
    due_date: date | None
    days_left: int | None  # negative once the date has passed


def can_delete_own_document(
    *, uploaded_by_user_id: int | None, user_id: int, category: str, visibility: str
) -> bool:
    """An employee removes only what they uploaded themselves, in a category they may use."""
    return (
        uploaded_by_user_id is not None
        and uploaded_by_user_id == user_id
        and category in UPLOAD_CATEGORIES
        and visibility == "employee"
    )


def days_until(target: date, today: date) -> int:
    return (target - today).days


def build_alerts(
    *,
    today: date,
    qualifications: Iterable[QualificationFact],
    contract: ContractFact | None,
    rejected_week: str | None,
    bank_change_status: str | None,
) -> list[Alert]:
    """Ordered by severity, then by date. Expired items come first."""
    alerts: list[Alert] = []
    for q in qualifications:
        if q.expires_on is None:
            continue
        left = days_until(q.expires_on, today)
        if left < 0:
            alerts.append(Alert("qualification_expired", "critical", q.title, q.expires_on, left))
        elif left <= ALERT_WINDOW_DAYS:
            alerts.append(Alert("qualification_expiring", "warning", q.title, q.expires_on, left))
    if contract is not None:
        if contract.end_date is not None:
            left = days_until(contract.end_date, today)
            if 0 <= left <= ALERT_WINDOW_DAYS:
                alerts.append(
                    Alert(
                        "contract_ending", "warning", "Fixed-term contract", contract.end_date, left
                    )
                )
        if contract.probation_end is not None:
            left = days_until(contract.probation_end, today)
            if 0 <= left <= PROBATION_WINDOW_DAYS:
                alerts.append(
                    Alert("probation_ending", "info", "Probation", contract.probation_end, left)
                )
    if rejected_week is not None:
        alerts.append(Alert("timesheet_rejected", "warning", rejected_week, None, None))
    if bank_change_status == "pending":
        alerts.append(Alert("bank_change_pending", "info", "Bank account change", None, None))
    elif bank_change_status == "rejected":
        alerts.append(Alert("bank_change_rejected", "warning", "Bank account change", None, None))
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(
        alerts,
        key=lambda a: (order[a.severity], a.due_date or date.max, a.kind, a.subject),
    )


def calendar_window(today: date) -> tuple[date, date]:
    return today - timedelta(days=CALENDAR_BACK_DAYS), today + timedelta(days=CALENDAR_AHEAD_DAYS)


def overlaps(start: date, end: date | None, window_start: date, window_end: date) -> bool:
    """True when ``[start, end]`` touches the window. An open end never closes."""
    return start <= window_end and (end is None or end >= window_start)
