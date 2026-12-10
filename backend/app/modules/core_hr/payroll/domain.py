"""Payroll and benefits: pure domain rules (no FastAPI, SQLAlchemy or Pydantic).

Holds periods, run states, access rules, IBAN checks and masking, and CSV cell escaping.
"""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.platform.identity.permissions import Permission, Principal

# --- periods ---------------------------------------------------------------

_PERIOD = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class InvalidPeriod(ValueError):
    pass


def parse_period(period: str) -> tuple[int, int]:
    m = _PERIOD.match(period)
    if not m:
        raise InvalidPeriod("period must be YYYY-MM")
    return int(m.group(1)), int(m.group(2))


def period_start(period: str) -> date:
    y, m = parse_period(period)
    return date(y, m, 1)


def period_end(period: str) -> date:
    y, m = parse_period(period)
    return date(y, m, monthrange(y, m)[1])


def period_of(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def add_months(period: str, n: int) -> str:
    y, m = parse_period(period)
    idx = y * 12 + (m - 1) + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def is_paid_in(hire_date: date, termination_date: date | None, period: str) -> bool:
    """Hired by the period end; terminated people only for periods that start before
    the termination date (plan 3.4)."""
    if hire_date > period_end(period):
        return False
    return termination_date is None or termination_date > period_start(period)


def employed_span(
    hire_date: date, termination_date: date | None, period: str
) -> tuple[date, date] | None:
    """First and last employed day inside the period. The termination day is not employed."""
    first = max(hire_date, period_start(period))
    last = period_end(period)
    if termination_date is not None:
        last = min(last, termination_date - timedelta(days=1))
    return (first, last) if first <= last else None


def week_period(iso_year: int, iso_week: int) -> str:
    """A timesheet week is paid in the month of its Thursday (ISO rule), so exactly once."""
    return period_of(date.fromisocalendar(iso_year, iso_week, 4))


def weeks_of_period(period: str) -> list[tuple[int, int]]:
    """ISO weeks whose Thursday lies in the period."""
    day = period_start(period)
    day += timedelta(days=(3 - day.weekday()) % 7)  # first Thursday
    weeks: list[tuple[int, int]] = []
    while day <= period_end(period):
        iso = day.isocalendar()
        weeks.append((iso.year, iso.week))
        day += timedelta(days=7)
    return weeks


def week_start(iso_year: int, iso_week: int) -> date:
    return date.fromisocalendar(iso_year, iso_week, 1)


# Late overtime (FR-PAY-009). A week approved after its month's run was approved is paid by
# the next run that is still open, as a brought-forward line. Only weeks of the last
# BROUGHT_FORWARD_MONTHS months are paid that way. Reason for the limit: it covers a full
# year of late approvals (every month of one tax year, so a year-end correction is still
# paid), and it stops a forgotten timesheet from changing pay years later without anyone
# looking at it. Older weeks are listed on the run as "not paid: too old" for payroll staff
# to settle by hand. The number is a fictional policy, not a legal limitation period.
BROUGHT_FORWARD_MONTHS = 12
PAY_LATE = "pay"
TOO_OLD = "too_old"


def late_week_status(week_period: str, run_period: str) -> str | None:
    """For an unpaid approved week of a locked month: ``pay``, ``too_old``, or None when the
    week is not from an earlier month (its own run pays it)."""
    if week_period >= run_period:
        return None
    if week_period < add_months(run_period, -BROUGHT_FORWARD_MONTHS):
        return TOO_OLD
    return PAY_LATE


def active_in(start_period: str, end_period: str | None, period: str) -> bool:
    """``YYYY-MM`` strings compare in calendar order."""
    return start_period <= period and (end_period is None or period <= end_period)


# --- run states ------------------------------------------------------------

DRAFT = "draft"
CALCULATED = "calculated"
APPROVED = "approved"
RUN_STATUSES = (DRAFT, CALCULATED, APPROVED)


def can_calculate(status: str) -> bool:
    return status in (DRAFT, CALCULATED)


def can_approve(status: str) -> bool:
    return status == CALCULATED


# --- access rules ----------------------------------------------------------


def is_payroll_staff(p: Principal) -> bool:
    return p.has(Permission.PAYROLL_READ)


def is_self(p: Principal, employee_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == employee_id


def payslip_access(p: Principal, owner_id: int, run_status: str) -> str:
    """``allow``, ``not_found`` (own payslip not yet approved) or ``deny``.

    Managers never see pay, so only the owner and payroll staff pass (plan 3.4).
    """
    if is_payroll_staff(p):
        return "allow"
    if is_self(p, owner_id):
        return "allow" if run_status == APPROVED else "not_found"
    return "deny"


def can_read_pay_record(p: Principal, employee_id: int) -> bool:
    """Pay history and benefits: self or HR (same rule as ``can_read_compensation``)."""
    return p.has(Permission.COMPENSATION_READ_ALL) or is_self(p, employee_id)


def approval_block(approver_user_id: int, calculated_by_user_id: int | None) -> str | None:
    """Four eyes: whoever last calculated the run may not approve it."""
    if calculated_by_user_id is None or approver_user_id == calculated_by_user_id:
        return "self_approval"
    return None


# --- IBAN ------------------------------------------------------------------

_IBAN_TR = re.compile(r"^TR\d{24}$")


def normalise_iban(raw: str) -> str:
    return re.sub(r"\s+", "", raw).upper()


def iban_checksum_ok(iban: str) -> bool:
    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


def valid_tr_iban(iban: str) -> bool:
    return bool(_IBAN_TR.match(iban)) and iban_checksum_ok(iban)


def tr_iban(bban: str) -> str:
    """Build a valid TR IBAN from 22 BBAN digits (used by the fictional seed and tests)."""
    if not re.fullmatch(r"\d{22}", bban):
        raise ValueError("bban must be 22 digits")
    check = 98 - int("".join(str(int(ch, 36)) for ch in bban + "TR00")) % 97
    return f"TR{check:02d}{bban}"


def last4(iban: str) -> str:
    return iban[-4:]


def mask_iban(iban: str) -> str:
    """Only the country code and the last four characters stay visible."""
    return f"{iban[:2]}** **** **** **** **** **{iban[-4:-2]} {iban[-2:]}"


def holder_matches(holder: str, first_name: str, last_name: str) -> bool:
    def norm(s: str) -> str:
        return " ".join(s.casefold().split())

    return norm(holder) == norm(f"{first_name} {last_name}")


# --- statutory report ------------------------------------------------------

REPORT_COLUMNS = (
    "headcount",
    "gross",
    "ssi_base",
    "employee_ssi",
    "employer_ssi",
    "employee_unemployment",
    "employer_unemployment",
    "income_tax",
    "stamp_tax",
    "net",
)


@dataclass
class ReportRow:
    department_id: int | None  # None = company total
    department_name: str
    values: dict[str, Decimal]


def empty_values() -> dict[str, Decimal]:
    return {c: Decimal(0) for c in REPORT_COLUMNS}


_CSV_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: object) -> str:
    """Escape text that a spreadsheet would run as a formula (CSV injection)."""
    text = str(value)
    if isinstance(value, str) and text.startswith(_CSV_TRIGGERS):
        return "'" + text
    return text
