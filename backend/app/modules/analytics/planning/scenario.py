"""Module 3 planning: pure scenario maths (MODULE3_PLAN.md section 3.5).

A scenario holds zero or more of three levers: a hiring plan, restructurings and pay raises.
``simulate`` runs 12 monthly steps per department and returns the scenario next to the
baseline (same run without levers), so every difference traces to one input.

Each department holds two pools: *legacy* people (employed today) and *hires* (added by the
plan). A pool has heads, FTE and monthly cost. Per month, in this order:

1. Baseline leavers: legacy heads, FTE, cost and per-grade cost shrink by
   ``turnover_pct / 100 / 12``, kept fractional, no backfill. Hires do not leave inside the
   12 months (an assumption, stated on screen), so one hire adds exactly one head.
2. Restructuring of this month: ``positions_removed`` people leave at the department's mean
   cost per head (all pools shrink by the same share). Severance is
   ``removed * severance_months * mean cost per head``, counted once in this month only.
   With a target department, everyone who remains moves there with their cost; the source
   department is then empty.
3. Hires of this month: heads and FTE (1.0 each) are added, and
   ``annual_cost_per_hire / 12`` per head per month from this month on.
4. Raises of this month multiply the cost of their scope by ``1 + percent / 100`` from this
   month on. Scope ``all`` and ``department`` cover legacy people and hires so far. Scope
   ``pay_grade`` covers only the legacy people of that grade, because hires have no grade.
5. The month is recorded: heads, FTE, cost (plus one-off severance) and capacity
   ``fte * 160 * (1 - absenteeism / 100)``.

No behavioural effect is assumed: a raise does not lower turnover, and cuts do not raise it.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final

from app.modules.analytics.domain import add_months, format_month
from app.modules.analytics.planning.staffing import capacity_hours

MONTHS: Final = 12
MAX_ROWS: Final = 50  # per lever kind
HIRE_COUNT_MAX: Final = 500
RAISE_MAX_PCT: Final = 30.0
SEVERANCE_MAX_MONTHS: Final = 12
COST_PER_HIRE_MAX: Final = 100_000_000.0
SCOPES: Final = ("all", "department", "pay_grade")

ASSUMPTIONS: Final = (
    "No behavioural effect: a raise does not lower turnover and a cut does not raise it.",
    "Baseline leavers are the department's voluntary turnover rate divided by 12 each month, "
    "kept fractional, with no backfill.",
    "People hired by the plan stay for the whole 12 months and count as 1.0 FTE each.",
    "Removed positions leave at the department's mean cost per head.",
    "Capacity is FTE times 160 hours, reduced by the department's recent absenteeism rate.",
)


class ScenarioError(ValueError):
    """The levers break a rule. The message is shown to the user."""


@dataclass(frozen=True)
class HirePlan:
    department_id: int
    month: int  # 1..12
    count: int
    annual_cost_per_hire: float


@dataclass(frozen=True)
class Restructuring:
    from_department_id: int
    to_department_id: int | None
    positions_removed: int
    month: int
    severance_months: int


@dataclass(frozen=True)
class Raise:
    percent: float
    scope: str  # all | department | pay_grade
    scope_value: str | None  # department id as text, or the pay grade
    month: int


@dataclass(frozen=True)
class Levers:
    hiring: tuple[HirePlan, ...] = ()
    restructuring: tuple[Restructuring, ...] = ()
    raises: tuple[Raise, ...] = ()

    def kinds(self) -> list[str]:
        """Lever kinds in use, for audit payloads (no values)."""
        out = []
        if self.hiring:
            out.append("hiring")
        if self.restructuring:
            out.append("restructuring")
        if self.raises:
            out.append("compensation")
        return out


@dataclass(frozen=True)
class DeptStart:
    """Today's state of one department, as read from the ports."""

    department_id: int
    name: str
    heads: int
    fte: float
    grade_costs: Mapping[str, float]  # monthly cost per pay grade
    turnover_pct: float  # voluntary turnover, last 12 months
    absenteeism_pct: float

    @property
    def monthly_cost(self) -> float:
        return sum(self.grade_costs.values())


# --- Validation -------------------------------------------------------------------------------


def _check_month(month: int, what: str) -> None:
    if not 1 <= month <= MONTHS:
        raise ScenarioError(f"{what}: month must be between 1 and {MONTHS}.")


def _target(start: Mapping[int, DeptStart], department_id: int, k: int, what: str) -> DeptStart:
    dept = start.get(department_id)
    if dept is None:
        raise ScenarioError(f"{what}: unknown department {department_id}.")
    if dept.heads < k:
        raise ScenarioError(f"{what}: a department with fewer than {k} people cannot be a target.")
    return dept


def validate_levers(
    levers: Levers, start: Mapping[int, DeptStart], k: int, grades: Collection[str]
) -> None:
    """Raises ``ScenarioError`` on the first broken rule. ``k`` is the small-group limit."""
    for name, rows in (
        ("hiring", levers.hiring),
        ("restructuring", levers.restructuring),
        ("compensation", levers.raises),
    ):
        if len(rows) > MAX_ROWS:
            raise ScenarioError(f"At most {MAX_ROWS} {name} rows are allowed.")
    for h in levers.hiring:
        _target(start, h.department_id, k, "Hiring plan")
        _check_month(h.month, "Hiring plan")
        if not 1 <= h.count <= HIRE_COUNT_MAX:
            raise ScenarioError(f"Hiring plan: count must be between 1 and {HIRE_COUNT_MAX}.")
        if not (math.isfinite(h.annual_cost_per_hire) and h.annual_cost_per_hire > 0):
            raise ScenarioError("Hiring plan: annual cost per hire must be above zero.")
        if h.annual_cost_per_hire > COST_PER_HIRE_MAX:
            raise ScenarioError("Hiring plan: annual cost per hire is too large.")
    for r in levers.restructuring:
        source = _target(start, r.from_department_id, k, "Restructuring")
        if r.to_department_id is not None:
            if r.to_department_id == r.from_department_id:
                raise ScenarioError("Restructuring: source and target department are the same.")
            _target(start, r.to_department_id, k, "Restructuring")
        _check_month(r.month, "Restructuring")
        if r.positions_removed < 0:
            raise ScenarioError("Restructuring: positions removed cannot be negative.")
        if r.positions_removed > source.heads:
            raise ScenarioError("Restructuring: more positions removed than the department has.")
        if not 0 <= r.severance_months <= SEVERANCE_MAX_MONTHS:
            raise ScenarioError(
                f"Restructuring: severance must be between 0 and {SEVERANCE_MAX_MONTHS} months."
            )
    for c in levers.raises:
        _check_month(c.month, "Compensation")
        if not (math.isfinite(c.percent) and 0 <= c.percent <= RAISE_MAX_PCT):
            raise ScenarioError(f"Compensation: percent must be between 0 and {RAISE_MAX_PCT:g}.")
        if c.scope not in SCOPES:
            raise ScenarioError("Compensation: scope must be all, department or pay_grade.")
        if c.scope == "department":
            try:
                department_id = int(c.scope_value or "")
            except ValueError as exc:
                raise ScenarioError("Compensation: scope value must be a department id.") from exc
            _target(start, department_id, k, "Compensation")
        elif c.scope == "pay_grade" and c.scope_value not in grades:
            raise ScenarioError("Compensation: unknown pay grade.")


# --- Simulation -------------------------------------------------------------------------------


@dataclass
class _Dept:
    start: DeptStart
    legacy_heads: float
    legacy_fte: float
    legacy_cost: float
    grades: dict[str, float]
    hire_heads: float = 0.0
    hire_fte: float = 0.0
    hire_cost: float = 0.0

    @property
    def heads(self) -> float:
        return self.legacy_heads + self.hire_heads

    @property
    def fte(self) -> float:
        return self.legacy_fte + self.hire_fte

    @property
    def cost(self) -> float:
        return self.legacy_cost + self.hire_cost

    def scale_legacy(self, factor: float) -> None:
        """Keep ``factor`` of the legacy pool (baseline leavers)."""
        self.legacy_heads *= factor
        self.legacy_fte *= factor
        self.legacy_cost *= factor
        self.grades = {g: v * factor for g, v in self.grades.items()}

    def scale(self, factor: float) -> None:
        """Keep ``factor`` of every pool (people leave in proportion)."""
        self.scale_legacy(factor)
        self.hire_heads *= factor
        self.hire_fte *= factor
        self.hire_cost *= factor


def _fresh(start: Iterable[DeptStart]) -> dict[int, _Dept]:
    return {
        d.department_id: _Dept(d, float(d.heads), d.fte, d.monthly_cost, dict(d.grade_costs))
        for d in start
    }


@dataclass(frozen=True)
class MonthPoint:
    month: int  # 1..12
    headcount: float
    fte: float
    cost: float  # monthly personnel cost including one-off severance of this month
    capacity: float  # hours
    one_off: float


@dataclass(frozen=True)
class Event:
    month: int
    kind: str  # hiring | restructuring | compensation
    department_id: int | None
    detail: dict[str, Any]


@dataclass(frozen=True)
class DeptEnd:
    department_id: int
    headcount: float
    cost: float  # month 12, without one-offs
    fte: float


@dataclass(frozen=True)
class Run:
    points: tuple[MonthPoint, ...]
    departments: dict[int, DeptEnd]
    events: tuple[Event, ...]
    warnings: tuple[str, ...]


def _record(depts: Mapping[int, _Dept], month: int, one_off: float) -> MonthPoint:
    heads = sum(d.heads for d in depts.values())
    fte = sum(d.fte for d in depts.values())
    cost = sum(d.cost for d in depts.values())
    hours = sum(capacity_hours(d.fte, d.start.absenteeism_pct) for d in depts.values())
    return MonthPoint(month, heads, fte, cost + one_off, hours, one_off)


def _restructure(
    depts: dict[int, _Dept], r: Restructuring, events: list[Event], warnings: list[str]
) -> float:
    source = depts[r.from_department_id]
    total = source.heads
    if total <= 0:
        warnings.append(f"Month {r.month}: restructuring of an empty department had no effect.")
        return 0.0
    removed = min(float(r.positions_removed), total)
    if removed < r.positions_removed:
        warnings.append(
            f"Month {r.month}: only {removed:.2f} of {r.positions_removed} positions "
            "could be removed because fewer people were left."
        )
    mean = source.cost / total
    severance = removed * r.severance_months * mean
    source.scale(1 - removed / total)
    moved = 0.0
    if r.to_department_id is not None:
        target = depts[r.to_department_id]
        moved = source.heads
        target.legacy_heads += source.legacy_heads
        target.legacy_fte += source.legacy_fte
        target.legacy_cost += source.legacy_cost
        for g, v in source.grades.items():
            target.grades[g] = target.grades.get(g, 0.0) + v
        target.hire_heads += source.hire_heads
        target.hire_fte += source.hire_fte
        target.hire_cost += source.hire_cost
        source.scale(0.0)
    events.append(
        Event(
            r.month,
            "restructuring",
            r.from_department_id,
            {
                "to_department_id": r.to_department_id,
                "positions_removed": round(removed, 2),
                "people_moved": round(moved, 2),
                "severance_cost": round(severance, 2),
            },
        )
    )
    return severance


def _apply_raise(depts: Mapping[int, _Dept], c: Raise, events: list[Event]) -> None:
    factor = 1 + c.percent / 100
    covered: list[int] = []
    for dept_id, d in depts.items():
        if c.scope == "all" or (c.scope == "department" and str(dept_id) == str(c.scope_value)):
            d.legacy_cost *= factor
            d.hire_cost *= factor
            d.grades = {g: v * factor for g, v in d.grades.items()}
            covered.append(dept_id)
        elif c.scope == "pay_grade" and c.scope_value in d.grades:
            before = d.grades[c.scope_value]
            d.grades[c.scope_value] = before * factor
            d.legacy_cost += before * (factor - 1)
            covered.append(dept_id)
    events.append(
        Event(
            c.month,
            "compensation",
            int(c.scope_value) if c.scope == "department" and c.scope_value else None,
            {
                "percent": c.percent,
                "scope": c.scope,
                "scope_value": c.scope_value,
                "departments_covered": len(covered),
            },
        )
    )


def run(start: Iterable[DeptStart], levers: Levers) -> Run:
    """Twelve monthly steps. ``levers`` must already be validated."""
    depts = _fresh(start)
    events: list[Event] = []
    warnings: list[str] = []
    points: list[MonthPoint] = []
    for month in range(1, MONTHS + 1):
        for d in depts.values():  # 1. baseline leavers (legacy people only)
            d.scale_legacy(1 - d.start.turnover_pct / 100 / 12)
        one_off = 0.0
        for r in levers.restructuring:  # 2.
            if r.month == month:
                one_off += _restructure(depts, r, events, warnings)
        for h in levers.hiring:  # 3.
            if h.month == month:
                d = depts[h.department_id]
                d.hire_heads += h.count
                d.hire_fte += h.count
                d.hire_cost += h.count * h.annual_cost_per_hire / 12
                events.append(
                    Event(
                        month,
                        "hiring",
                        h.department_id,
                        {
                            "count": h.count,
                            "monthly_cost_added": round(h.count * h.annual_cost_per_hire / 12, 2),
                        },
                    )
                )
        for c in levers.raises:  # 4.
            if c.month == month:
                _apply_raise(depts, c, events)
        points.append(_record(depts, month, one_off))  # 5.
    ends = {i: DeptEnd(i, d.heads, d.cost, d.fte) for i, d in depts.items()}
    return Run(tuple(points), ends, tuple(events), tuple(warnings))


# --- Result -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Totals:
    headcount_end: float
    fte_end: float
    cost_month_12: float
    cost_12_months: float  # sum of the 12 monthly costs, one-offs included
    capacity_12_months: float
    one_off_total: float

    def minus(self, other: Totals) -> Totals:
        return Totals(
            self.headcount_end - other.headcount_end,
            self.fte_end - other.fte_end,
            self.cost_month_12 - other.cost_month_12,
            self.cost_12_months - other.cost_12_months,
            self.capacity_12_months - other.capacity_12_months,
            self.one_off_total - other.one_off_total,
        )


def totals(points: Iterable[MonthPoint]) -> Totals:
    pts = list(points)
    last = pts[-1]
    return Totals(
        last.headcount,
        last.fte,
        last.cost - last.one_off,
        sum(p.cost for p in pts),
        sum(p.capacity for p in pts),
        sum(p.one_off for p in pts),
    )


@dataclass(frozen=True)
class ScenarioResult:
    start: tuple[DeptStart, ...]
    baseline: Run
    scenario: Run

    @property
    def baseline_totals(self) -> Totals:
        return totals(self.baseline.points)

    @property
    def scenario_totals(self) -> Totals:
        return totals(self.scenario.points)

    @property
    def deltas(self) -> Totals:
        return self.scenario_totals.minus(self.baseline_totals)


def simulate(start: Iterable[DeptStart], levers: Levers) -> ScenarioResult:
    departments = tuple(start)
    return ScenarioResult(departments, run(departments, Levers()), run(departments, levers))


def _r(x: float) -> float:
    return round(x, 2)


def _series(points: Iterable[MonthPoint], first_month: date) -> list[dict[str, Any]]:
    return [
        {
            "month": format_month(add_months(first_month, p.month - 1)),
            "headcount": _r(p.headcount),
            "fte": _r(p.fte),
            "cost": _r(p.cost),
            "capacity_hours": _r(p.capacity),
            "one_off_cost": _r(p.one_off),
        }
        for p in points
    ]


def _totals(t: Totals) -> dict[str, float]:
    return {
        "headcount_end": _r(t.headcount_end),
        "fte_end": _r(t.fte_end),
        "cost_month_12": _r(t.cost_month_12),
        "cost_12_months": _r(t.cost_12_months),
        "capacity_12_months": _r(t.capacity_12_months),
        "one_off_total": _r(t.one_off_total),
    }


def to_dict(result: ScenarioResult, first_month: date, hidden: Collection[int]) -> dict[str, Any]:
    """JSON-ready result. Departments in ``hidden`` (small-group rule) get no numbers."""
    base_ends, scen_ends = result.baseline.departments, result.scenario.departments
    departments = []
    for d in result.start:
        i = d.department_id
        suppressed = i in hidden
        departments.append(
            {
                "department_id": i,
                "name": d.name,
                "suppressed": suppressed,
                "start_headcount": None if suppressed else d.heads,
                "start_monthly_cost": None if suppressed else _r(d.monthly_cost),
                "turnover_pct": None if suppressed else _r(d.turnover_pct),
                "absenteeism_pct": None if suppressed else _r(d.absenteeism_pct),
                "baseline_end_headcount": None if suppressed else _r(base_ends[i].headcount),
                "scenario_end_headcount": None if suppressed else _r(scen_ends[i].headcount),
                "baseline_end_cost": None if suppressed else _r(base_ends[i].cost),
                "scenario_end_cost": None if suppressed else _r(scen_ends[i].cost),
            }
        )
    events = []
    for e in result.scenario.events:
        masked = e.department_id in hidden
        events.append(
            {
                "month": format_month(add_months(first_month, e.month - 1)),
                "kind": e.kind,
                "department_id": e.department_id,
                "detail": None if masked else e.detail,
            }
        )
    return {
        "first_month": format_month(first_month),
        "start": {
            "headcount": sum(d.heads for d in result.start),
            "fte": _r(sum(d.fte for d in result.start)),
            "monthly_cost": _r(sum(d.monthly_cost for d in result.start)),
        },
        "baseline": {
            "series": _series(result.baseline.points, first_month),
            "totals": _totals(result.baseline_totals),
        },
        "scenario": {
            "series": _series(result.scenario.points, first_month),
            "totals": _totals(result.scenario_totals),
        },
        "deltas": _totals(result.deltas),
        "departments": departments,
        "events": events,
        "warnings": list(result.scenario.warnings),
        "assumptions": list(ASSUMPTIONS),
    }


@dataclass(frozen=True)
class Comparison:
    """One column of a side-by-side comparison, read from a stored result."""

    id: int
    name: str
    as_of: date
    headcount_end: float
    headcount_delta: float
    cost_12_months: float
    cost_delta: float
    capacity_12_months: float
    capacity_delta: float
    series: list[dict[str, Any]] = field(default_factory=list)


def comparison_column(id_: int, name: str, as_of: date, result: Mapping[str, Any]) -> Comparison:
    scenario, deltas = result["scenario"]["totals"], result["deltas"]
    return Comparison(
        id_,
        name,
        as_of,
        scenario["headcount_end"],
        deltas["headcount_end"],
        scenario["cost_12_months"],
        deltas["cost_12_months"],
        scenario["capacity_12_months"],
        deltas["capacity_12_months"],
        list(result["scenario"]["series"]),
    )
