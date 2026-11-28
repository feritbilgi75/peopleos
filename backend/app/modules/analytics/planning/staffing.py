"""Module 3 planning: pure staffing formulas (MODULE3_PLAN.md section 3.2).

* Required headcount: ``forecast * (1 + growth_pct / 100)`` at the end of the horizon.
  The growth percentage is the business objective the user types in.
* Staffing gap: ``required - forecast``. Positive means hires are needed.
* Capacity in hours: ``fte * 160 * (1 - absenteeism_pct / 100)`` per month. 160 hours per
  FTE and month is a stated constant, not read from any contract data.
* Personnel cost: ``fte * cost_per_fte * (1 + raise_pct / 100)`` from the raise month on,
  ``fte * cost_per_fte`` before it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

HOURS_PER_FTE_MONTH: Final = 160
GROWTH_MIN: Final = -50.0
GROWTH_MAX: Final = 100.0
RAISE_MIN: Final = 0.0
RAISE_MAX: Final = 30.0


def required_headcount(forecast_headcount: float, growth_pct: float) -> float:
    return forecast_headcount * (1 + growth_pct / 100)


def staffing_gap(required: float, forecast_headcount: float) -> float:
    return required - forecast_headcount


def capacity_hours(fte: float, absenteeism_pct: float) -> float:
    return fte * HOURS_PER_FTE_MONTH * (1 - absenteeism_pct / 100)


def personnel_cost(
    fte: float, cost_per_fte: float, raise_pct: float, month_index: int, raise_month: int
) -> float:
    """Cost for forecast month ``month_index`` (1 = first). The raise counts from
    ``raise_month`` on."""
    factor = 1 + raise_pct / 100 if month_index >= raise_month else 1.0
    return fte * cost_per_fte * factor


def validate_objective(growth_pct: float, raise_pct: float, raise_month: int, horizon: int) -> None:
    """Raises ``ValueError`` with a plain message when an input is outside its range."""
    if not GROWTH_MIN <= growth_pct <= GROWTH_MAX:
        raise ValueError(f"growth_pct must be between {GROWTH_MIN:g} and {GROWTH_MAX:g}")
    if not RAISE_MIN <= raise_pct <= RAISE_MAX:
        raise ValueError(f"raise_pct must be between {RAISE_MIN:g} and {RAISE_MAX:g}")
    if not 1 <= raise_month <= horizon:
        raise ValueError("raise_month must be inside the forecast horizon")


@dataclass(frozen=True)
class PlanningNumbers:
    growth_pct: float
    forecast_headcount_end: float
    required_headcount: float
    staffing_gap: float
    absenteeism_pct: float
    capacity_hours: tuple[float, ...]
    personnel_cost: tuple[float, ...] | None  # None when the caller may not see pay data


def plan(
    headcount: Sequence[float],
    fte: Sequence[float],
    *,
    growth_pct: float,
    absenteeism_pct: float,
    cost_per_fte: float | None,
    raise_pct: float,
    raise_month: int,
) -> PlanningNumbers:
    """Planning table for forecast months 1..n. ``headcount`` and ``fte`` are forecasts of
    equal length. ``cost_per_fte`` is ``None`` when pay-based numbers must stay hidden."""
    if len(headcount) != len(fte) or not headcount:
        raise ValueError("headcount and fte forecasts must have the same, non-zero length")
    validate_objective(growth_pct, raise_pct, raise_month, len(headcount))
    end = headcount[-1]
    required = required_headcount(end, growth_pct)
    cost = None
    if cost_per_fte is not None:
        cost = tuple(
            personnel_cost(f, cost_per_fte, raise_pct, i, raise_month)
            for i, f in enumerate(fte, start=1)
        )
    return PlanningNumbers(
        growth_pct,
        end,
        required,
        staffing_gap(required, end),
        absenteeism_pct,
        tuple(capacity_hours(f, absenteeism_pct) for f in fte),
        cost,
    )
