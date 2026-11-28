"""Golden tests for the pure payroll calculation (MODULE1_PLAN.md 3.4).

Every expected value is worked out by hand in the comment next to it. Rates are fictional.
"""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from app.modules.core_hr.payroll import calc
from app.modules.core_hr.payroll.calc import BenefitItem, DeductionItem, PayInput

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


def test_money_is_decimal_never_float() -> None:
    r = golden()
    for field in ("gross", "net", "income_tax", "employer_cost"):
        assert isinstance(getattr(r, field), D)
    assert all(isinstance(ln.amount, D) for ln in r.lines)
