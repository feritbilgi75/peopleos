"""Module 1 time, attendance and leave: pure domain code (no FastAPI, SQLAlchemy or Pydantic).

Holds the working-time rules of MODULE1_PLAN.md section 3.3, the leave policy and the
resource policy for time data. All limits are named constants. The numbers are fictional.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal

from app.modules.core_hr.policy import relationship
from app.platform.identity.permissions import Permission, Principal

# --- Working-time limits (fictional policy values) ---
BREAK_MINUTES = 30
BREAK_AFTER_MINUTES = 6 * 60  # a break is deducted only when one span is longer than this
WEEKLY_LIMIT_MINUTES = 45 * 60  # overtime starts above 45 hours a week
ANNUAL_OVERTIME_CAP_MINUTES = 270 * 60
MAX_DAY_MINUTES = 16 * 60

# --- Leave policy ---
LEAVE_TYPES = ("annual", "sick", "personal")
SICK_ENTITLEMENT_DAYS = Decimal(10)
PERSONAL_ENTITLEMENT_DAYS = Decimal(3)
MAX_ADJUSTMENT_DAYS = Decimal(60)

# --- Vocabularies ---
ABSENCE_KINDS = ("sick", "unpaid", "unexcused")  # what HR may record
LEAVE_ABSENCE_KIND = "leave"  # taken leave; written only by the demo history seed
FLEX_KINDS = ("remote_days", "compressed_week", "reduced_hours")
WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
TIMESHEET_OPEN = ("draft", "rejected")  # entries may change only in these states

# Audit-event names live in core_hr/events.py; the service imports them.


class TimeRuleError(ValueError):
    """A time or leave rule was broken. ``code`` is a stable machine-readable reason."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# --- Working time ---


def span_minutes(clock_in: datetime, clock_out: datetime) -> int:
    """Whole minutes between two instants; the end must be after the start."""
    if clock_out <= clock_in:
        raise TimeRuleError("invalid_span", "The end must be after the start.")
    return int((clock_out - clock_in).total_seconds() // 60)


def daily_minutes(clock_in: datetime, clock_out: datetime) -> int:
    """Worked minutes of one span: the span minus a 30-minute break when it is over 6 hours."""
    span = span_minutes(clock_in, clock_out)
    return span - BREAK_MINUTES if span > BREAK_AFTER_MINUTES else span


def weekly_overtime(total_minutes: int) -> int:
    """Minutes above the weekly limit of 45 hours."""
    return max(0, total_minutes - WEEKLY_LIMIT_MINUTES)


def parse_week(value: str) -> tuple[int, int]:
    """``2026-W48`` to ``(2026, 48)``; raises ``TimeRuleError`` for a week that does not exist."""
    try:
        year_text, week_text = value.split("-W")
        iso_year, iso_week = int(year_text), int(week_text)
        date.fromisocalendar(iso_year, iso_week, 1)
    except (ValueError, TypeError) as exc:
        raise TimeRuleError("invalid_week", "Use a week like 2026-W48.") from exc
    return iso_year, iso_week


def format_week(iso_year: int, iso_week: int) -> str:
    return f"{iso_year}-W{iso_week:02d}"


def week_of(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return iso.year, iso.week


def week_start(iso_year: int, iso_week: int) -> date:
    return date.fromisocalendar(iso_year, iso_week, 1)


def week_days(iso_year: int, iso_week: int) -> list[date]:
    monday = week_start(iso_year, iso_week)
    return [monday + timedelta(days=i) for i in range(7)]


def check_day_total(existing_minutes: int, new_minutes: int) -> None:
    if existing_minutes + new_minutes > MAX_DAY_MINUTES:
        raise TimeRuleError("day_too_long", "A day cannot hold more than 16 hours.")


def spans_overlap(a_in: datetime, a_out: datetime, b_in: datetime, b_out: datetime) -> bool:
    return a_in < b_out and b_in < a_out


def check_annual_overtime(other_weeks_minutes: int, this_week_minutes: int) -> None:
    if other_weeks_minutes + this_week_minutes > ANNUAL_OVERTIME_CAP_MINUTES:
        raise TimeRuleError(
            "overtime_cap", "This week would take overtime above 270 hours for the year."
        )


# --- Absence and leave ---


def is_working_day(day: date) -> bool:
    return day.weekday() < 5


def working_days_by_year(start: date, end: date) -> dict[int, int]:
    """Monday to Friday days in ``[start, end]``, counted per calendar year."""
    counts: dict[int, int] = {}
    day = start
    while day <= end:
        if is_working_day(day):
            counts[day.year] = counts.get(day.year, 0) + 1
        day += timedelta(days=1)
    return counts


def working_days_between(start: date, end: date) -> int:
    """Monday to Friday days in ``[start, end]``; whole 7-day blocks always hold five."""
    if end < start:
        return 0
    blocks, rest = divmod((end - start).days + 1, 7)
    extra = sum(1 for i in range(rest) if is_working_day(start + timedelta(days=i)))
    return blocks * 5 + extra


def _anniversary(since: date, years: int) -> date:
    try:
        return since.replace(year=since.year + years)
    except ValueError:  # 29 February in a non-leap year
        return date(since.year + years, 2, 28)


def annual_entitlement(hire_date: date, year: int) -> Decimal:
    """14 days under 5 years of service, 20 days from 5 up to 15 years, 26 days above 15.

    Tenure is measured on 1 January of the entitlement year.
    """
    as_of = date(year, 1, 1)
    if as_of < _anniversary(hire_date, 5):
        return Decimal(14)
    if as_of <= _anniversary(hire_date, 15):
        return Decimal(20)
    return Decimal(26)


def entitlement_for(leave_type: str, hire_date: date, year: int) -> Decimal:
    if leave_type == "annual":
        return annual_entitlement(hire_date, year)
    if leave_type == "sick":
        return SICK_ENTITLEMENT_DAYS
    return PERSONAL_ENTITLEMENT_DAYS


def check_adjustment(delta: Decimal, entitled: Decimal, used: Decimal) -> tuple[Decimal, Decimal]:
    """New ``(entitled, used)`` after a signed adjustment.

    A positive delta grants days (entitled grows). A negative delta consumes days (used grows).
    The result must keep ``0 <= used <= entitled``.
    """
    if delta == 0:
        raise TimeRuleError("zero_adjustment", "An adjustment cannot be zero.")
    if abs(delta) > MAX_ADJUSTMENT_DAYS:
        raise TimeRuleError("adjustment_too_large", "An adjustment cannot exceed 60 days.")
    if delta * 2 != (delta * 2).to_integral_value():
        raise TimeRuleError("half_days_only", "Adjust in whole or half days.")
    if delta > 0:
        return entitled + delta, used
    new_used = used - delta
    if new_used > entitled:
        raise TimeRuleError("balance_range", "This would use more days than are entitled.")
    return entitled, new_used


def ledger_totals(deltas: Iterable[Decimal]) -> tuple[Decimal, Decimal]:
    """``(entitled, used)`` implied by ledger deltas: positives grant, negatives consume."""
    values = list(deltas)
    entitled = sum((d for d in values if d > 0), Decimal(0))
    used = -sum((d for d in values if d < 0), Decimal(0))
    return entitled, used


def validate_flex(
    kind: str,
    weekdays: list[str],
    weekly_hours: Decimal | None,
    start: date,
    end: date | None,
    today: date,
) -> None:
    if kind not in FLEX_KINDS:
        raise TimeRuleError("invalid_kind", "Unknown arrangement kind.")
    if len(set(weekdays)) != len(weekdays) or any(d not in WEEKDAYS for d in weekdays):
        raise TimeRuleError("invalid_weekdays", "Use each weekday at most once, like MON.")
    if kind in ("remote_days", "compressed_week") and not weekdays:
        raise TimeRuleError("weekdays_required", "Choose at least one weekday.")
    if kind in ("compressed_week", "reduced_hours") and weekly_hours is None:
        raise TimeRuleError("hours_required", "Give the weekly hours for this arrangement.")
    if weekly_hours is not None and not Decimal(4) <= weekly_hours <= Decimal(60):
        raise TimeRuleError("hours_range", "Weekly hours must be between 4 and 60.")
    if start < today:
        raise TimeRuleError("start_in_past", "An arrangement cannot start in the past.")
    if end is not None and end < start:
        raise TimeRuleError("end_before_start", "The end date is before the start date.")


# --- Resource policy (who may see or change what) ---


def is_hr(p: Principal) -> bool:
    return p.has(Permission.TIME_MANAGE)


def is_self(p: Principal, target_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == target_id


def can_read_time(p: Principal, target_id: int, team_ids: frozenset[int]) -> bool:
    """Own time, a report's time (managers) or anyone's (HR)."""
    rel = relationship(p, target_id, team_ids)
    if rel == "self" or is_hr(p):
        return True
    return rel == "report" and p.has(Permission.TIME_APPROVE)


def decision_denial(p: Principal, target_id: int, team_ids: frozenset[int]) -> str | None:
    """Reason a timesheet or flex decision is refused, or ``None`` when allowed."""
    if is_self(p, target_id):
        return "self_decision"
    if is_hr(p):
        return None
    if target_id in team_ids and p.has(Permission.TIME_APPROVE):
        return None
    return "not_in_scope"


def end_flex_denial(p: Principal, target_id: int, team_ids: frozenset[int]) -> str | None:
    """Reason ending an approved arrangement is refused, or ``None`` when allowed.

    The employee may stop their own arrangement. The line manager who decides it and HR may
    stop it too, so unlike a decision, ending one's own request is allowed.
    """
    if is_self(p, target_id) or is_hr(p):
        return None
    if target_id in team_ids and p.has(Permission.TIME_APPROVE):
        return None
    return "not_in_scope"


def absence_kind_shown(p: Principal, target_id: int, kind: str) -> str:
    """Managers see a sick, unpaid or unexcused day only as ``absent``."""
    if is_self(p, target_id) or is_hr(p) or kind == LEAVE_ABSENCE_KIND:
        return kind
    return "absent"
