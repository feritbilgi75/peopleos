"""Pure payroll rules: periods, access, four eyes, IBAN and CSV escaping."""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.core_hr.payroll import domain
from app.platform.identity.permissions import Principal, Role


def who(role: Role, employee_id: int | None = 7, user_id: int = 1) -> Principal:
    return Principal(
        user_id=user_id,
        email="x@corvane.example",
        display_name="x",
        role=role,
        employee_id=employee_id,
        session_id=1,
    )


def test_period_helpers() -> None:
    assert domain.period_start("2026-02") == date(2026, 2, 1)
    assert domain.period_end("2028-02") == date(2028, 2, 29)
    assert domain.add_months("2025-11", 2) == "2026-01"
    assert domain.add_months("2026-01", -1) == "2025-12"
    for bad in ("2026-00", "2026-13", "202611", "2026-1"):
        with pytest.raises(domain.InvalidPeriod):
            domain.parse_period(bad)


def test_paid_in_period_rules() -> None:
    hired = date(2020, 1, 1)
    assert domain.is_paid_in(hired, None, "2026-11")
    assert not domain.is_paid_in(date(2026, 12, 1), None, "2026-11")  # not hired yet
    assert domain.is_paid_in(date(2026, 11, 30), None, "2026-11")  # hired in the month
    assert not domain.is_paid_in(hired, date(2026, 11, 1), "2026-11")  # left on day one
    assert domain.is_paid_in(hired, date(2026, 11, 2), "2026-11")


def test_overtime_week_is_paid_in_the_month_of_its_thursday() -> None:
    # 2026-W44 runs Mon 26 Oct to Sun 1 Nov; its Thursday is 29 Oct: October.
    assert domain.week_period(2026, 44) == "2026-10"
    assert domain.week_period(2026, 45) == "2026-11"  # Mon 2 Nov
    # 2026-W49 runs Mon 30 Nov to Sun 6 Dec; its Thursday is 3 Dec: December.
    assert domain.week_period(2026, 49) == "2026-12"
    assert domain.weeks_of_period("2026-11") == [(2026, 45), (2026, 46), (2026, 47), (2026, 48)]
    # 2026-W53 (Thu 31 Dec) is December; 2027-W01 (Thu 7 Jan) is January.
    assert domain.weeks_of_period("2026-12")[-1] == (2026, 53)
    assert domain.weeks_of_period("2027-01")[0] == (2027, 1)
    # Every week of a year is paid in exactly one month.
    weeks = [w for m in range(1, 13) for w in domain.weeks_of_period(f"2026-{m:02d}")]
    assert weeks == [(2026, n) for n in range(1, 54)]


def test_employed_span_in_a_period() -> None:
    nov = "2026-11"
    assert domain.employed_span(date(2020, 1, 1), None, nov) == (
        date(2026, 11, 1),
        date(2026, 11, 30),
    )
    # The termination day itself is not employed.
    assert domain.employed_span(date(2020, 1, 1), date(2026, 11, 16), nov) == (
        date(2026, 11, 1),
        date(2026, 11, 15),
    )
    assert domain.employed_span(date(2026, 11, 21), None, nov) == (
        date(2026, 11, 21),
        date(2026, 11, 30),
    )
    assert domain.employed_span(date(2020, 1, 1), date(2026, 11, 1), nov) is None
    assert domain.employed_span(date(2026, 12, 1), None, nov) is None


def test_payslip_access() -> None:
    owner = who(Role.EMPLOYEE, employee_id=7)
    assert domain.payslip_access(owner, 7, "approved") == "allow"
    assert domain.payslip_access(owner, 7, "calculated") == "not_found"
    assert domain.payslip_access(owner, 8, "approved") == "deny"
    manager = who(Role.MANAGER, employee_id=1)
    assert domain.payslip_access(manager, 7, "approved") == "deny"  # managers never see pay
    hr = who(Role.HR_SPECIALIST, employee_id=2)
    assert domain.payslip_access(hr, 7, "calculated") == "allow"
    no_record = who(Role.EMPLOYEE, employee_id=None)
    assert domain.payslip_access(no_record, 7, "approved") == "deny"


def test_four_eyes_rule() -> None:
    assert domain.approval_block(5, 5) == "self_approval"
    assert domain.approval_block(5, None) == "self_approval"
    assert domain.approval_block(5, 6) is None


def test_known_valid_iban() -> None:
    assert domain.valid_tr_iban("TR330006100519786457841326")
    assert not domain.valid_tr_iban("TR330006100519786457841327")
    assert not domain.valid_tr_iban("DE89370400440532013000")  # valid, but not Turkish
    built = domain.tr_iban("0006100519786457841326")
    assert built == "TR330006100519786457841326"
    assert domain.normalise_iban(" tr33 0006 1005 1978 6457 8413 26 ") == built


def test_mask_keeps_last_four_only() -> None:
    masked = domain.mask_iban("TR330006100519786457841326")
    assert masked == "TR** **** **** **** **** **13 26"
    assert "0006100519" not in masked


def test_holder_match_ignores_case_and_spaces() -> None:
    assert domain.holder_matches("  ayla   DEMIR", "Ayla", "Demir")
    assert not domain.holder_matches("Ayla D.", "Ayla", "Demir")


@pytest.mark.parametrize("text", ["=SUM(A1)", "+1", "-1", "@cmd", "\tx", "\rx"])
def test_csv_cell_escapes_formula_prefixes(text: str) -> None:
    assert domain.csv_cell(text) == "'" + text


def test_csv_cell_leaves_plain_values() -> None:
    assert domain.csv_cell("Engineering") == "Engineering"
    assert domain.csv_cell(12) == "12"
