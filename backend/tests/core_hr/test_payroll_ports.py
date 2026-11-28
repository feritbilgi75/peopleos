"""Payroll ports for other modules: totals and aggregates only, small groups never alone."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal as D

from sqlalchemy import select

from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.adapters import (
    GRADE_MIDPOINTS,
    MIN_GROUP_SIZE,
    POOLED_GRADE,
    SqlPayrollAggregates,
    SqlPayrollTotals,
    _pool_small_cells,
)
from app.modules.core_hr.payroll.models import HrPayChange, HrPayrollRun, HrPayslip
from tests.conftest import Ctx


def test_department_totals_match_payslips_and_hide_small_departments(ctx: Ctx) -> None:
    with ctx.db() as db:
        run = db.execute(select(HrPayrollRun).where(HrPayrollRun.period == "2026-10")).scalar_one()
        slips = db.execute(select(HrPayslip).where(HrPayslip.run_id == run.id)).scalars().all()
        totals = SqlPayrollTotals(db).department_totals("2026-10")
    by_dept: dict[int, list[HrPayslip]] = defaultdict(list)
    for s in slips:
        by_dept[s.department_id].append(s)
    big = {d for d, rows in by_dept.items() if len(rows) >= MIN_GROUP_SIZE}
    small = set(by_dept) - big
    assert small, "the 40-person test seed should have a department under k"
    assert {t.department_id for t in totals} == big
    for t in totals:
        rows = by_dept[t.department_id]
        assert t.headcount == len(rows)
        assert t.total_gross == sum(s.gross for s in rows)
        assert t.total_net == sum(s.net for s in rows)
        assert t.total_employer_cost == sum(s.employer_cost for s in rows)


def test_department_totals_empty_without_approved_run(ctx: Ctx) -> None:
    with ctx.db() as db:
        assert SqlPayrollTotals(db).department_totals("2026-11") == []


def test_pool_small_cells() -> None:
    cells = {"E1": [D(6), D(600)], "E2": [D(2), D(200)], "E5": [D(1), D(500)]}
    # E2 and E5 pool to 3, still under k, so the next smallest cell (E1) joins.
    assert _pool_small_cells(cells) == {POOLED_GRADE: [D(9), D(1300)]}
    cells = {"E1": [D(6), D(600)], "E3": [D(7), D(700)], "E5": [D(1), D(500)]}
    assert _pool_small_cells(cells) == {"E3": [D(7), D(700)], POOLED_GRADE: [D(7), D(1100)]}
    assert _pool_small_cells({"E1": [D(3), D(1)]}) == {}  # whole department under k
    assert _pool_small_cells({"E1": [D(5), D(1)]}) == {"E1": [D(5), D(1)]}


def test_monthly_cost_cells_respect_k_and_keep_totals(ctx: Ctx) -> None:
    with ctx.db() as db:
        cells = SqlPayrollAggregates(db).monthly_cost(
            start=date(2026, 10, 1), end=date(2026, 11, 30)
        )
        employees = db.execute(select(HrEmployee)).scalars().all()
        pay = db.execute(select(HrPayChange).order_by(HrPayChange.effective_from)).scalars().all()
    assert {c.month for c in cells} == {date(2026, 10, 1), date(2026, 11, 1)}
    assert all(c.headcount >= MIN_GROUP_SIZE for c in cells)
    # Manual cost of the departments that are shown, for October.
    current: dict[int, HrPayChange] = {}
    for row in pay:
        if row.effective_from <= date(2026, 10, 1):
            current[row.employee_id] = row
    shown = {c.department_id for c in cells if c.month == date(2026, 10, 1)}
    expected = sum(
        (
            current[e.id].annual_base / 12 * (1 + current[e.id].bonus_target_pct / 100)
            for e in employees
            if e.department_id in shown
        ),
        D(0),
    )
    got = sum(c.monthly_cost for c in cells if c.month == date(2026, 10, 1))
    assert abs(got - expected) <= D("0.01") * len(cells)


def test_pay_features_are_ratios_only(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    with ctx.db() as db:
        rows = (
            db.execute(
                select(HrPayChange)
                .where(HrPayChange.employee_id == ayla)
                .order_by(HrPayChange.effective_from)
            )
            .scalars()
            .all()
        )
        feats = SqlPayrollAggregates(db).pay_features(
            as_of=date(2026, 11, 24), employee_ids=[ayla, 999999]
        )
    latest = rows[-1]
    assert set(feats) == {ayla}  # unknown ids are skipped
    f = feats[ayla]
    assert f.compa_ratio == round(float(latest.annual_base / GRADE_MIDPOINTS[latest.pay_grade]), 4)
    assert f.months_since_pay_change == 10  # 1 Jan to 24 Nov 2026
    assert not hasattr(f, "annual_base")
    assert domain.period_of(latest.effective_from) == "2026-01"
