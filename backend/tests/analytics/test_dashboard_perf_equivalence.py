"""QA-PERF-008: the faster dashboard path must give exactly the same answers as the old one.

The adapters behind ``GET /analytics/indicators`` (pay cost, absence, goal outcomes,
review ratings) and the per-scope headcount were rewritten for speed. This file keeps the
old implementations, copied verbatim, as the reference and checks that the new ones
return equal values on

1. the ``seed --history`` data (24 months of history), for wide and odd windows, for the
   metric evaluation of every indicator and month, and for the HTTP answers of several
   roles and scopes; and
2. hand-made edge cases: hires and leavers on the first and last day of a month, a
   mid-month hire, pay rows that tie on the effective date, compensation without pay
   rows, a person with no pay at all, unpaid leave and approved overtime in the pay month,
   absence across month ends and weekends, goal trees with dropped, nested, finished,
   unmeasurable and looping goals, an empty window.

Equality is ``==`` on the DTO lists (Decimal and float compared exactly, order included).
"""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models_registry import metadata
from app.modules.analytics.dashboard import metrics, service
from app.modules.analytics.dashboard.metrics import Facts, MetricValue
from app.modules.analytics.dashboard.service import Shown, Sources, history_start, load_facts
from app.modules.analytics.domain import add_months, month_end, month_start
from app.modules.core_hr.attendance import domain as rules
from app.modules.core_hr.attendance.adapters import PLANNED_KINDS, SqlAbsenceRecords
from app.modules.core_hr.attendance.models import HrAbsence, HrTimesheet
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.payroll import calc, domain
from app.modules.core_hr.payroll.adapters import (
    SqlPayrollAggregates,
    _months,
    _pool_small_cells,
)
from app.modules.core_hr.payroll.models import HrPayChange
from app.modules.core_hr.payroll.repository import PayrollRepository, latest_effective
from app.modules.core_hr.ports import CostCellDTO, MonthlyAbsenceDTO
from app.modules.talent.performance import goals as goal_rules
from app.modules.talent.performance.adapters import SqlPerformanceFacts, SqlPerformanceRecords
from app.modules.talent.performance.models import TaGoal, TaReview, TaReviewCycle
from app.modules.talent.performance.repository import PerformanceRepository, node_of
from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO
from app.platform.identity.permissions import Role
from app.seed import DEFAULT_DEMO_PASSWORD, DEMO_ACCOUNTS, seed_database
from tests.conftest import Ctx

# --- The old implementations (reference), copied verbatim -----------------------------------


class RefPayrollAggregates:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = PayrollRepository(db)

    def _pay_on(
        self, rows: list[HrPayChange], comp: HrCompensation | None, on: date
    ) -> tuple[Decimal, Decimal, str, date] | None:
        row = latest_effective(rows, on)
        if row is not None:
            return row.annual_base, row.bonus_target_pct, row.pay_grade, row.effective_from
        if comp is not None and not rows and comp.effective_from <= on:
            return comp.annual_base, comp.bonus_target_pct, comp.pay_grade, comp.effective_from
        return None

    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]:
        pay_rows = self._repo.all_pay_changes()
        comps = self._repo.compensations()
        employees = self._repo.all_employees()
        out: list[CostCellDTO] = []
        for period in _months(start, end):
            first = domain.period_start(period)
            cells: dict[int, dict[str, list[Decimal]]] = defaultdict(
                lambda: defaultdict(lambda: [Decimal(0), Decimal(0)])
            )
            for e in employees:
                if not domain.is_paid_in(e.hire_date, e.termination_date, period):
                    continue
                pay = self._pay_on(pay_rows.get(e.id, []), comps.get(e.id), first)
                if pay is None:
                    continue
                annual, pct, grade, _ = pay
                cell = cells[e.department_id][grade]
                cell[0] += 1
                cell[1] += annual / 12 * (1 + pct / 100)
            for dept in sorted(cells):
                for grade, (n, cost) in sorted(_pool_small_cells(cells[dept]).items()):
                    out.append(CostCellDTO(first, dept, grade, int(n), calc.money(cost)))
        return out


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


class RefAbsenceRecords:
    def __init__(self, db: Session) -> None:
        self._db = db

    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]:
        rows = self._db.execute(
            select(
                HrAbsence.employee_id, HrAbsence.kind, HrAbsence.start_date, HrAbsence.end_date
            ).where(HrAbsence.start_date <= end, HrAbsence.end_date >= start)
        ).all()
        planned: dict[tuple[int, date], int] = {}
        unplanned: dict[tuple[int, date], int] = {}
        for employee_id, kind, a_start, a_end in rows:
            target = planned if kind in PLANNED_KINDS else unplanned
            month = _month_start(max(a_start, start))
            last = min(a_end, end)
            while month <= last:
                first = max(a_start, start, month)
                final = min(a_end, end, _next_month(month) - timedelta(days=1))
                days = rules.working_days_between(first, final)
                if days:
                    target[(employee_id, month)] = target.get((employee_id, month), 0) + days
                month = _next_month(month)
        keys = sorted(set(planned) | set(unplanned))
        return [
            MonthlyAbsenceDTO(
                employee_id=e,
                month=m,
                planned_days=Decimal(planned.get((e, m), 0)),
                unplanned_days=Decimal(unplanned.get((e, m), 0)),
            )
            for e, m in keys
        ]


class RefPerformanceFacts:
    def __init__(self, db: Session) -> None:
        self._repo = PerformanceRepository(db)

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        return [(c.id, c.name, c.period_start, c.period_end) for c in self._repo.released_cycles()]

    def _progress(self, cycle_id: int) -> dict[int, float | None]:
        return goal_rules.person_progress_map(
            [node_of(g) for g in self._repo.cycle_goals(cycle_id)]
        )

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        progress = self._progress(cycle_id)
        return [
            RatingDTO(
                r.employee_id, r.cycle_id, int(r.final_overall or 0), progress.get(r.employee_id)
            )
            for r in self._repo.released_ratings(cycle_id=cycle_id)
        ]

    def latest_rating(self, employee_id: int) -> RatingDTO | None:
        mine = {r.cycle_id: r for r in self._repo.released_ratings(employee_id=employee_id)}
        for cycle in reversed(self._repo.released_cycles()):
            r = mine.get(cycle.id)
            if r is not None:
                progress = self._progress(cycle.id).get(employee_id)
                return RatingDTO(employee_id, cycle.id, int(r.final_overall or 0), progress)
        return None


class RefPerformanceRecords:
    def __init__(self, db: Session) -> None:
        self._repo = PerformanceRepository(db)

    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]:
        out: list[GoalOutcomeDTO] = []
        for g, due in self._repo.goals_due_between(start, end):
            if g.owner_employee_id is None:
                continue
            node = node_of(g)
            progress = goal_rules.rollup([node])[node.id]
            out.append(
                GoalOutcomeDTO(g.owner_employee_id, due, goal_rules.is_complete(node, progress))
            )
        return out


def ref_evaluate(facts: Facts, key: str, period_end: date, k: int) -> Shown:
    """The old ``service.evaluate``: every headcount scans all spells again."""
    if key == "headcount":
        raw = metrics.headcount(facts.spells, period_end)
    elif key == "turnover_rate":
        raw = metrics.turnover_rate(facts.spells, period_end)
    elif key == "voluntary_turnover_rate":
        raw = metrics.turnover_rate(facts.spells, period_end, voluntary_only=True)
    else:
        raw = metrics.compute(facts, key, period_end)
    scope_n = metrics.headcount(facts.spells, period_end).n
    ok = raw.value is not None and scope_n >= k and raw.n >= k
    return Shown(MetricValue(raw.value, min(raw.n, scope_n)), ok)


# --- Comparison helpers ---------------------------------------------------------------------


def _windows(today: date) -> list[tuple[date, date]]:
    m = month_start(today)
    return [
        (history_start(m, 24), today),  # the widest window the dashboard asks for
        (history_start(m, 12), today),  # the default request
        (add_months(m, -7).replace(day=15), add_months(m, -1).replace(day=10)),  # mid-month
        (add_months(m, -1), month_end(add_months(m, -1))),  # one whole month
        (add_months(m, -3), add_months(m, -3)),  # one day, the first of a month
        (month_end(add_months(m, -2)), month_end(add_months(m, -2))),  # one day, a month end
        (today + timedelta(days=400), today + timedelta(days=430)),  # empty window
    ]


def assert_adapters_match(db: Session, today: date) -> dict[str, int]:
    """New adapter output == reference output, for every window. Returns sizes seen."""
    sizes: dict[str, int] = defaultdict(int)
    new_pay, ref_pay = SqlPayrollAggregates(db), RefPayrollAggregates(db)
    new_abs, ref_abs = SqlAbsenceRecords(db), RefAbsenceRecords(db)
    new_goals, ref_goals = SqlPerformanceRecords(db), RefPerformanceRecords(db)
    for start, end in _windows(today):
        new = new_pay.monthly_cost(start=start, end=end)
        assert new == ref_pay.monthly_cost(start=start, end=end), (start, end)
        sizes["cost_cells"] += len(new)
        new_a = new_abs.monthly_absence(start=start, end=end)
        assert new_a == ref_abs.monthly_absence(start=start, end=end), (start, end)
        sizes["absence_rows"] += len(new_a)
        new_g = new_goals.goal_outcomes(start=start, end=end)
        assert new_g == ref_goals.goal_outcomes(start=start, end=end), (start, end)
        sizes["goal_outcomes"] += len(new_g)
    new_rev, ref_rev = SqlPerformanceFacts(db), RefPerformanceFacts(db)
    cycles = ref_rev.released_cycles()
    assert new_rev.released_cycles() == cycles
    for cycle_id, *_ in cycles:
        new_r = new_rev.ratings(cycle_id)
        assert new_r == ref_rev.ratings(cycle_id), cycle_id
        sizes["ratings"] += len(new_r)
        sizes["ratings_with_progress"] += sum(r.goal_progress_pct is not None for r in new_r)
    people = sorted(db.execute(select(HrEmployee.id)).scalars())
    for emp in people[:: max(1, len(people) // 25)]:
        assert new_rev.latest_rating(emp) == ref_rev.latest_rating(emp), emp
    return sizes


def assert_evaluation_matches(db: Session, ports: Any, today: date) -> int:
    """Every indicator, every month end of 25 months, company + each department + a tree."""
    src = Sources.from_ports(ports, db)
    month = month_start(today)
    ends = [min(month_end(add_months(month, -i)), today) for i in range(24, -1, -1)]
    facts = load_facts(src, history_start(month, 24), max(ends), ends, cost=True)
    departments = sorted({s.department_id for s in facts.spells})
    manager_counts: dict[int, int] = defaultdict(int)
    for s in facts.spells:
        if s.manager_id is not None:
            manager_counts[s.manager_id] += 1
    tree = frozenset(
        s.employee_id
        for s in facts.spells
        if s.manager_id == max(manager_counts, key=lambda m: (manager_counts[m], m))
    )
    scopes = [facts, facts.for_people(tree), *(facts.for_department(d) for d in departments)]
    checked = 0
    for scoped in scopes:
        for m in metrics.METRICS:
            for d in ends:
                for k in (1, 5):
                    assert service.evaluate(scoped, m.key, d, k) == ref_evaluate(
                        scoped, m.key, d, k
                    ), (m.key, d, k)
                    checked += 1
    return checked


def _reference_ports(monkeypatch: pytest.MonkeyPatch, ports: Any) -> None:
    monkeypatch.setattr(ports, "payroll_aggregates", RefPayrollAggregates)
    monkeypatch.setattr(ports, "absence", RefAbsenceRecords)
    monkeypatch.setattr(ports, "performance_facts", RefPerformanceFacts)
    monkeypatch.setattr(ports, "performance_records", RefPerformanceRecords)
    monkeypatch.setattr(service, "evaluate", ref_evaluate)


def _answers(clients: dict[str, TestClient], dept: int, month: str) -> dict[str, Any]:
    calls = {
        "admin": ("admin", "/api/v1/analytics/indicators", {}),
        "admin_24": ("admin", "/api/v1/analytics/indicators", {"trend_months": 24}),
        "admin_month": ("admin", "/api/v1/analytics/indicators", {"month": month}),
        "admin_dept": ("admin", "/api/v1/analytics/indicators", {"department_id": dept}),
        "manager": ("manager", "/api/v1/analytics/indicators", {}),
        "specialist": ("specialist", "/api/v1/analytics/indicators", {}),
    }
    for key in ("headcount", "labour_cost_month", "absenteeism_rate", "average_rating"):
        calls[f"breakdown_{key}"] = ("admin", f"/api/v1/analytics/indicators/{key}/breakdown", {})
        calls[f"manager_breakdown_{key}"] = (
            "manager",
            f"/api/v1/analytics/indicators/{key}/breakdown",
            {},
        )
    out: dict[str, Any] = {}
    for name, (who, path, params) in calls.items():
        r = clients[who].get(path, params=params)
        body = r.json()
        if isinstance(body.get("error"), dict):
            body["error"].pop("request_id", None)  # differs per request by design
        out[name] = (r.status_code, body)
    return out


def assert_http_matches(
    monkeypatch: pytest.MonkeyPatch,
    clients: dict[str, TestClient],
    ports: Any,
    dept: int,
    month: str,
) -> dict[str, Any]:
    new = _answers(clients, dept, month)
    with monkeypatch.context() as m:
        _reference_ports(m, ports)
        old = _answers(clients, dept, month)
    assert new.keys() == old.keys()
    for name in new:
        assert new[name] == old[name], name
    return new


# --- 1. The seed --history data -------------------------------------------------------------


@pytest.fixture
def history_app() -> Iterator[Any]:
    url = os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    app = create_app(
        Settings(environment="test", database_url=url, scrypt_n=2**10, log_level="WARNING")
    )
    engine = app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    seed_database(app.state.container.session_factory, employees=120, history=True)
    yield app
    metadata.drop_all(engine)
    engine.dispose()


def _clients(app: Any) -> dict[str, TestClient]:
    email = {d.role: d.email for d in DEMO_ACCOUNTS}
    out: dict[str, TestClient] = {}
    for name, role in (
        ("admin", Role.HR_ADMIN),
        ("manager", Role.MANAGER),
        ("specialist", Role.HR_SPECIALIST),
    ):
        c = TestClient(app)
        r = c.post(
            "/api/v1/auth/login", json={"email": email[role], "password": DEFAULT_DEMO_PASSWORD}
        )
        assert r.status_code == 200, r.text
        out[name] = c
    return out


def test_history_seed_gives_the_same_answers(
    history_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = history_app.state.container
    today = container.clock.now().date()
    with container.session_factory() as db:
        sizes = assert_adapters_match(db, today)
        checked = assert_evaluation_matches(db, container.ports, today)
        depts = sorted(
            {
                s.department_id
                for s in container.ports.employment_history(db).spells(start=today, end=today)
            }
        )
    # The comparison must have looked at real data, not at empty lists.
    assert sizes["cost_cells"] > 100 and sizes["absence_rows"] > 100
    assert sizes["goal_outcomes"] > 100 and sizes["ratings_with_progress"] > 50
    assert checked > 1000
    month = add_months(month_start(today), -5).strftime("%Y-%m")
    answers = assert_http_matches(
        monkeypatch, _clients(history_app), container.ports, depts[0], month
    )
    status, body = answers["admin"]
    assert status == 200
    shown = [i for i in body["indicators"] if i["value"] is not None]
    assert len(shown) >= 6, "the comparison covers indicators that carry values"


# --- 2. Edge cases on the 40-person test company --------------------------------------------


def _edge_data(db: Session, today: date) -> None:
    now = datetime(today.year, today.month, today.day, tzinfo=UTC)
    m = month_start(today)
    ids = list(db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars())
    e = ids[-12:]  # leave the demo accounts (lowest ids) alone

    def emp(i: int, **values: Any) -> None:
        db.execute(update(HrEmployee).where(HrEmployee.id == e[i]).values(**values))

    # Hires and leavers on month boundaries.
    emp(0, hire_date=add_months(m, -9), termination_date=add_months(m, -2))  # leaves on a 1st
    emp(1, hire_date=month_end(add_months(m, -8)), termination_date=month_end(add_months(m, -3)))
    emp(
        2,
        hire_date=add_months(m, -6).replace(day=15),
        termination_date=add_months(m, -4).replace(day=16),
    )
    emp(3, hire_date=add_months(m, -4).replace(day=2))  # hired on the 2nd, never left
    emp(4, hire_date=add_months(m, -1).replace(day=1))  # hired on the 1st of last month

    # Pay: compensation only (effective mid-month), no pay at all, ties on one date.
    db.execute(delete(HrPayChange).where(HrPayChange.employee_id.in_([e[5], e[6]])))
    db.execute(
        update(HrCompensation)
        .where(HrCompensation.employee_id == e[5])
        .values(effective_from=add_months(m, -5).replace(day=20), bonus_target_pct=Decimal("7.5"))
    )
    db.execute(delete(HrCompensation).where(HrCompensation.employee_id == e[6]))

    def pay(i: int, eff: date, base: str, grade: str, pct: str) -> None:
        db.add(
            HrPayChange(
                employee_id=e[i],
                effective_from=eff,
                annual_base=Decimal(base),
                pay_grade=grade,
                bonus_target_pct=Decimal(pct),
                reason="edge case",
                recorded_at=now,
            )
        )

    pay(7, add_months(m, -3), "1000001.01", "E3", "12.5")  # on the 1st
    pay(7, add_months(m, -3), "1000003.03", "E4", "10")  # same date, later id wins
    pay(7, add_months(m, -2).replace(day=17), "999999.99", "E2", "0")  # mid-month
    pay(8, add_months(m, 1), "555555.55", "E1", "3")  # effective in the future
    db.flush()

    # Absence across month ends and weekends, planned and unplanned, unpaid leave.
    def absent(i: int, kind: str, a: date, b: date) -> None:
        db.add(
            HrAbsence(
                employee_id=e[i],
                kind=kind,
                start_date=a,
                end_date=b,
                days=Decimal(max(1, rules.working_days_between(a, b))),
                recorded_at=now,
            )
        )

    absent(
        9,
        "sick",
        month_end(add_months(m, -3)) - timedelta(days=3),
        add_months(m, -2) + timedelta(days=4),
    )
    absent(9, "unpaid", add_months(m, -6).replace(day=10), add_months(m, -4).replace(day=5))
    absent(10, "leave", add_months(m, -2), month_end(add_months(m, -2)))
    absent(10, "unexcused", add_months(m, -1).replace(day=6), add_months(m, -1).replace(day=6))
    absent(
        11,
        "sick",
        history_start(m, 24) - timedelta(days=20),
        history_start(m, 24) + timedelta(days=3),
    )
    absent(7, "unpaid", add_months(m, -2).replace(day=3), add_months(m, -2).replace(day=12))
    # Approved overtime in a pay month: it must not change the cost cells.
    db.add(
        HrTimesheet(
            employee_id=e[7],
            iso_year=2020,
            iso_week=5,
            status="approved",
            total_minutes=3000,
            overtime_minutes=600,
        )
    )

    # A released cycle with an awkward goal tree.
    cycle = TaReviewCycle(
        name="Edge cycle",
        period_start=add_months(m, -6),
        period_end=month_end(add_months(m, -1)),
        status="released",
        self_due=add_months(m, -1),
        manager_due=add_months(m, -1),
        created_at=now,
    )
    db.add(cycle)
    db.flush()

    def goal(
        owner: int | None,
        kind: str,
        parent: TaGoal | None = None,
        *,
        weight: float = 1.0,
        status: str = "active",
        b: float | None = 0.0,
        t: float | None = 10.0,
        c: float | None = None,
        due: date | None = None,
        owner_kind: str = "person",
    ) -> TaGoal:
        g = TaGoal(
            cycle_id=cycle.id,
            owner_kind=owner_kind,
            owner_employee_id=owner,
            parent_goal_id=parent.id if parent else None,
            kind=kind,
            title="g",
            baseline=b if kind != "objective" else None,
            target=t if kind != "objective" else None,
            current=c,
            weight=weight,
            status=status,
            due_on=due,
            created_at=now,
            updated_at=now,
        )
        db.add(g)
        db.flush()
        return g

    team = goal(None, "objective", owner_kind="department")
    o1 = goal(e[0], "objective")
    goal(e[0], "key_result", o1, weight=2.0, c=7.0, due=add_months(m, -2).replace(day=14))
    goal(e[0], "key_result", o1, status="dropped", c=10.0)
    o2 = goal(e[0], "objective", o1, weight=0.5)  # nested objective of the same person
    goal(e[0], "kpi", o2, b=100.0, t=50.0, c=40.0)  # target below baseline, over-achieved
    goal(e[1], "key_result", team, c=3.3, due=month_end(add_months(m, -3)))  # under a team goal
    goal(e[1], "kpi", None, b=5.0, t=5.0, c=9.0)  # baseline equals target: unmeasurable
    goal(e[2], "kpi", None, c=None, status="done", due=add_months(m, -4))  # done, no value
    goal(e[3], "objective")  # an empty objective
    goal(e[3], "kpi", None, status="dropped", c=8.0)  # a dropped top goal counts for nothing
    goal(e[4], "kpi", o1, c=10.0)  # a person goal under someone else's objective
    a = goal(e[5], "objective")
    b_ = goal(e[5], "objective", a, weight=3.0)
    goal(e[5], "kpi", b_, c=2.5)
    db.execute(update(TaGoal).where(TaGoal.id == a.id).values(parent_goal_id=b_.id))  # a loop
    for i, final in ((0, 4), (1, 2), (2, 5), (3, 3), (4, 1), (5, None), (6, 3)):
        db.add(
            TaReview(
                cycle_id=cycle.id,
                employee_id=e[i],
                kind="manager",
                ratings={},
                status="submitted",
                final_overall=final,
            )
        )
    db.add(
        TaReview(
            cycle_id=cycle.id,
            employee_id=e[7],
            kind="self",
            ratings={},
            status="submitted",
            final_overall=4,
        )
    )


def test_edge_cases_give_the_same_answers(ctx: Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    container = ctx.client.app.state.container
    today = ctx.clock.now().date()
    with ctx.db() as db, db.begin():
        _edge_data(db, today)
    with ctx.db() as db:
        sizes = assert_adapters_match(db, today)
        checked = assert_evaluation_matches(db, container.ports, today)
        dept = db.execute(select(HrEmployee.department_id).limit(1)).scalar_one()
    assert sizes["cost_cells"] > 0 and sizes["absence_rows"] > 0 and sizes["ratings"] > 0
    assert checked > 0
    clients = {
        "admin": ctx.as_role("hr_admin"),
        "manager": ctx.as_role("manager"),
        "specialist": ctx.as_role("hr_specialist"),
    }
    month = add_months(month_start(today), -2).strftime("%Y-%m")
    assert_http_matches(monkeypatch, clients, container.ports, dept, month)


def test_person_progress_of_the_edge_tree_is_not_empty(ctx: Ctx) -> None:
    """Guard: the edge tree really produces progress values (so equality is not 0 == 0)."""
    today = ctx.clock.now().date()
    with ctx.db() as db, db.begin():
        _edge_data(db, today)
    with ctx.db() as db:
        cycle_id = db.execute(
            select(TaReviewCycle.id).where(TaReviewCycle.name == "Edge cycle")
        ).scalar_one()
        ratings = SqlPerformanceFacts(db).ratings(cycle_id)
    progress = [r.goal_progress_pct for r in ratings]
    assert any(p is not None for p in progress) and any(p is None for p in progress)
