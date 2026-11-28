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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.analytics.dashboard.metrics import (
    METRIC_BY_KEY,
    METRICS,
    Facts,
    MetricDef,
    MetricValue,
    compute,
    headcount,
    latest_closed_cycle,
)
from app.modules.analytics.dashboard.repository import SnapshotRepository
from app.modules.analytics.domain import (
    ANALYTICS_COST_VIEWED,
    ANALYTICS_SNAPSHOT_CREATED,
    add_months,
    format_month,
    month_end,
    month_start,
    parse_month,
    suppress_cells,
)
from app.modules.analytics.policy import (
    Scope,
    ScopeDenied,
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
class IndicatorsView:
    month: date
    scope: Scope
    min_group_size: int
    indicators: list[IndicatorView]


@dataclass(frozen=True)
class Cell:
    department_id: int | None
    label: str
    value: float | None
    n: int | None
    suppressed: bool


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
    scope_n = headcount(facts.spells, period_end).n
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
        return IndicatorsView(month, scope, self._k, out)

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
