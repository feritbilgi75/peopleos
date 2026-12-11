"""Module 3 dashboard: the twelve indicator formulas (pure; MODULE3_PLAN.md section 3.1).

Every function takes plain DTO lists that are already limited to one scope (company,
department or reporting tree) and returns a ``MetricValue``: the value and ``n``, the
number of people (or requisitions, or offers) behind it. Suppression is applied later
by the service; these functions never hide anything.

``period_end`` is the last day of the month, or today for the current month.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.modules.analytics.domain import add_months, month_end, month_start, working_days
from app.modules.core_hr.ports import CostCellDTO, EmploymentSpellDTO, MonthlyAbsenceDTO
from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO, RequisitionDTO

Cycle = tuple[int, str, date, date]  # (id, name, start, end) as PerformanceFacts returns it
OUTPUT_PREFIX = "output_per_fte:"  # compute() key for output per FTE: prefix + measure key
OUTPUT_FORMULA = (
    "Work output that HR entered for the month, divided by the full-time equivalent on the "
    "last day of that month. A department's figure uses only the output entered for that "
    "department and that department's FTE. The company figure uses the company-wide entry "
    "over all FTE when there is one; otherwise it adds up the department entries and divides "
    "by the FTE of the departments that entered output."
)
LEAVER_TYPES = ("voluntary", "involuntary")


@dataclass(frozen=True)
class MetricValue:
    value: float | None
    n: int


@dataclass(frozen=True)
class MetricDef:
    key: str
    label: str
    unit: str  # people | fte | percent | days | count | currency | rating
    cost: bool  # pay-based: needs analytics:cost:read
    proxy: bool  # a productivity proxy, labelled as such on screen
    formula: str  # plain words, shown under the chart


METRICS: tuple[MetricDef, ...] = (
    MetricDef(
        "headcount",
        "Headcount",
        "people",
        False,
        False,
        "People employed on the last day of the month.",
    ),
    MetricDef(
        "fte",
        "Full-time equivalent",
        "fte",
        False,
        False,
        "Sum of FTE on the last day of the month. Full time counts 1.0, part time 0.5. "
        "A contractor counts 1.0, as in the HRIS and the organisation headcount.",
    ),
    MetricDef(
        "turnover_rate",
        "Turnover rate (12 months)",
        "percent",
        False,
        False,
        "Leavers in the last 12 months divided by the average headcount, times 100. "
        "The average is the mean of 13 month-end headcounts.",
    ),
    MetricDef(
        "voluntary_turnover_rate",
        "Voluntary turnover rate (12 months)",
        "percent",
        False,
        False,
        "Voluntary leavers in the last 12 months divided by the average headcount, times 100.",
    ),
    MetricDef(
        "absenteeism_rate",
        "Absenteeism rate",
        "percent",
        False,
        False,
        "Unplanned absence days divided by scheduled working days, times 100. Scheduled days "
        "are weekdays employed times FTE. Planned annual leave is not absence. Public "
        "holidays are not modelled.",
    ),
    MetricDef(
        "time_to_fill_days",
        "Time to fill",
        "days",
        False,
        False,
        "Median days from a requisition being opened to being filled, for requisitions "
        "filled in the month.",
    ),
    MetricDef(
        "offer_acceptance_rate",
        "Offer acceptance rate",
        "percent",
        False,
        False,
        "Offers accepted divided by offers made, times 100, for requisitions closed in the month.",
    ),
    MetricDef(
        "requisitions_open",
        "Open requisitions",
        "count",
        False,
        False,
        "Requisitions open on the last day of the month.",
    ),
    MetricDef(
        "labour_cost_month",
        "Labour cost per month",
        "currency",
        True,
        False,
        "Sum over employed people of annual base pay divided by 12, times one plus the bonus "
        "target. Computed inside Core HR; no individual pay leaves it.",
    ),
    MetricDef(
        "labour_cost_per_fte",
        "Labour cost per FTE",
        "currency",
        True,
        False,
        "Labour cost per month divided by full-time equivalent.",
    ),
    MetricDef(
        "goal_attainment_rate",
        "Goal attainment (indicator of effort and results)",
        "percent",
        False,
        True,
        "Goals completed divided by goals due in the month, times 100. It shows how much of "
        "the planned work got done, not how much output each person produced. For that see "
        "output per FTE.",
    ),
    MetricDef(
        "average_rating",
        "Average review rating (indicator of effort and results)",
        "rating",
        False,
        True,
        "Mean final review rating (1 to 5) in the latest closed review cycle. It is a manager's "
        "judgement of effort and results, not a count of output.",
    ),
)
METRIC_BY_KEY: dict[str, MetricDef] = {m.key: m for m in METRICS}


def _r(x: float, digits: int = 2) -> float:
    return round(x, digits)


def _active(s: EmploymentSpellDTO, d: date) -> bool:
    return s.hire_date <= d and (s.termination_date is None or s.termination_date > d)


# --- People ---------------------------------------------------------------------------------


def headcount(spells: Sequence[EmploymentSpellDTO], d: date) -> MetricValue:
    """People employed on ``d``: ``hire_date <= d`` and no termination on or before ``d``."""
    people = {s.employee_id for s in spells if _active(s, d)}
    return MetricValue(float(len(people)), len(people))


def fte(spells: Sequence[EmploymentSpellDTO], d: date) -> MetricValue:
    """Sum of FTE of people employed on ``d``. A contractor counts 1.0."""
    by_person: dict[int, Decimal] = {}
    for s in spells:
        if _active(s, d) and s.fte > 0:
            by_person[s.employee_id] = s.fte
    return MetricValue(_r(float(sum(by_person.values(), Decimal(0)))), len(by_person))


def leavers(
    spells: Sequence[EmploymentSpellDTO], start: date, end: date, *, voluntary_only: bool = False
) -> int:
    """Spells that ended by leaving the company in ``[start, end]``. A transfer between
    departments also ends a spell, but has no termination type, so it is not counted."""
    kinds = ("voluntary",) if voluntary_only else LEAVER_TYPES
    return sum(
        1
        for s in spells
        if s.termination_date is not None
        and start <= s.termination_date <= end
        and s.termination_type in kinds
    )


def turnover_rate(
    spells: Sequence[EmploymentSpellDTO],
    period_end: date,
    *,
    voluntary_only: bool = False,
    count: Callable[[date], int] | None = None,
) -> MetricValue:
    """Leavers in the 12 months up to ``period_end`` ÷ average headcount × 100.

    The average is the mean of 13 headcounts: the month ends of the 12 months before the
    period, plus ``period_end``. ``n`` is that average, rounded. ``count`` gives the
    headcount on a date (``Facts.headcount_on`` passes its memo); by default it is
    ``headcount(spells, d).n``.
    """
    month = month_start(period_end)
    points = [month_end(add_months(month, -i)) for i in range(12, 0, -1)] + [period_end]
    if count is None:
        average = statistics.fmean(headcount(spells, d).n for d in points)
    else:
        average = statistics.fmean(count(d) for d in points)
    if average == 0:
        return MetricValue(None, 0)
    left = leavers(spells, add_months(month, -11), period_end, voluntary_only=voluntary_only)
    return MetricValue(_r(left / average * 100), round(average))


def absenteeism_rate(
    spells: Sequence[EmploymentSpellDTO],
    absences: Sequence[MonthlyAbsenceDTO],
    period_end: date,
) -> MetricValue:
    """Unplanned absence days ÷ scheduled working days × 100 in the month of ``period_end``.

    Scheduled days per person = weekdays employed in ``[first of month, period_end]`` × FTE.
    Planned days (annual leave) are ignored. People with no scheduled days
    (not employed in the month) add nothing to either side.
    """
    start = month_start(period_end)
    scheduled: dict[int, float] = {}
    weekdays: dict[tuple[date, date], int] = {}  # most spells share (start, period_end)
    for s in spells:
        if s.fte <= 0:
            continue
        first = max(start, s.hire_date)
        last = period_end
        if s.termination_date is not None:
            last = min(last, s.termination_date - timedelta(days=1))
        count = weekdays.get((first, last))
        if count is None:
            count = weekdays[(first, last)] = working_days(first, last)
        days = count * float(s.fte)
        if days > 0:
            scheduled[s.employee_id] = scheduled.get(s.employee_id, 0.0) + days
    total = sum(scheduled.values())
    if total == 0:
        return MetricValue(None, 0)
    unplanned = sum(
        float(a.unplanned_days) for a in absences if a.month == start and a.employee_id in scheduled
    )
    return MetricValue(_r(unplanned / total * 100), len(scheduled))


# --- Recruiting -----------------------------------------------------------------------------


def time_to_fill_days(reqs: Sequence[RequisitionDTO], start: date, end: date) -> MetricValue:
    """Median of ``filled_on - opened_on`` in days, for requisitions filled in ``[start, end]``."""
    days = [
        (r.filled_on - r.opened_on).days
        for r in reqs
        if r.filled_on is not None and start <= r.filled_on <= end
    ]
    if not days:
        return MetricValue(None, 0)
    return MetricValue(_r(float(statistics.median(days)), 1), len(days))


def offer_acceptance_rate(reqs: Sequence[RequisitionDTO], start: date, end: date) -> MetricValue:
    """Offers accepted ÷ offers made × 100. The port has no offer dates, so offers count in
    the month their requisition closed (filled or cancelled). ``n`` is offers made."""
    made = accepted = 0
    for r in reqs:
        closed = r.filled_on or r.cancelled_on
        if closed is not None and start <= closed <= end:
            made += r.offers_made
            accepted += r.offers_accepted
    if made == 0:
        return MetricValue(None, 0)
    return MetricValue(_r(accepted / made * 100), made)


def requisitions_open(reqs: Sequence[RequisitionDTO], d: date) -> MetricValue:
    """Requisitions opened on or before ``d`` and not filled or cancelled by ``d``."""
    count = sum(
        1
        for r in reqs
        if r.opened_on <= d
        and (r.filled_on is None or r.filled_on > d)
        and (r.cancelled_on is None or r.cancelled_on > d)
    )
    return MetricValue(float(count), count)


# --- Cost -----------------------------------------------------------------------------------


def labour_cost_month(cells: Sequence[CostCellDTO], month: date) -> MetricValue:
    """Sum of Core HR's monthly cost cells for ``month``. ``n`` is the people behind them."""
    rows = [c for c in cells if c.month == month_start(month)]
    if not rows:
        return MetricValue(None, 0)
    total = sum((c.monthly_cost for c in rows), Decimal(0))
    return MetricValue(_r(float(total)), sum(c.headcount for c in rows))


def labour_cost_per_fte(cost: MetricValue, fte_value: MetricValue) -> MetricValue:
    if cost.value is None or not fte_value.value:
        return MetricValue(None, 0)
    return MetricValue(_r(cost.value / fte_value.value), min(cost.n, fte_value.n))


# --- Productivity proxies -------------------------------------------------------------------


def goal_attainment_rate(goals: Sequence[GoalOutcomeDTO], start: date, end: date) -> MetricValue:
    """Goals completed ÷ goals due in ``[start, end]`` × 100. ``n`` is the people with goals due."""
    due = [g for g in goals if start <= g.due_on <= end]
    if not due:
        return MetricValue(None, 0)
    done = sum(1 for g in due if g.completed)
    return MetricValue(_r(done / len(due) * 100), len({g.employee_id for g in due}))


def latest_closed_cycle(cycles: Sequence[Cycle], d: date) -> Cycle | None:
    closed = [c for c in cycles if c[3] <= d]
    return max(closed, key=lambda c: (c[3], c[0])) if closed else None


def average_rating(
    cycles: Sequence[Cycle], ratings: Mapping[int, Sequence[RatingDTO]], d: date
) -> MetricValue:
    """Mean final rating in the latest cycle that ended on or before ``d``."""
    cycle = latest_closed_cycle(cycles, d)
    if cycle is None:
        return MetricValue(None, 0)
    values = [r.overall for r in ratings.get(cycle[0], ())]
    if not values:
        return MetricValue(None, 0)
    return MetricValue(_r(statistics.fmean(values)), len(values))


# --- Output per FTE (real productivity: HR-entered output ÷ FTE) -----------------------------


@dataclass(frozen=True)
class OutputEntry:
    """One HR-entered output value. ``month`` is the first day; ``department_id`` None = company."""

    month: date
    department_id: int | None
    measure_key: str
    measure_name: str
    unit: str
    value: Decimal


def measure_key(name: str) -> str:
    """Trim, collapse inner spaces, fold case: ``Revenue`` and `` REVENUE`` are one measure."""
    return " ".join(name.split()).casefold()


def output_per_fte(
    entries: Sequence[OutputEntry],
    key: str,
    month: date,
    spells: Sequence[EmploymentSpellDTO],
    period_end: date,
) -> MetricValue:
    """Output of measure ``key`` in ``month`` ÷ FTE on ``period_end`` (2 decimals, half up).

    A company-wide entry (no department) is divided by all FTE in the scope. Otherwise the
    department entries are added up and divided by the FTE of exactly those departments, so a
    measure only one department reports is not diluted by everyone else. ``n`` is the people
    behind the FTE. Nothing entered, or no FTE: no value, nothing is made up.
    """
    rows = [e for e in entries if e.measure_key == key and e.month == month]
    if not rows:
        return MetricValue(None, 0)
    company = [e for e in rows if e.department_id is None]
    if company:
        total = company[0].value
        people = fte(spells, period_end)
        fte_sum = Decimal(str(people.value))
        n = people.n
    else:
        total = sum((e.value for e in rows), Decimal(0))
        fte_sum, n = Decimal(0), 0
        for department_id in sorted({e.department_id for e in rows if e.department_id is not None}):
            part = fte([s for s in spells if s.department_id == department_id], period_end)
            fte_sum += Decimal(str(part.value))
            n += part.n
    if fte_sum == 0:
        return MetricValue(None, 0)
    per_fte = (total / fte_sum).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return MetricValue(float(per_fte), n)


# --- Scoped facts and one entry point -------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """Everything the formulas read, for one scope. Built from one bulk call per port."""

    spells: tuple[EmploymentSpellDTO, ...] = ()
    absences: tuple[MonthlyAbsenceDTO, ...] = ()
    cost_cells: tuple[CostCellDTO, ...] = ()
    requisitions: tuple[RequisitionDTO, ...] = ()
    goals: tuple[GoalOutcomeDTO, ...] = ()
    cycles: tuple[Cycle, ...] = ()
    ratings: Mapping[int, tuple[RatingDTO, ...]] = field(default_factory=dict)
    outputs: tuple[OutputEntry, ...] = ()  # HR-entered output; the company scope holds all
    # Per-request memo of headcount(spells, d): spells never change, so the value cannot
    # go stale. Lives and dies with this Facts object (QA-PERF-008).
    _headcounts: dict[date, MetricValue] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def headcount_on(self, d: date) -> MetricValue:
        """``headcount(self.spells, d)``, computed once per date."""
        value = self._headcounts.get(d)
        if value is None:
            value = self._headcounts[d] = headcount(self.spells, d)
        return value

    def _people(self, people: frozenset[int], spells: tuple[EmploymentSpellDTO, ...]) -> Facts:
        return Facts(
            spells=spells,
            absences=tuple(a for a in self.absences if a.employee_id in people),
            cost_cells=self.cost_cells,
            requisitions=self.requisitions,
            goals=tuple(g for g in self.goals if g.employee_id in people),
            cycles=self.cycles,
            ratings={
                c: tuple(r for r in rs if r.employee_id in people) for c, rs in self.ratings.items()
            },
        )

    def for_department(self, department_id: int) -> Facts:
        spells = tuple(s for s in self.spells if s.department_id == department_id)
        f = self._people(frozenset(s.employee_id for s in spells), spells)
        return Facts(
            spells=f.spells,
            absences=f.absences,
            cost_cells=tuple(c for c in self.cost_cells if c.department_id == department_id),
            requisitions=tuple(r for r in self.requisitions if r.department_id == department_id),
            goals=f.goals,
            cycles=f.cycles,
            ratings=f.ratings,
            outputs=tuple(e for e in self.outputs if e.department_id == department_id),
        )

    def for_people(self, people: frozenset[int]) -> Facts:
        """A reporting tree. Requisitions are those of the tree's departments. Cost cells
        are per department, not per person, so a tree gets none."""
        spells = tuple(s for s in self.spells if s.employee_id in people)
        f = self._people(people, spells)
        departments = {s.department_id for s in spells}
        return Facts(
            spells=f.spells,
            absences=f.absences,
            cost_cells=(),
            requisitions=tuple(r for r in self.requisitions if r.department_id in departments),
            goals=f.goals,
            cycles=f.cycles,
            ratings=f.ratings,
        )


def compute(facts: Facts, key: str, period_end: date) -> MetricValue:
    """Value of indicator ``key`` for the month of ``period_end``."""
    start = month_start(period_end)
    if key == "headcount":
        return facts.headcount_on(period_end)
    if key == "fte":
        return fte(facts.spells, period_end)

    def count(d: date) -> int:
        return facts.headcount_on(d).n

    if key == "turnover_rate":
        return turnover_rate(facts.spells, period_end, count=count)
    if key == "voluntary_turnover_rate":
        return turnover_rate(facts.spells, period_end, voluntary_only=True, count=count)
    if key == "absenteeism_rate":
        return absenteeism_rate(facts.spells, facts.absences, period_end)
    if key == "time_to_fill_days":
        return time_to_fill_days(facts.requisitions, start, period_end)
    if key == "offer_acceptance_rate":
        return offer_acceptance_rate(facts.requisitions, start, period_end)
    if key == "requisitions_open":
        return requisitions_open(facts.requisitions, period_end)
    if key == "labour_cost_month":
        return labour_cost_month(facts.cost_cells, start)
    if key == "labour_cost_per_fte":
        return labour_cost_per_fte(
            labour_cost_month(facts.cost_cells, start), fte(facts.spells, period_end)
        )
    if key == "goal_attainment_rate":
        return goal_attainment_rate(facts.goals, start, period_end)
    if key == "average_rating":
        return average_rating(facts.cycles, facts.ratings, period_end)
    if key.startswith(OUTPUT_PREFIX):
        return output_per_fte(
            facts.outputs, key[len(OUTPUT_PREFIX) :], start, facts.spells, period_end
        )
    raise KeyError(key)
