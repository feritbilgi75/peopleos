"""Module 3 dashboard: application service (no FastAPI imports; MODULE3_PLAN.md section 3.1).

Reads Modules 1 and 2 through their ports only (ADR-012): one bulk call per source per
request, then in-memory grouping. Every value goes through two privacy gates:

1. Small groups: a value is shown only when the scope has at least ``k`` people on that
   date and the value itself rests on at least ``k`` people (or offers, or requisitions).
2. Complementary suppression: department cells are hidden together so that
   ``total - sum(visible cells)`` never describes fewer than ``k`` people. A single
   department asked for on its own gets the same answer as in the breakdown, so the
   subtraction cannot be done across several requests either.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.analytics.dashboard.metrics import (
    METRIC_BY_KEY,
    METRICS,
    OUTPUT_FORMULA,
    OUTPUT_PREFIX,
    Facts,
    MetricDef,
    MetricValue,
    compute,
    latest_closed_cycle,
    measure_key,
)
from app.modules.analytics.dashboard.repository import OutputRepository, SnapshotRepository
from app.modules.analytics.domain import (
    ANALYTICS_COST_VIEWED,
    ANALYTICS_OUTPUT_CORRECTED,
    ANALYTICS_OUTPUT_DELETED,
    ANALYTICS_OUTPUT_ENTERED,
    ANALYTICS_SNAPSHOT_CREATED,
    add_months,
    format_month,
    month_end,
    month_start,
    parse_month,
    suppress_cells,
)
from app.modules.analytics.models import PaOutputEntry
from app.modules.analytics.policy import (
    Scope,
    ScopeDenied,
    can_manage_output,
    can_read_cost,
    dashboard_scope,
    reporting_tree,
)
from app.modules.analytics.support import deny, record
from app.modules.core_hr.ports import (
    AbsenceRecords,
    CoreHRDirectory,
    EmploymentHistory,
    PayrollAggregates,
)
from app.modules.talent.ports import PerformanceFacts, PerformanceRecords, RecruitingPipeline
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal

if TYPE_CHECKING:
    from app.container import Ports

LOOKBACK_MONTHS = 24  # earliest month a caller may ask for: 24 months before the current one
TREND_MONTHS_MIN = 12
TREND_MONTHS_MAX = 24


class InvalidPeriod(AppError):
    status_code = 422
    code = "invalid_period"


class InvalidOutput(AppError):
    status_code = 422
    code = "invalid_output"


MEASURE_MAX = 60
UNIT_MAX = 24
NO_OUTPUT_MESSAGE = "No output data entered"
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Sources:
    """The ports the dashboard reads. Built per request from ``container.Ports``."""

    directory: CoreHRDirectory
    history: EmploymentHistory
    absence: AbsenceRecords
    payroll: PayrollAggregates
    recruiting: RecruitingPipeline
    goals: PerformanceRecords
    reviews: PerformanceFacts

    @classmethod
    def from_ports(cls, ports: Ports, db: Session) -> Sources:
        return cls(
            directory=ports.core_hr(db),
            history=ports.employment_history(db),
            absence=ports.absence(db),
            payroll=ports.payroll_aggregates(db),
            recruiting=ports.recruiting_pipeline(db),
            goals=ports.performance_records(db),
            reviews=ports.performance_facts(db),
        )


@dataclass(frozen=True)
class Shown:
    """One evaluated cell: the raw value and whether it may leave the service."""

    raw: MetricValue
    shown: bool

    @property
    def value(self) -> float | None:
        return self.raw.value if self.shown else None

    @property
    def n(self) -> int | None:
        return self.raw.n if self.shown else None


@dataclass(frozen=True)
class Point:
    month: date
    value: float | None
    suppressed: bool


@dataclass(frozen=True)
class IndicatorView:
    metric: MetricDef
    value: float | None
    n: int | None
    suppressed: bool
    previous_year: Point
    change: float | None
    trend: list[Point]


@dataclass(frozen=True)
class OutputPoint:
    """One month of output per FTE. ``no_data``: nothing entered (or no FTE), so no value."""

    month: date
    value: float | None
    suppressed: bool
    no_data: bool


@dataclass(frozen=True)
class OutputMeasureView:
    measure: str
    unit: str
    value: float | None
    n: int | None
    suppressed: bool
    no_data: bool
    previous_year: OutputPoint
    change: float | None
    trend: list[OutputPoint]


@dataclass(frozen=True)
class OutputSectionView:
    label: str
    formula: str
    has_data: bool
    message: str | None
    measures: list[OutputMeasureView]


@dataclass(frozen=True)
class IndicatorsView:
    month: date
    scope: Scope
    min_group_size: int
    indicators: list[IndicatorView]
    output: OutputSectionView | None = None  # None for a reporting tree: output is per department


@dataclass(frozen=True)
class OutputEntryView:
    id: int
    month: date
    department_id: int | None
    department_name: str | None
    measure: str
    unit: str
    value: float
    updated_at: datetime


@dataclass(frozen=True)
class Cell:
    department_id: int | None
    label: str
    value: float | None
    n: int | None
    suppressed: bool


@dataclass(frozen=True)
class OutputCell(Cell):
    """A breakdown cell of output per FTE. ``no_data``: nothing entered, which is not the same
    as hidden for a small group."""

    no_data: bool = False


@dataclass(frozen=True)
class BreakdownView:
    metric: MetricDef
    month: date
    min_group_size: int
    total: Cell
    cells: list[Cell]


@dataclass(frozen=True)
class SnapshotView:
    month: date
    rows: int
    created: bool


# --- Pure evaluation helpers ------------------------------------------------------------------


def evaluate(facts: Facts, key: str, period_end: date, k: int) -> Shown:
    """Gate 1: the scope and the value must each rest on at least ``k`` people."""
    raw = compute(facts, key, period_end)
    scope_n = facts.headcount_on(period_end).n
    ok = raw.value is not None and scope_n >= k and raw.n >= k
    return Shown(MetricValue(raw.value, min(raw.n, scope_n)), ok)


def evaluate_breakdown(
    total: Facts, groups: Mapping[int, Facts], key: str, period_end: date, k: int
) -> tuple[Shown, dict[int, Shown]]:
    """Gate 1 for every group, then gate 2 (complementary suppression) across groups."""
    total_cell = evaluate(total, key, period_end, k)
    cells = {gid: evaluate(f, key, period_end, k) for gid, f in groups.items()}
    hidden, total_ok = suppress_cells(
        {gid: c.raw.n if c.raw.value is not None else 0 for gid, c in cells.items()},
        k,
        total_shown=total_cell.shown,
    )
    return Shown(total_cell.raw, total_cell.shown and total_ok), {
        gid: Shown(c.raw, c.shown and gid not in hidden) for gid, c in cells.items()
    }


def snapshot_rows(
    company: Facts,
    departments: Sequence[int],
    month: date,
    k: int,
) -> list[tuple[int | None, str, float | None, int, bool]]:
    """Month-end rows for the company and each department, all twelve indicators."""
    groups = {d: company.for_department(d) for d in departments}
    end = month_end(month)
    rows: list[tuple[int | None, str, float | None, int, bool]] = []
    for m in METRICS:
        total, cells = evaluate_breakdown(company, groups, m.key, end, k)
        rows.append((None, m.key, total.value, total.raw.n, not total.shown))
        for d in departments:
            c = cells[d]
            rows.append((d, m.key, c.value, c.raw.n, not c.shown))
    return rows


def load_facts(src: Sources, start: date, end: date, ends: Sequence[date], *, cost: bool) -> Facts:
    """One bulk call per port for ``[start, end]``. Ratings only for the cycles the
    period ends in ``ends`` need."""
    cycles = [c for c in src.reviews.released_cycles() if c[3] <= end]
    needed = {c[0] for d in ends if (c := latest_closed_cycle(cycles, d)) is not None}
    return Facts(
        spells=tuple(src.history.spells(start=start, end=end)),
        absences=tuple(src.absence.monthly_absence(start=start, end=end)),
        cost_cells=tuple(src.payroll.monthly_cost(start=start, end=end)) if cost else (),
        requisitions=tuple(src.recruiting.requisitions(start=start, end=end)),
        goals=tuple(src.goals.goal_outcomes(start=start, end=end)),
        cycles=tuple(cycles),
        ratings={cid: tuple(src.reviews.ratings(cid)) for cid in sorted(needed)},
    )


def history_start(month: date, trend_months: int) -> date:
    """First day of data needed: the oldest trend point (or the point a year back),
    minus 12 more months for that point's turnover average."""
    oldest = add_months(month, -max(trend_months - 1, 12))
    return add_months(oldest, -12)


# --- Service ----------------------------------------------------------------------------------


class DashboardService:
    def __init__(
        self,
        db: Session,
        src: Sources,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        min_group_size: int,
    ) -> None:
        self._db = db
        self._src = src
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._k = min_group_size
        self._snapshots = SnapshotRepository(db)
        self._outputs = OutputRepository(db)

    # --- shared steps ---

    def _today(self) -> date:
        return self._clock.now().date()

    def _month(self, text: str | None) -> date:
        current = month_start(self._today())
        if text is None:
            return current
        try:
            month = parse_month(text)
        except ValueError as exc:
            raise InvalidPeriod("Month must look like YYYY-MM.") from exc
        if month > current:
            raise InvalidPeriod("Month is in the future.")
        first = add_months(current, -LOOKBACK_MONTHS)
        if month < first:
            raise InvalidPeriod(f"Month is before the first data month ({format_month(first)}).")
        return month

    def _period_end(self, month: date) -> date:
        return min(month_end(month), self._today())

    def _scope(self, p: Principal, department_id: int | None, target: str) -> Scope:
        try:
            return dashboard_scope(p.permissions, p.employee_id, department_id)
        except ScopeDenied as exc:
            raise deny(self._audit, self._meta, p, target, exc.reason) from exc

    def _department_names(self) -> dict[int, str]:
        return {d.id: d.name for d in self._src.directory.departments()}

    def _team(self, facts: Facts, root: int) -> frozenset[int]:
        """The manager's tree: from spells (so leavers count) plus Core HR's current reports."""
        edges = [(s.employee_id, s.manager_id) for s in facts.spells]
        return reporting_tree(edges, root) | self._src.directory.reports_of(root)

    # --- use cases ---

    def indicators(
        self,
        p: Principal,
        month_text: str | None,
        department_id: int | None,
        trend_months: int = TREND_MONTHS_MIN,
    ) -> IndicatorsView:
        scope = self._scope(p, department_id, "analytics:indicators")
        month = self._month(month_text)
        names = self._department_names()
        if scope.kind == "department" and scope.department_id not in names:
            raise NotFound("Department not found.")
        show_cost = can_read_cost(p.permissions)
        points = [add_months(month, -i) for i in range(trend_months - 1, -1, -1)]
        previous = add_months(month, -12)
        ends = [self._period_end(m) for m in [previous, *points]]
        facts = load_facts(
            self._src, history_start(month, trend_months), max(ends), ends, cost=show_cost
        )
        if scope.kind != "team":
            first = min(previous, points[0])
            rows = self._outputs.between(first, month)
            facts = replace(facts, outputs=tuple(self._outputs.to_entry(r) for r in rows))

        groups: dict[int, Facts] = {}
        if scope.kind == "department":
            groups = {d: facts.for_department(d) for d in names}
            scoped = groups[scope.department_id]  # type: ignore[index]
        elif scope.kind == "team":
            scoped = facts.for_people(self._team(facts, scope.root_employee_id))  # type: ignore[arg-type]
        else:
            scoped = facts

        def cell(key: str, m: date) -> Shown:
            end = self._period_end(m)
            if scope.kind == "department":
                _total, cells = evaluate_breakdown(facts, groups, key, end, self._k)
                return cells[scope.department_id]  # type: ignore[index]
            return evaluate(scoped, key, end, self._k)

        out: list[IndicatorView] = []
        for metric in METRICS:
            if metric.cost and not show_cost:
                continue  # left out, not zeroed
            trend = [cell(metric.key, m) for m in points]
            prev = cell(metric.key, previous)
            now = trend[-1]
            change = None
            if (
                now.shown
                and prev.shown
                and now.raw.value is not None
                and prev.raw.value is not None
            ):
                change = round(now.raw.value - prev.raw.value, 2)
            out.append(
                IndicatorView(
                    metric=metric,
                    value=now.value,
                    n=now.n,
                    suppressed=not now.shown,
                    previous_year=Point(previous, prev.value, not prev.shown),
                    change=change,
                    trend=[
                        Point(m, c.value, not c.shown) for m, c in zip(points, trend, strict=True)
                    ],
                )
            )
        if show_cost:
            record(
                self._audit,
                self._meta,
                p,
                ANALYTICS_COST_VIEWED,
                "analytics:indicators",
                {
                    "scope": scope.kind,
                    "department_id": scope.department_id,
                    "month": format_month(month),
                },
            )
        output = None
        if scope.kind != "team":
            output = self._output_section(scope, scoped, cell, points, previous)
        return IndicatorsView(month, scope, self._k, out, output)

    def _output_section(
        self,
        scope: Scope,
        scoped: Facts,
        cell: Callable[[str, date], Shown],
        points: Sequence[date],
        previous: date,
    ) -> OutputSectionView:
        """Output per FTE for every measure that has an entry in the window. Nothing entered
        gives ``has_data`` False and a message; no value is made up."""

        def point(c: Shown, m: date) -> OutputPoint:
            no_data = c.raw.value is None
            return OutputPoint(m, c.value, not c.shown and not no_data, no_data)

        names: dict[str, tuple[str, str]] = {}
        for e in sorted(scoped.outputs, key=lambda e: e.month):
            names[e.measure_key] = (e.measure_name, e.unit)
        measures: list[OutputMeasureView] = []
        for key, (name, unit) in sorted(names.items(), key=lambda kv: kv[1][0].casefold()):
            ckey = OUTPUT_PREFIX + key
            trend = [cell(ckey, m) for m in points]
            prev = cell(ckey, previous)
            now = trend[-1]
            change = None
            if (
                now.shown
                and prev.shown
                and now.raw.value is not None
                and prev.raw.value is not None
            ):
                change = round(now.raw.value - prev.raw.value, 2)
            measures.append(
                OutputMeasureView(
                    measure=name,
                    unit=unit,
                    value=now.value,
                    n=now.n,
                    suppressed=not now.shown and now.raw.value is not None,
                    no_data=now.raw.value is None,
                    previous_year=point(prev, previous),
                    change=change,
                    trend=[point(c, m) for c, m in zip(trend, points, strict=True)],
                )
            )
        message = None
        if not measures:
            message = NO_OUTPUT_MESSAGE + (
                " for this department" if scope.kind == "department" else ""
            )
        return OutputSectionView(
            "Output per FTE (month)", OUTPUT_FORMULA, bool(measures), message, measures
        )

    def breakdown(self, p: Principal, key: str, month_text: str | None) -> BreakdownView:
        target = f"analytics:indicator:{key}"
        scope = self._scope(p, None, target)
        metric = METRIC_BY_KEY.get(key)
        if metric is None:
            raise NotFound("Unknown indicator.")
        if metric.cost and not can_read_cost(p.permissions):
            raise deny(self._audit, self._meta, p, target, "missing_cost_permission")
        month = self._month(month_text)
        end = self._period_end(month)
        names = self._department_names()
        facts = load_facts(self._src, history_start(month, 1), end, [end], cost=metric.cost)
        if scope.kind == "team":
            total = facts.for_people(self._team(facts, scope.root_employee_id))  # type: ignore[arg-type]
            ids = sorted({s.department_id for s in total.spells})
            label = "Your reporting tree"
        else:
            total, ids, label = facts, sorted(names), "Company"
        groups = {d: total.for_department(d) for d in ids}
        total_cell, cells = evaluate_breakdown(total, groups, key, end, self._k)
        if metric.cost:
            record(
                self._audit,
                self._meta,
                p,
                ANALYTICS_COST_VIEWED,
                target,
                {"scope": f"{scope.kind}_breakdown", "month": format_month(month)},
            )
        return BreakdownView(
            metric=metric,
            month=month,
            min_group_size=self._k,
            total=Cell(None, label, total_cell.value, total_cell.n, not total_cell.shown),
            cells=[
                Cell(
                    d,
                    names.get(d, f"Department {d}"),
                    cells[d].value,
                    cells[d].n,
                    not cells[d].shown,
                )
                for d in ids
            ],
        )

    def create_snapshot(self, p: Principal, month_text: str) -> SnapshotView:
        month = self._month(month_text)
        if month >= month_start(self._today()):
            raise InvalidPeriod("Only a finished month can be frozen.")
        existing = self._snapshots.count(month)
        if existing:
            return SnapshotView(month, existing, created=False)
        end = month_end(month)
        facts = load_facts(self._src, history_start(month, 1), end, [end], cost=True)
        rows = snapshot_rows(facts, sorted(self._department_names()), month, self._k)
        try:
            added = self._snapshots.add_all(
                month, rows, created_at=self._clock.now(), created_by_user_id=p.user_id
            )
        except IntegrityError as exc:
            raise Conflict("This month is being frozen by another request.") from exc
        record(
            self._audit,
            self._meta,
            p,
            ANALYTICS_SNAPSHOT_CREATED,
            f"analytics:snapshot:{format_month(month)}",
            {"month": format_month(month), "rows": added},
        )
        return SnapshotView(month, added, created=True)

    # --- output per FTE: breakdown and HR entry ---

    def output_breakdown(self, p: Principal, measure: str, month_text: str | None) -> BreakdownView:
        """Output per FTE of one measure by department, with the same hiding rules."""
        key = measure_key(measure)
        target = f"analytics:output:{key}"
        scope = self._scope(p, None, target)
        if scope.kind != "company":
            raise deny(self._audit, self._meta, p, target, "output_needs_company_scope")
        known = self._outputs.of_measure(key)
        if not known:
            raise NotFound("Unknown measure.")
        month = self._month(month_text)
        end = self._period_end(month)
        names = self._department_names()
        facts = load_facts(self._src, history_start(month, 1), end, [end], cost=False)
        rows = self._outputs.between(month, month)
        facts = replace(facts, outputs=tuple(self._outputs.to_entry(r) for r in rows))
        groups = {d: facts.for_department(d) for d in sorted(names)}
        total_cell, cells = evaluate_breakdown(facts, groups, OUTPUT_PREFIX + key, end, self._k)
        metric = MetricDef(
            "output_per_fte",
            f"Output per FTE: {known[0].measure_name}",
            known[0].unit,
            False,
            False,
            OUTPUT_FORMULA,
        )
        return BreakdownView(
            metric=metric,
            month=month,
            min_group_size=self._k,
            total=self._output_cell(None, "Company", total_cell),
            cells=[self._output_cell(d, names[d], cells[d]) for d in sorted(names)],
        )

    @staticmethod
    def _output_cell(department_id: int | None, label: str, c: Shown) -> OutputCell:
        no_data = c.raw.value is None
        return OutputCell(
            department_id, label, c.value, c.n, not c.shown and not no_data, no_data=no_data
        )

    def _manage_output(self, p: Principal, target: str) -> None:
        if not can_manage_output(p.permissions):
            raise deny(self._audit, self._meta, p, target, "missing_output_permission")

    @staticmethod
    def _text(value: str, what: str, limit: int) -> str:
        text = " ".join(value.split())
        if not text or len(text) > limit:
            raise InvalidOutput(f"{what} must be 1 to {limit} characters.")
        return text

    @staticmethod
    def _view(row: PaOutputEntry, names: Mapping[int, str]) -> OutputEntryView:
        return OutputEntryView(
            id=row.id,
            month=row.month,
            department_id=row.department_id,
            department_name=None if row.department_id is None else names.get(row.department_id),
            measure=row.measure_name,
            unit=row.unit,
            value=float(row.value),
            updated_at=row.updated_at,
        )

    def list_outputs(self, p: Principal) -> list[OutputEntryView]:
        self._manage_output(p, "analytics:output")
        current = month_start(self._today())
        rows = self._outputs.between(add_months(current, -LOOKBACK_MONTHS), current)
        names = self._department_names()
        return [self._view(r, names) for r in rows]

    def create_output(
        self,
        p: Principal,
        month_text: str,
        department_id: int | None,
        measure: str,
        unit: str,
        value: Decimal,
    ) -> OutputEntryView:
        self._manage_output(p, "analytics:output")
        month = self._month(month_text)
        names = self._department_names()
        if department_id is not None and department_id not in names:
            raise NotFound("Department not found.")
        value = value.quantize(CENT, ROUND_HALF_UP)  # the API already refuses more than cents
        name = self._text(measure, "Measure", MEASURE_MAX)
        unit = self._text(unit, "Unit", UNIT_MAX)
        key = measure_key(name)
        known = self._outputs.of_measure(key)
        if known:
            if known[0].unit.casefold() != unit.casefold():
                raise Conflict(
                    f"{known[0].measure_name} is already recorded in {known[0].unit}. "
                    "Use the same unit, or a different measure name.",
                    code="unit_mismatch",
                )
            name, unit = known[0].measure_name, known[0].unit  # one spelling per measure
        if self._outputs.find(month, department_id, key) is not None:
            raise Conflict(
                "Output for this month, department and measure is already entered. "
                "Correct that entry instead.",
                code="output_exists",
            )
        now = self._clock.now()
        try:
            row = self._outputs.add(
                PaOutputEntry(
                    month=month,
                    department_id=department_id,
                    measure_key=key,
                    measure_name=name,
                    unit=unit,
                    value=value,
                    created_at=now,
                    created_by_user_id=p.user_id,
                    updated_at=now,
                    updated_by_user_id=p.user_id,
                )
            )
        except IntegrityError as exc:
            raise Conflict(
                "This output is being entered by another request.", code="output_exists"
            ) from exc
        record(
            self._audit,
            self._meta,
            p,
            ANALYTICS_OUTPUT_ENTERED,
            f"analytics:output:{row.id}",
            {
                "month": format_month(month),
                "department_id": department_id,
                "measure": name,
                "unit": unit,
                "value": str(row.value),
            },
        )
        return self._view(row, names)

    def update_output(self, p: Principal, entry_id: int, value: Decimal) -> OutputEntryView:
        """Correct the value of an entry. The month, department, measure and unit stay."""
        target = f"analytics:output:{entry_id}"
        self._manage_output(p, target)
        row = self._outputs.get(entry_id)
        if row is None:
            raise NotFound("Output entry not found.")
        old = row.value
        row.value = value.quantize(CENT, ROUND_HALF_UP)
        row.updated_at = self._clock.now()
        row.updated_by_user_id = p.user_id
        self._db.flush()
        record(
            self._audit,
            self._meta,
            p,
            ANALYTICS_OUTPUT_CORRECTED,
            target,
            {
                "month": format_month(row.month),
                "department_id": row.department_id,
                "measure": row.measure_name,
                "unit": row.unit,
                "old_value": str(old),
                "new_value": str(row.value),
            },
        )
        return self._view(row, self._department_names())

    def delete_output(self, p: Principal, entry_id: int) -> None:
        target = f"analytics:output:{entry_id}"
        self._manage_output(p, target)
        row = self._outputs.get(entry_id)
        if row is None:
            raise NotFound("Output entry not found.")
        details = {
            "month": format_month(row.month),
            "department_id": row.department_id,
            "measure": row.measure_name,
            "unit": row.unit,
            "value": str(row.value),
        }
        self._outputs.delete(row)
        record(self._audit, self._meta, p, ANALYTICS_OUTPUT_DELETED, target, details)
