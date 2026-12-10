"""Golden tests for the pure payroll calculation (MODULE1_PLAN.md 3.4).

Every expected value is worked out by hand in the comment next to it. Rates are fictional.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from app.modules.core_hr.payroll import calc
from app.modules.core_hr.payroll.calc import BenefitItem, DeductionItem, PayInput, WorkedTime

MEAL = BenefitItem("MEAL", "Meal card", D("2000.00"), D("100.00"), taxable=True)
HEALTH = BenefitItem("HEALTH", "Health cover", D("1500.00"), D("1500.00"), taxable=False)


# --- the full hand-worked example ---------------------------------------------


def golden() -> calc.PayslipResult:
    return calc.calculate(
        PayInput(
            annual_base=D("600000.00"),
            bonuses=(D("5000.00"),),
            benefits=(MEAL, HEALTH),
            deductions=(DeductionItem("union_fee", D("300.00")),),
        )
    )


def test_golden_payslip_every_step() -> None:
    r = golden()
    assert r.base_pay == D("50000.00")  # 1: 600,000 / 12
    assert r.overtime_pay == D("0.00")  # 2: no time input, so no overtime
    assert r.gross == D("57000.00")  # 2: 50,000 + 5,000 bonus + 2,000 taxable meal
    assert r.ssi_base == D("57000.00")  # 3: under the 195,000 ceiling
    assert r.employee_ssi == D("7980.00")  # 4: 57,000 x 14%
    assert r.employee_unemployment == D("570.00")  # 4: 57,000 x 1%
    assert r.taxable_base == D("48450.00")  # 5: 57,000 - 7,980 - 570
    assert r.income_tax == D("7267.50")  # 6: 48,450 x 15% (first bracket)
    assert r.stamp_tax == D("432.63")  # 7: 57,000 x 0.759%
    assert r.other_deductions == D("300.00")  # 8: union fee
    assert r.net == D("40449.87")  # 9: 57,000 - 7,980 - 570 - 7,267.50 - 432.63 - 300
    assert r.employer_ssi == D("8835.00")  # 10: 57,000 x 15.5%
    assert r.employer_unemployment == D("1140.00")  # 10: 57,000 x 2%
    assert r.benefit_employer_cost == D("1600.00")  # 10: 100 + 1,500
    assert r.employer_cost == D("68575.00")  # 10: 57,000 + 8,835 + 1,140 + 1,600


def test_golden_lines_sum_to_net() -> None:
    r = golden()
    earnings = sum(ln.amount for ln in r.lines if ln.kind == "earning")
    deductions = sum(ln.amount for ln in r.lines if ln.kind == "deduction")
    assert earnings == r.gross
    assert earnings - deductions == r.net
    health = next(ln for ln in r.lines if ln.code == "BEN_HEALTH")
    assert health.kind == "employer"  # listed, not paid in cash


# --- plan test names ----------------------------------------------------------


def test_gross_includes_bonus_and_taxable_benefits() -> None:
    assert calc.gross_pay(D("50000.00"), [D("5000.00"), D("250.50")], [MEAL]) == D("57250.50")


def test_non_taxable_benefit_not_in_gross() -> None:
    assert calc.gross_pay(D("50000.00"), [], [HEALTH]) == D("50000.00")
    r = calc.calculate(PayInput(annual_base=D("600000.00"), benefits=(HEALTH,)))
    assert r.gross == D("50000.00")
    assert r.employer_cost == r.gross + r.employer_ssi + r.employer_unemployment + D("1500.00")


def test_social_security_base_capped_at_ceiling() -> None:
    assert calc.ssi_base(D("250000.00")) == D("195000.00")
    assert calc.ssi_base(D("195000.00")) == D("195000.00")
    assert calc.ssi_base(D("194999.99")) == D("194999.99")
    # 3 000 000 / 12 = 250 000 gross; contributions on 195 000 only.
    r = calc.calculate(PayInput(annual_base=D("3000000.00")))
    assert r.employee_ssi == D("27300.00")  # 195,000 x 14%
    assert r.employee_unemployment == D("1950.00")  # 195,000 x 1%
    assert r.employer_ssi == D("30225.00")  # 195,000 x 15.5%
    assert r.employer_unemployment == D("3900.00")  # 195,000 x 2%
    assert r.taxable_base == D("220750.00")  # 250,000 - 27,300 - 1,950


@pytest.mark.parametrize(
    ("cumulative", "expected"),
    [
        # Exact yearly tax at each bracket limit (hand-worked).
        (D("158000"), D("23700.00")),  # 158,000 x 15%
        (D("158001"), D("23700.20")),  # + 1 x 20%
        (D("330000"), D("58100.00")),  # 23,700 + 172,000 x 20%
        (D("330001"), D("58100.27")),  # + 1 x 27%
        (D("1200000"), D("293000.00")),  # 58,100 + 870,000 x 27%
        (D("1200001"), D("293000.35")),  # + 1 x 35%
        (D("4300000"), D("1378000.00")),  # 293,000 + 3,100,000 x 35%
        (D("4300001"), D("1378000.40")),  # + 1 x 40%
    ],
)
def test_bracket_boundaries(cumulative: D, expected: D) -> None:
    assert calc.income_tax(D(0), cumulative) == expected


def test_income_tax_crosses_bracket_with_cumulative_base() -> None:
    # 150,000 earned before; 20,000 now: 8,000 at 15% + 12,000 at 20% = 1,200 + 2,400.
    assert calc.income_tax(D("150000"), D("20000")) == D("3600.00")
    # Same month with no earlier income stays in the first bracket: 20,000 x 15%.
    assert calc.income_tax(D(0), D("20000")) == D("3000.00")
    r = calc.calculate(PayInput(annual_base=D("600000.00"), cumulative_tax_base=D("150000")))
    # taxable base 50,000 - 7,000 - 500 = 42,500: 8,000 x 15% + 34,500 x 20% = 1,200 + 6,900.
    assert r.taxable_base == D("42500.00")
    assert r.income_tax == D("8100.00")


def test_stamp_tax_on_gross() -> None:
    assert calc.stamp_tax(D("1000.00")) == D("7.59")
    assert calc.stamp_tax(D("57000.00")) == D("432.63")
    assert calc.stamp_tax(D("100.00")) == D("0.76")  # 0.759 rounds half up


def test_rounding_half_up_to_cent() -> None:
    assert calc.base_pay(D("60.06")) == D("5.01")  # 5.005 -> 5.01 (banker's rounding gives 5.00)
    assert calc.base_pay(D("100000.06")) == D("8333.34")  # 8,333.338...
    assert calc.money(D("0.005")) == D("0.01")
    assert calc.money(D("0.0049")) == D("0.00")


def test_net_never_negative() -> None:
    with pytest.raises(calc.NegativeNet):
        calc.calculate(
            PayInput(
                annual_base=D("600000.00"),
                deductions=(DeductionItem("garnishment", D("100000.00")),),
            )
        )
    with pytest.raises(calc.NegativeNet):
        calc.net_pay(D("100.00"), D("0"), D("0"), D("0"), D("0"), D("100.01"))
    assert calc.net_pay(D("100.00"), D("0"), D("0"), D("0"), D("0"), D("100.00")) == D("0.00")


def test_negative_inputs_rejected() -> None:
    with pytest.raises(ValueError, match="negative_amount"):
        calc.calculate(PayInput(annual_base=D("600000.00"), bonuses=(D("-1.00"),)))


def test_zero_pay_gives_zero_everywhere() -> None:
    r = calc.calculate(PayInput(annual_base=D("0")))
    assert (r.gross, r.income_tax, r.net, r.employer_cost) == (D("0.00"),) * 4


def test_employer_cost_components() -> None:
    er_ssi, er_unemp, benefits, total = calc.employer_cost(
        D("57000.00"), D("57000.00"), [MEAL, HEALTH]
    )
    assert (er_ssi, er_unemp, benefits) == (D("8835.00"), D("1140.00"), D("1600.00"))
    assert total == D("68575.00")


# --- time inputs (FR-PAY-009) -------------------------------------------------

NOV_2026 = {"calendar_days": 30, "working_days": 21}  # 21 Monday-to-Friday days


def test_golden_overtime_payslip_every_step() -> None:
    r = calc.calculate(
        PayInput(
            annual_base=D("540000.00"),
            time=WorkedTime(**NOV_2026, employed_days=30, overtime_minutes=180),
        )
    )
    assert r.base_pay == D("45000.00")  # 1: 540,000 / 12, whole month
    assert r.overtime_pay == D("900.00")  # 45,000 / 225 h = 200/h; x 1.5 = 300/h; x 3 h
    assert r.gross == D("45900.00")  # 2: 45,000 + 900
    assert r.ssi_base == D("45900.00")  # 3: under the ceiling
    assert r.employee_ssi == D("6426.00")  # 4: 45,900 x 14%
    assert r.employee_unemployment == D("459.00")  # 4: 45,900 x 1%
    assert r.taxable_base == D("39015.00")  # 5: 45,900 - 6,426 - 459
    assert r.income_tax == D("5852.25")  # 6: 39,015 x 15%
    assert r.stamp_tax == D("348.38")  # 7: 45,900 x 0.759% = 348.381
    assert r.net == D("32814.37")  # 9: 45,900 - 6,426 - 459 - 5,852.25 - 348.38
    assert r.employer_ssi == D("7114.50")  # 10: 45,900 x 15.5%
    assert r.employer_unemployment == D("918.00")  # 10: 45,900 x 2%
    assert r.employer_cost == D("53932.50")  # 10: 45,900 + 7,114.50 + 918
    ot = next(ln for ln in r.lines if ln.code == "OVERTIME")
    assert (ot.kind, ot.amount, ot.label) == ("earning", D("900.00"), "Overtime, 3:00 h at 1.5x")
    earnings = sum(ln.amount for ln in r.lines if ln.kind == "earning")
    deductions = sum(ln.amount for ln in r.lines if ln.kind == "deduction")
    assert earnings == r.gross and earnings - deductions == r.net


def test_golden_brought_forward_overtime_payslip_every_step() -> None:
    """A late week of October (approved after October was locked) is paid in November as
    its own line, at October's rate. The ten steps are the same; only step 2 grows."""
    late = calc.BroughtForward(date(2026, 10, 19), 180, D("37500.00"))
    r = calc.calculate(
        PayInput(
            annual_base=D("540000.00"),
            time=WorkedTime(**NOV_2026, employed_days=30, overtime_minutes=180),
            brought_forward=(late,),
        )
    )
    assert r.base_pay == D("45000.00")  # 1: 540,000 / 12
    assert r.overtime_pay == D("900.00")  # own week: 45,000 / 225 x 1.5 = 300/h x 3 h
    assert r.brought_forward_pay == D("750.00")  # 37,500 / 225 x 1.5 = 250/h x 3 h
    assert r.gross == D("46650.00")  # 2: 45,000 + 900 + 750
    assert r.ssi_base == D("46650.00")  # 3: under the ceiling
    assert r.employee_ssi == D("6531.00")  # 4: 46,650 x 14%
    assert r.employee_unemployment == D("466.50")  # 4: 46,650 x 1%
    assert r.taxable_base == D("39652.50")  # 5: 46,650 - 6,531 - 466.50
    assert r.income_tax == D("5947.88")  # 6: 39,652.50 x 15% = 5,947.875
    assert r.stamp_tax == D("354.07")  # 7: 46,650 x 0.759% = 354.0735
    assert r.net == D("33350.55")  # 9: 46,650 - 6,531 - 466.50 - 5,947.88 - 354.07
    assert r.employer_ssi == D("7230.75")  # 10: 46,650 x 15.5%
    assert r.employer_unemployment == D("933.00")  # 10: 46,650 x 2%
    assert r.employer_cost == D("54813.75")  # 10: 46,650 + 7,230.75 + 933
    earning_lines = [(ln.code, ln.label, ln.amount) for ln in r.lines if ln.kind == "earning"]
    assert earning_lines == [
        ("BASE", "Base pay", D("45000.00")),
        ("OVERTIME", "Overtime, 3:00 h at 1.5x", D("900.00")),
        (
            "OVERTIME_BF",
            "Overtime brought forward (week of 2026-10-19), 3:00 h at 1.5x",
            D("750.00"),
        ),
    ]
    earnings = sum(ln.amount for ln in r.lines if ln.kind == "earning")
    deductions = sum(ln.amount for ln in r.lines if ln.kind == "deduction")
    assert earnings == r.gross and earnings - deductions == r.net


def test_brought_forward_week_needs_minutes() -> None:
    with pytest.raises(ValueError, match="invalid_time"):
        calc.calculate(
            PayInput(
                annual_base=D("540000.00"),
                brought_forward=(calc.BroughtForward(date(2026, 10, 19), 0, D("37500.00")),),
            )
        )


def test_overtime_rate_and_rounding() -> None:
    assert D("1.5") == calc.OVERTIME_MULTIPLIER and D("225") == calc.MONTHLY_HOURS
    # 50,000 / 225 x 1.5 x 2 h = 666.666... -> 666.67 (rounded once, half up)
    assert calc.overtime_pay(D("50000.00"), 120) == D("666.67")
    assert calc.overtime_pay(D("45000.00"), 15) == D("75.00")  # a quarter hour at 300/h
    assert calc.overtime_pay(D("45000.00"), 0) == D("0.00")


def test_whole_month_without_overtime_changes_nothing() -> None:
    whole = calc.calculate(
        PayInput(
            annual_base=D("600000.00"),
            bonuses=(D("5000.00"),),
            benefits=(MEAL, HEALTH),
            deductions=(DeductionItem("union_fee", D("300.00")),),
            time=WorkedTime(**NOV_2026, employed_days=30),
        )
    )
    assert whole == golden()  # every step and every line, labels included
    assert not any(ln.code == "OVERTIME" for ln in whole.lines)


def test_part_month_and_unpaid_days_cut_the_base() -> None:
    monthly = D("45000.00")
    # Leaves on 16 Nov: employed 1 to 15 Nov, 15 of 30 days.
    assert calc.earned_base(monthly, WorkedTime(**NOV_2026, employed_days=15)) == D("22500.00")
    # Two unpaid days out of 21 working days: 45,000 x 2 / 21 = 4,285.714...
    two_unpaid = WorkedTime(**NOV_2026, employed_days=30, unpaid_days=2)
    assert calc.earned_base(monthly, two_unpaid) == D("40714.29")
    both = WorkedTime(**NOV_2026, employed_days=15, unpaid_days=2)
    assert calc.earned_base(monthly, both) == D("18214.29")  # 22,500 - 4,285.714...
    # Never below zero.
    none_left = WorkedTime(**NOV_2026, employed_days=1, unpaid_days=21)
    assert calc.earned_base(monthly, none_left) == D("0.00")
    r = calc.calculate(PayInput(annual_base=D("540000.00"), time=both))
    base = next(ln for ln in r.lines if ln.code == "BASE")
    assert (base.amount, base.label) == (
        D("18214.29"),
        "Base pay, 15 of 30 days, less 2 unpaid days",
    )
    assert r.gross == D("18214.29")
    # Overtime is paid at the full monthly rate even in a part month.
    r = calc.calculate(
        PayInput(
            annual_base=D("540000.00"),
            time=WorkedTime(**NOV_2026, employed_days=15, overtime_minutes=60),
        )
    )
    assert (r.base_pay, r.overtime_pay, r.gross) == (D("22500.00"), D("300.00"), D("22800.00"))


@pytest.mark.parametrize(
    "time",
    [
        WorkedTime(calendar_days=30, working_days=21, employed_days=31),
        WorkedTime(calendar_days=30, working_days=21, employed_days=-1),
        WorkedTime(calendar_days=30, working_days=21, employed_days=30, unpaid_days=22),
        WorkedTime(calendar_days=30, working_days=21, employed_days=30, overtime_minutes=-15),
        WorkedTime(calendar_days=0, working_days=21, employed_days=0),
    ],
)
def test_impossible_time_rejected(time: WorkedTime) -> None:
    with pytest.raises(ValueError, match="invalid_time"):
        calc.calculate(PayInput(annual_base=D("540000.00"), time=time))


def test_money_is_decimal_never_float() -> None:
    r = golden()
    for field in ("gross", "net", "income_tax", "employer_cost"):
        assert isinstance(getattr(r, field), D)
    assert all(isinstance(ln.amount, D) for ln in r.lines)
