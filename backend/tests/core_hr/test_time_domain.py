"""Pure rules of the time and leave slice (MODULE1_PLAN.md section 3.3): no database."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.modules.core_hr.attendance import domain as d
from app.platform.identity.permissions import Principal, Role


def at(hour: int, minute: int = 0, day: int = 23) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def principal(role: Role, employee_id: int | None = 10) -> Principal:
    return Principal(1, "p@corvane.example", "P", role, employee_id, 1)


def test_daily_minutes_deduct_break_after_six_hours() -> None:
    assert d.daily_minutes(at(9), at(15)) == 360  # exactly six hours: no break
    assert d.daily_minutes(at(9), at(15, 1)) == 331  # one minute over: 361 - 30
    assert d.daily_minutes(at(9), at(18)) == 510  # 540 - 30
    assert d.daily_minutes(at(9), at(10)) == 60


def test_span_must_end_after_it_starts() -> None:
    with pytest.raises(d.TimeRuleError) as exc:
        d.daily_minutes(at(9), at(9))
    assert exc.value.code == "invalid_span"


def test_weekly_overtime_above_45_hours() -> None:
    assert d.weekly_overtime(2700) == 0
    assert d.weekly_overtime(2701) == 1
    assert d.weekly_overtime(47 * 60) == 120
    assert d.weekly_overtime(0) == 0


def test_overtime_annual_cap_is_270_hours() -> None:
    d.check_annual_overtime(270 * 60 - 120, 120)  # exactly at the cap is fine
    with pytest.raises(d.TimeRuleError) as exc:
        d.check_annual_overtime(270 * 60 - 119, 120)
    assert exc.value.code == "overtime_cap"


def test_day_total_cap_is_16_hours() -> None:
    d.check_day_total(480, 480)
    with pytest.raises(d.TimeRuleError) as exc:
        d.check_day_total(480, 481)
    assert exc.value.code == "day_too_long"


@pytest.mark.parametrize(
    ("hired", "expected"),
    [
        (date(2022, 1, 2), 14),  # 3 full years on 1 Jan 2026
        (date(2021, 1, 2), 14),  # 4 years and 364 days
        (date(2021, 1, 1), 20),  # exactly 5 years
        (date(2011, 1, 1), 20),  # exactly 15 years
        (date(2010, 12, 31), 26),  # 15 years and a day
        (date(2000, 6, 1), 26),
        (date(2026, 6, 1), 14),  # hired after 1 January: counts as zero years
    ],
)
def test_entitlement_tenure_bands(hired: date, expected: int) -> None:
    assert d.annual_entitlement(hired, 2026) == Decimal(expected)


def test_sick_and_personal_entitlement_are_fixed() -> None:
    assert d.entitlement_for("sick", date(2000, 1, 1), 2026) == Decimal(10)
    assert d.entitlement_for("personal", date(2025, 1, 1), 2026) == Decimal(3)


def test_week_parsing_and_bounds() -> None:
    assert d.parse_week("2026-W48") == (2026, 48)
    assert d.week_start(2026, 48) == date(2026, 11, 23)
    assert d.week_of(date(2026, 11, 29)) == (2026, 48)
    assert d.week_of(date(2026, 1, 1)) == (2026, 1)
    assert d.week_of(date(2027, 1, 1)) == (2026, 53)  # ISO year differs from calendar year
    assert d.format_week(2026, 5) == "2026-W05"
    for bad in ("2026-W54", "2026W48", "x", "2026-W00", "2025-W53"):
        with pytest.raises(d.TimeRuleError):
            d.parse_week(bad)


def test_working_days_count_monday_to_friday_only() -> None:
    assert d.working_days_between(date(2026, 11, 23), date(2026, 11, 27)) == 5
    assert d.working_days_between(date(2026, 11, 27), date(2026, 11, 30)) == 2  # Fri and Mon
    assert d.working_days_between(date(2026, 11, 28), date(2026, 11, 29)) == 0
    assert d.working_days_between(date(2026, 11, 2), date(2026, 11, 29)) == 20
    assert d.working_days_between(date(2026, 11, 5), date(2026, 11, 4)) == 0
    assert d.working_days_by_year(date(2026, 12, 30), date(2027, 1, 4)) == {2026: 2, 2027: 2}


def test_working_days_between_matches_a_day_by_day_count() -> None:
    start = date(2026, 3, 1)
    for length in range(0, 40):
        for shift in range(7):
            a = start + timedelta(days=shift)
            b = a + timedelta(days=length)
            slow = sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5)
            assert d.working_days_between(a, b) == slow


def test_adjustment_positive_grants_and_negative_consumes() -> None:
    assert d.check_adjustment(Decimal("2"), Decimal(14), Decimal(4)) == (Decimal(16), Decimal(4))
    assert d.check_adjustment(Decimal("-1.5"), Decimal(14), Decimal(4)) == (
        Decimal(14),
        Decimal("5.5"),
    )


@pytest.mark.parametrize(
    ("delta", "code"),
    [
        ("0", "zero_adjustment"),
        ("61", "adjustment_too_large"),
        ("0.3", "half_days_only"),
        ("-11", "balance_range"),  # 4 used + 11 > 14 entitled
    ],
)
def test_adjustment_rejects_bad_values(delta: str, code: str) -> None:
    with pytest.raises(d.TimeRuleError) as exc:
        d.check_adjustment(Decimal(delta), Decimal(14), Decimal(4))
    assert exc.value.code == code


def test_ledger_totals_split_grants_and_use() -> None:
    assert d.ledger_totals([Decimal(14), Decimal(-4), Decimal(2), Decimal("-1.5")]) == (
        Decimal(16),
        Decimal("5.5"),
    )
    assert d.ledger_totals([]) == (Decimal(0), Decimal(0))


def test_flex_rules() -> None:
    today = date(2026, 11, 24)
    d.validate_flex("remote_days", ["MON", "FRI"], None, date(2026, 12, 1), None, today)
    d.validate_flex(
        "compressed_week", ["MON", "TUE", "WED", "THU"], Decimal(40), today, None, today
    )
    for args, code in [
        (("remote_days", [], None, today, None), "weekdays_required"),
        (("remote_days", ["MON", "MON"], None, today, None), "invalid_weekdays"),
        (("remote_days", ["XXX"], None, today, None), "invalid_weekdays"),
        (("reduced_hours", [], None, today, None), "hours_required"),
        (("reduced_hours", [], Decimal(2), today, None), "hours_range"),
        (("remote_days", ["MON"], None, date(2026, 11, 1), None), "start_in_past"),
        (("remote_days", ["MON"], None, today, date(2026, 11, 1)), "end_before_start"),
        (("sabbatical", ["MON"], None, today, None), "invalid_kind"),
    ]:
        with pytest.raises(d.TimeRuleError) as exc:
            d.validate_flex(*args, today)  # type: ignore[arg-type]
        assert exc.value.code == code


# --- resource policy ---


def test_read_policy_self_report_hr_and_others() -> None:
    employee, manager, hr = (
        principal(Role.EMPLOYEE),
        principal(Role.MANAGER),
        principal(Role.HR_SPECIALIST),
    )
    assert d.can_read_time(employee, 10, frozenset())  # self
    assert not d.can_read_time(employee, 11, frozenset({11}))  # an employee has no team
    assert d.can_read_time(manager, 11, frozenset({11}))
    assert not d.can_read_time(manager, 12, frozenset({11}))
    assert d.can_read_time(hr, 12, frozenset())


def test_decision_policy_never_allows_own_decision() -> None:
    manager, hr = principal(Role.MANAGER), principal(Role.HR_ADMIN)
    assert d.decision_denial(manager, 10, frozenset({10})) == "self_decision"
    assert d.decision_denial(hr, 10, frozenset()) == "self_decision"
    assert d.decision_denial(manager, 11, frozenset({11})) is None
    assert d.decision_denial(manager, 12, frozenset({11})) == "not_in_scope"
    assert d.decision_denial(hr, 12, frozenset()) is None
    assert d.decision_denial(principal(Role.EMPLOYEE), 11, frozenset()) == "not_in_scope"


def test_absence_kind_is_hidden_from_managers() -> None:
    manager, hr, employee = (
        principal(Role.MANAGER),
        principal(Role.HR_ADMIN),
        principal(Role.EMPLOYEE),
    )
    assert d.absence_kind_shown(manager, 11, "sick") == "absent"
    assert d.absence_kind_shown(manager, 11, "unexcused") == "absent"
    assert d.absence_kind_shown(manager, 11, "leave") == "leave"
    assert d.absence_kind_shown(hr, 11, "sick") == "sick"
    assert d.absence_kind_shown(employee, 10, "sick") == "sick"
    assert d.absence_kind_shown(employee, 11, "sick") == "absent"
