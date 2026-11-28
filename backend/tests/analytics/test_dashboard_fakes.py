"""The port fakes other Module 3 work packages build on: size, history, determinism, labels."""

from __future__ import annotations

import functools
from datetime import date

from app.container import Ports
from app.modules.analytics.domain import add_months
from tests.analytics.fakes import (
    DATA_LABEL,
    TINY_DEPARTMENT,
    TODAY,
    FakePorts,
    SyntheticWorkforce,
)


@functools.cache
def workforce() -> SyntheticWorkforce:
    return SyntheticWorkforce()


def test_company_has_at_least_240_people_and_24_months_of_history() -> None:
    wf = workforce()
    assert len(wf.employed_on(TODAY)) >= 240
    assert wf.start <= add_months(date(2026, 11, 1), -24)
    assert wf.data_label == DATA_LABEL == "synthetic"


def test_history_has_leavers_absence_recruiting_and_reviews() -> None:
    wf = workforce()
    voluntary = wf.leavers_between(wf.start, TODAY, voluntary_only=True)
    everyone = wf.leavers_between(wf.start, TODAY)
    assert len(voluntary) >= 50  # WP-3c needs at least 50 positives to train
    assert len(everyone) > len(voluntary)  # some involuntary exits too
    assert any(a.unplanned_days > 0 for a in wf.absences)
    assert any(a.planned_days > 0 for a in wf.absences)
    assert sum(1 for r in wf.requisitions if r.filled_on) > 50
    assert any(r.cancelled_on for r in wf.requisitions)
    assert any(r.filled_on is None and r.cancelled_on is None for r in wf.requisitions)
    assert len(wf.cycles) >= 4 and all(wf.ratings[c[0]] for c in wf.cycles)
    assert {g.completed for g in wf.goals} == {True, False}


def test_same_seed_gives_the_same_company() -> None:
    a, b = SyntheticWorkforce(), workforce()
    assert a.spells() == b.spells()
    assert a.cost_cells == b.cost_cells and a.absences == b.absences
    assert SyntheticWorkforce(seed=1).spells() != b.spells()


def test_tiny_department_stays_below_five() -> None:
    wf = workforce()
    d = wf.start
    while d <= TODAY:
        assert sum(1 for p in wf.employed_on(d) if p.department_id == TINY_DEPARTMENT) < 5
        d = add_months(d, 1)


def test_ports_filter_by_period_and_count_calls() -> None:
    fp = FakePorts(workforce())
    start, end = date(2026, 1, 1), date(2026, 3, 31)
    spells = fp.employment_history.spells(start=start, end=end)
    assert spells and all(
        s.hire_date <= end and (s.termination_date is None or s.termination_date >= start)
        for s in spells
    )
    assert all(start <= a.month <= end for a in fp.absence.monthly_absence(start=start, end=end))
    assert all(
        start <= c.month <= end for c in fp.payroll_aggregates.monthly_cost(start=start, end=end)
    )
    features = fp.payroll_aggregates.pay_features(as_of=end, employee_ids=[1, 2, 99999])
    assert set(features) == {1, 2} and features[1].compa_ratio > 0
    assert fp.recruiting_pipeline.requisitions(start=start, end=end)
    assert all(
        start <= g.due_on <= end for g in fp.performance_records.goal_outcomes(start=start, end=end)
    )
    assert fp.performance_facts.latest_rating(1) is not None
    assert fp.skills.profiles([1, 2]) and fp.skills.courses() and fp.skills.skills()
    role = fp.role_matcher.roles()[0]
    scores = fp.role_matcher.scores(role.key, [1, 2])
    assert all(0 <= s <= 100 for s in scores.values())
    assert fp.core_hr.reports_of(fp.wf.heads[TINY_DEPARTMENT]) == fp.wf.tree_of(
        fp.wf.heads[TINY_DEPARTMENT]
    )
    assert fp.total_calls()["spells"] == 1


def test_fake_ports_plug_into_the_container_ports() -> None:
    fp = FakePorts(workforce())
    ports = fp.ports(Ports())
    assert ports.employment_history(None) is fp.employment_history  # type: ignore[arg-type]
    assert ports.core_hr(None) is fp.core_hr  # type: ignore[arg-type]
