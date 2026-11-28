"""Payroll calculation (pure domain; no framework imports).

All rates and thresholds are FICTIONAL and simplified. This is not a legal payroll engine.
Money is ``Decimal``. Each step rounds half up to one cent (MODULE1_PLAN.md section 3.4).

Ten steps:
 1. base pay = annual base / 12
 2. gross = base pay + bonuses + taxable benefit values
 3. social security base = gross, capped at a ceiling
 4. employee social security and unemployment on that base
 5. income tax base = gross - employee contributions
 6. income tax on cumulative yearly brackets
 7. stamp tax on gross
 8. other deductions
 9. net = gross - contributions - income tax - stamp tax - deductions (never negative)
10. employer cost = gross + employer contributions + benefit employer cost
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")

# Fictional rates. Named so tests and the UI can say where a number comes from.
SSI_CEILING_MONTHLY = Decimal("195000.00")
EMPLOYEE_SSI_RATE = Decimal("0.14")
EMPLOYEE_UNEMPLOYMENT_RATE = Decimal("0.01")
EMPLOYER_SSI_RATE = Decimal("0.155")
EMPLOYER_UNEMPLOYMENT_RATE = Decimal("0.02")
STAMP_TAX_RATE = Decimal("0.00759")

# Cumulative yearly income tax brackets: (upper bound or None, rate).
BRACKET_1_LIMIT = Decimal("158000")
BRACKET_2_LIMIT = Decimal("330000")
BRACKET_3_LIMIT = Decimal("1200000")
BRACKET_4_LIMIT = Decimal("4300000")
INCOME_TAX_BRACKETS: tuple[tuple[Decimal | None, Decimal], ...] = (
    (BRACKET_1_LIMIT, Decimal("0.15")),
    (BRACKET_2_LIMIT, Decimal("0.20")),
    (BRACKET_3_LIMIT, Decimal("0.27")),
    (BRACKET_4_LIMIT, Decimal("0.35")),
    (None, Decimal("0.40")),
)


class NegativeNet(ValueError):
    """Deductions would push net pay below zero. The run stays a draft."""


def money(value: Decimal) -> Decimal:
    """Round half up to one cent."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _non_negative(values: Iterable[Decimal]) -> None:
    if any(v < 0 for v in values):
        raise ValueError("negative_amount")


@dataclass(frozen=True)
class BenefitItem:
    code: str
    label: str
    monthly_value: Decimal
    employer_cost: Decimal
    taxable: bool


@dataclass(frozen=True)
class DeductionItem:
    kind: str
    amount: Decimal


@dataclass(frozen=True)
class PayInput:
    annual_base: Decimal
    bonuses: tuple[Decimal, ...] = ()
    benefits: tuple[BenefitItem, ...] = ()
    deductions: tuple[DeductionItem, ...] = ()
    # Income tax base of earlier approved months in the same year.
    cumulative_tax_base: Decimal = ZERO


@dataclass(frozen=True)
class Line:
    code: str
    label: str
    kind: str  # earning | deduction | employer
    amount: Decimal


@dataclass(frozen=True)
class PayslipResult:
    base_pay: Decimal
    gross: Decimal
    ssi_base: Decimal
    employee_ssi: Decimal
    employee_unemployment: Decimal
    taxable_base: Decimal
    income_tax: Decimal
    stamp_tax: Decimal
    other_deductions: Decimal
    net: Decimal
    employer_ssi: Decimal
    employer_unemployment: Decimal
    benefit_employer_cost: Decimal
    employer_cost: Decimal
    lines: tuple[Line, ...]


# --- the ten steps, one function each so tests can pin every step ---


def base_pay(annual_base: Decimal) -> Decimal:  # step 1
    return money(annual_base / 12)


def gross_pay(
    base: Decimal, bonuses: Iterable[Decimal], benefits: Iterable[BenefitItem]
) -> Decimal:
    """Step 2. Non-taxable benefits are not part of gross."""
    taxable = sum((b.monthly_value for b in benefits if b.taxable), ZERO)
    return money(base + sum(bonuses, ZERO) + taxable)


def ssi_base(gross: Decimal) -> Decimal:  # step 3
    return min(gross, SSI_CEILING_MONTHLY)


def employee_contributions(base: Decimal) -> tuple[Decimal, Decimal]:  # step 4
    return money(base * EMPLOYEE_SSI_RATE), money(base * EMPLOYEE_UNEMPLOYMENT_RATE)


def income_tax_base(
    gross: Decimal, employee_ssi: Decimal, employee_unemployment: Decimal
) -> Decimal:
    return gross - employee_ssi - employee_unemployment  # step 5


def yearly_tax(cumulative_base: Decimal) -> Decimal:
    """Exact tax on a cumulative yearly base, before rounding."""
    tax = Decimal(0)
    lower = Decimal(0)
    for upper, rate in INCOME_TAX_BRACKETS:
        if upper is None or cumulative_base <= upper:
            return tax + (cumulative_base - lower) * rate
        tax += (upper - lower) * rate
        lower = upper
    return tax  # pragma: no cover - the last bracket has no upper bound


def income_tax(cumulative_before: Decimal, taxable_base: Decimal) -> Decimal:  # step 6
    return money(yearly_tax(cumulative_before + taxable_base) - yearly_tax(cumulative_before))


def stamp_tax(gross: Decimal) -> Decimal:  # step 7
    return money(gross * STAMP_TAX_RATE)


def other_deductions(items: Iterable[DeductionItem]) -> Decimal:  # step 8
    return money(sum((d.amount for d in items), ZERO))


def net_pay(  # step 9
    gross: Decimal,
    employee_ssi: Decimal,
    employee_unemployment: Decimal,
    tax: Decimal,
    stamp: Decimal,
    deductions: Decimal,
) -> Decimal:
    net = gross - employee_ssi - employee_unemployment - tax - stamp - deductions
    if net < 0:
        raise NegativeNet("negative_net")
    return net


def employer_cost(
    gross: Decimal, base: Decimal, benefits: Iterable[BenefitItem]
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Step 10. Returns (employer SSI, employer unemployment, benefit cost, total)."""
    er_ssi = money(base * EMPLOYER_SSI_RATE)
    er_unemp = money(base * EMPLOYER_UNEMPLOYMENT_RATE)
    benefit_cost = money(sum((b.employer_cost for b in benefits), ZERO))
    return er_ssi, er_unemp, benefit_cost, gross + er_ssi + er_unemp + benefit_cost


def calculate(inp: PayInput) -> PayslipResult:
    _non_negative(
        [inp.annual_base, inp.cumulative_tax_base, *inp.bonuses]
        + [b.monthly_value for b in inp.benefits]
        + [b.employer_cost for b in inp.benefits]
        + [d.amount for d in inp.deductions]
    )
    base = base_pay(inp.annual_base)
    gross = gross_pay(base, inp.bonuses, inp.benefits)
    capped = ssi_base(gross)
    ee_ssi, ee_unemp = employee_contributions(capped)
    taxable = income_tax_base(gross, ee_ssi, ee_unemp)
    tax = income_tax(inp.cumulative_tax_base, taxable)
    stamp = stamp_tax(gross)
    deductions = other_deductions(inp.deductions)
    net = net_pay(gross, ee_ssi, ee_unemp, tax, stamp, deductions)
    er_ssi, er_unemp, benefit_cost, total_cost = employer_cost(gross, capped, inp.benefits)

    lines: list[Line] = [Line("BASE", "Base pay", "earning", base)]
    lines += [Line("BONUS", "Bonus", "earning", money(b)) for b in inp.bonuses]
    for b in inp.benefits:
        # Non-taxable benefits are listed but are not paid in cash.
        kind = "earning" if b.taxable else "employer"
        lines.append(Line(f"BEN_{b.code}", b.label, kind, money(b.monthly_value)))
    lines += [
        Line("EE_SSI", "Employee social security", "deduction", ee_ssi),
        Line("EE_UNEMP", "Employee unemployment", "deduction", ee_unemp),
        Line("INCOME_TAX", "Income tax", "deduction", tax),
        Line("STAMP_TAX", "Stamp tax", "deduction", stamp),
    ]
    lines += [
        Line(f"DED_{d.kind.upper()}", d.kind, "deduction", money(d.amount)) for d in inp.deductions
    ]
    lines += [
        Line("ER_SSI", "Employer social security", "employer", er_ssi),
        Line("ER_UNEMP", "Employer unemployment", "employer", er_unemp),
    ]
    if benefit_cost:
        lines.append(Line("ER_BENEFITS", "Benefit employer cost", "employer", benefit_cost))
    return PayslipResult(
        base_pay=base,
        gross=gross,
        ssi_base=capped,
        employee_ssi=ee_ssi,
        employee_unemployment=ee_unemp,
        taxable_base=taxable,
        income_tax=tax,
        stamp_tax=stamp,
        other_deductions=deductions,
        net=net,
        employer_ssi=er_ssi,
        employer_unemployment=er_unemp,
        benefit_employer_cost=benefit_cost,
        employer_cost=total_cost,
        lines=tuple(lines),
    )
