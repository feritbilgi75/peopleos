"""Compute time of forecasts and scenarios on a 5,000-person synthetic company.

Skipped unless ``PEOPLEOS_PERF=1``, because building the company takes a few seconds. The
budget is deliberately loose (it guards against a slide into quadratic work, not against
a slow laptop). Measured values are written in the WP-3b report.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable

import pytest

from app.modules.analytics.planning import scenario as sc
from app.modules.analytics.planning.service import ForecastParams, PlanningEngine, PlanningSources
from tests.analytics import fakes

pytestmark = pytest.mark.skipif(
    os.environ.get("PEOPLEOS_PERF") != "1", reason="set PEOPLEOS_PERF=1 to run timing checks"
)

SCALE = 22.4  # the default 8 departments (about 245 people) grow to about 5,000
BUDGET_MS = 1500.0


def _p95(fn: Callable[[], object], runs: int = 10) -> float:
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return samples[max(0, round(0.95 * len(samples)) - 1)]


def test_planning_time_on_5000_employees(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        fakes,
        "DEPARTMENTS",
        tuple((i, n, c, max(5, round(s * SCALE))) for i, n, c, s in fakes.DEPARTMENTS),
    )
    wf = fakes.SyntheticWorkforce()
    assert sum(1 for p in wf.people.values() if p.employed_on(fakes.TODAY)) > 4900
    ports = fakes.FakePorts(wf)
    src = PlanningSources(
        ports.core_hr, ports.employment_history, ports.absence, ports.payroll_aggregates
    )
    engine = PlanningEngine(src, None, 5, fakes.TODAY)

    def forecast(target: str, department: int | None) -> Callable[[], object]:
        params = ForecastParams(target, department, 12, "auto", 8.0, 5.0, 3)
        return lambda: engine.forecast(params, cost_allowed=True)

    levers = sc.Levers(
        hiring=tuple(sc.HirePlan(1 + i % 7, 1 + i % 12, 5, 700_000.0) for i in range(50)),
        restructuring=(sc.Restructuring(2, 3, 10, 4, 3),),
        raises=(sc.Raise(5.0, "all", None, 6), sc.Raise(3.0, "pay_grade", "G3", 2)),
    )
    timings = {
        "company headcount": _p95(forecast("headcount", None)),
        "company labour cost": _p95(forecast("labour_cost", None)),
        "department labour cost": _p95(forecast("labour_cost", 1)),
        "scenario with all levers": _p95(lambda: engine.scenario(levers)),
    }
    print({k: round(v) for k, v in timings.items()})
    assert all(v < BUDGET_MS for v in timings.values()), timings
