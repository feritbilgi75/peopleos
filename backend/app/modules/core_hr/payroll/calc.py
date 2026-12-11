"""Payroll calculation (pure domain; no framework imports).

All rates and thresholds are FICTIONAL and simplified. This is not a legal payroll engine.
Money is ``Decimal``. Each step rounds half up to one cent (MODULE1_PLAN.md section 3.4).

Ten steps:
 1. base pay = annual base / 12, cut to the days employed and less unpaid absence days
 2. gross = base pay + overtime pay + bonuses + taxable benefit values
 3. social security base = gross, capped at a ceiling
 4. employee social security and unemployment on that base
 5. income tax base = gross - employee contributions
 6. income tax on cumulative yearly brackets
 7. stamp tax on gross
 8. other deductions
 9. net = gross - contributions - income tax - stamp tax - deductions (never negative)
10. employer cost = gross + employer contributions + benefit employer cost

Time inputs (FR-PAY-009) change steps 1 and 2 only. A part month pays the employed share of
the calendar days. Each unpaid absence day removes one working day's share. Overtime pays the
monthly base / MONTHLY_HOURS per hour, times OVERTIME_MULTIPLIER. All values are fictional.
Overtime of a week approved after its own month was locked is brought forward: it is paid
in a later run as its own earnings line, at the same rate rule, from the monthly base of
the week's own month. It is part of gross in step 2 like any overtime.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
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

# Overtime (fictional). Hourly rate = monthly base / MONTHLY_HOURS; overtime pays
# OVERTIME_MULTIPLIER times that rate for each hour.
OVERTIME_MULTIPLIER = Decimal("1.5")
MONTHLY_HOURS = Decimal("225")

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
class WorkedTime:
    """Time facts of one period. Days are whole days; overtime is in minutes."""

    calendar_days: int  # days in the period
    employed_days: int  # calendar days the person was employed in the period
    working_days: int  # Monday to Friday days in the period
    unpaid_days: int = 0  # Monday to Friday unpaid absence days while employed
    overtime_minutes: int = 0  # approved weekly overtime that belongs to the period


@dataclass(frozen=True)
class BroughtForward:
    """Approved overtime of an earlier, locked month that its own run did not pay."""

    week_start: date  # Monday of the ISO week
    overtime_minutes: int
    monthly_base: Decimal  # monthly base of the week's own month (the rate it was earned at)


@dataclass(frozen=True)
class PayInput:
    annual_base: Decimal
    bonuses: tuple[Decimal, ...] = ()
    benefits: tuple[BenefitItem, ...] = ()
    deductions: tuple[DeductionItem, ...] = ()
    # Income tax base of earlier approved months in the same year.
    cumulative_tax_base: Decimal = ZERO
    # None: a whole month with no overtime and no unpaid days.
    time: WorkedTime | None = None
    # Overtime weeks of earlier locked months, paid here once (FR-PAY-009).
    brought_forward: tuple[BroughtForward, ...] = ()


@dataclass(frozen=True)
class Line:
    code: str
    label: str
    kind: str  # earning | deduction | employer
    amount: Decimal


@dataclass(frozen=True)
class PayslipResult:
    base_pay: Decimal  # paid base, after the part-month and unpaid-day cuts
    overtime_pay: Decimal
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
    brought_forward_pay: Decimal = ZERO  # sum of the brought-forward lines


# --- the ten steps, one function each so tests can pin every step ---


def base_pay(annual_base: Decimal) -> Decimal:  # step 1
    return money(annual_base / 12)


def _check_time(t: WorkedTime) -> None:
    ok = (
        t.calendar_days > 0
        and t.working_days > 0
        and 0 <= t.employed_days <= t.calendar_days
        and 0 <= t.unpaid_days <= t.working_days
        and t.overtime_minutes >= 0
    )
    if not ok:
        raise ValueError("invalid_time")


def earned_base(monthly: Decimal, t: WorkedTime | None) -> Decimal:
    """Step 1 cuts: the employed share of the month, less one working day per unpaid day."""
    if t is None:
        return monthly
    part = monthly * t.employed_days / t.calendar_days
    cut = monthly * t.unpaid_days / t.working_days
    return money(max(part - cut, ZERO))


def overtime_pay(monthly: Decimal, minutes: int) -> Decimal:
    """Hours x (monthly base / MONTHLY_HOURS) x OVERTIME_MULTIPLIER, rounded once."""
    return money(monthly * OVERTIME_MULTIPLIER * minutes / (MONTHLY_HOURS * 60))


def gross_pay(
    base: Decimal,
    bonuses: Iterable[Decimal],
    benefits: Iterable[BenefitItem],
    overtime: Decimal = ZERO,
) -> Decimal:
    """Step 2. Non-taxable benefits are not part of gross."""
    taxable = sum((b.monthly_value for b in benefits if b.taxable), ZERO)
    return money(base + overtime + sum(bonuses, ZERO) + taxable)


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


def _base_label(t: WorkedTime | None) -> str:
    parts = ["Base pay"]
    if t is not None and t.employed_days < t.calendar_days:
        parts.append(f"{t.employed_days} of {t.calendar_days} days")
    if t is not None and t.unpaid_days:
        parts.append(f"less {t.unpaid_days} unpaid day{'s' if t.unpaid_days > 1 else ''}")
    return ", ".join(parts)


def _overtime_label(minutes: int) -> str:
    return f"Overtime, {minutes // 60}:{minutes % 60:02d} h at {OVERTIME_MULTIPLIER}x"


def _brought_forward_label(week_start: date, minutes: int) -> str:
    return (
        f"Overtime brought forward (week of {week_start.isoformat()}), "
        f"{minutes // 60}:{minutes % 60:02d} h at {OVERTIME_MULTIPLIER}x"
    )


def calculate(inp: PayInput) -> PayslipResult:
    if any(w.overtime_minutes <= 0 for w in inp.brought_forward):
        raise ValueError("invalid_time")
    _non_negative(
        [inp.annual_base, inp.cumulative_tax_base, *inp.bonuses]
        + [w.monthly_base for w in inp.brought_forward]
        + [b.monthly_value for b in inp.benefits]
        + [b.employer_cost for b in inp.benefits]
        + [d.amount for d in inp.deductions]
    )
    if inp.time is not None:
        _check_time(inp.time)
    monthly = base_pay(inp.annual_base)
    base = earned_base(monthly, inp.time)
    minutes = inp.time.overtime_minutes if inp.time is not None else 0
    overtime = overtime_pay(monthly, minutes)
    carried = [(w, overtime_pay(w.monthly_base, w.overtime_minutes)) for w in inp.brought_forward]
    carried_pay = sum((amount for _, amount in carried), ZERO)
    gross = gross_pay(base, inp.bonuses, inp.benefits, overtime + carried_pay)
    capped = ssi_base(gross)
    ee_ssi, ee_unemp = employee_contributions(capped)
    taxable = income_tax_base(gross, ee_ssi, ee_unemp)
    tax = income_tax(inp.cumulative_tax_base, taxable)
    stamp = stamp_tax(gross)
    deductions = other_deductions(inp.deductions)
    net = net_pay(gross, ee_ssi, ee_unemp, tax, stamp, deductions)
    er_ssi, er_unemp, benefit_cost, total_cost = employer_cost(gross, capped, inp.benefits)

    lines: list[Line] = [Line("BASE", _base_label(inp.time), "earning", base)]
    if minutes:
        lines.append(Line("OVERTIME", _overtime_label(minutes), "earning", overtime))
    for w, amount in carried:
        label = _brought_forward_label(w.week_start, w.overtime_minutes)
        lines.append(Line("OVERTIME_BF", label, "earning", amount))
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
        overtime_pay=overtime,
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
        brought_forward_pay=carried_pay,
    )
