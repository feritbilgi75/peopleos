"""Pure goal rules (Module 2, slice 2.2.3): progress formula, roll-up, tree rules."""

from __future__ import annotations

import pytest

from app.modules.talent.performance import goals as g


def node(
    id: int,
    kind: str = "key_result",
    parent: int | None = None,
    *,
    baseline: float | None = 0,
    target: float | None = 100,
    current: float | None = 0,
    weight: float = 1.0,
    status: str = "active",
    owner: int | None = 1,
    owner_kind: str = "person",
) -> g.GoalNode:
    return g.GoalNode(
        id, parent, kind, owner_kind, owner, weight, status, baseline, target, current
    )


def test_kpi_progress_rising_target() -> None:
    assert g.measure_progress(10, 20, 15) == 50.0
    assert g.measure_progress(0, 200, 50) == 25.0


def test_kpi_progress_falling_target() -> None:
    # Cutting incidents from 9 to 4: at 6.5 we are halfway.
    assert g.measure_progress(9, 4, 6.5) == 50.0
    assert g.measure_progress(30, 12, 12) == 100.0


def test_progress_is_clamped() -> None:
    assert g.measure_progress(0, 10, 25) == 100.0
    assert g.measure_progress(0, 10, -5) == 0.0
    assert g.measure_progress(9, 4, 12) == 0.0  # moving the wrong way never goes below zero


def test_equal_baseline_and_target_rejected() -> None:
    with pytest.raises(g.GoalRuleError) as exc:
        g.measure_progress(5, 5, 5)
    assert exc.value.code == "target_equals_baseline"
    with pytest.raises(g.GoalRuleError):
        g.check_measure(None, 5)


def test_objective_progress_is_weighted_mean() -> None:
    nodes = [
        node(1, "objective", baseline=None, target=None, current=None),
        node(2, parent=1, current=100, weight=1),  # 100 %
        node(3, parent=1, current=40, weight=3),  # 40 %
    ]
    progress = g.rollup(nodes)
    assert progress[2] == 100.0
    assert progress[3] == 40.0
    assert progress[1] == 55.0  # (100 * 1 + 40 * 3) / 4


def test_weights_change_the_result() -> None:
    def build(w: float) -> float | None:
        nodes = [
            node(1, "objective", baseline=None, target=None, current=None),
            node(2, parent=1, current=100, weight=w),
            node(3, parent=1, current=0, weight=1),
        ]
        return g.rollup(nodes)[1]

    assert build(1) == 50.0
    assert build(3) == 75.0


def test_objective_without_children_has_no_progress() -> None:
    nodes = [node(1, "objective", baseline=None, target=None, current=None)]
    assert g.rollup(nodes)[1] is None  # "no measures yet", not 0 %
    assert g.weighted_progress([]) is None


def test_dropped_goals_do_not_count() -> None:
    nodes = [
        node(1, "objective", baseline=None, target=None, current=None),
        node(2, parent=1, current=100),
        node(3, parent=1, current=0, status="dropped"),
    ]
    assert g.rollup(nodes)[1] == 100.0


def test_three_level_rollup() -> None:
    nodes = [
        node(
            1,
            "objective",
            owner_kind="company",
            owner=None,
            baseline=None,
            target=None,
            current=None,
        ),
        node(
            2,
            "objective",
            1,
            owner_kind="department",
            owner=None,
            baseline=None,
            target=None,
            current=None,
        ),
        node(3, parent=2, current=80),
        node(
            4,
            "objective",
            1,
            owner_kind="department",
            owner=None,
            baseline=None,
            target=None,
            current=None,
        ),
        node(5, parent=4, current=20),
    ]
    progress = g.rollup(nodes)
    assert progress[2] == 80.0 and progress[4] == 20.0
    assert progress[1] == 50.0


def test_person_progress_uses_top_level_goals_only() -> None:
    nodes = [
        node(1, "objective", owner=7, baseline=None, target=None, current=None),
        node(2, parent=1, owner=7, current=60),
        node(3, owner=7, current=100, weight=1),  # a KPI of their own
        node(4, owner=8, current=10),
    ]
    out = g.person_progress_map(nodes)
    assert out[7] == 80.0  # objective 60 and KPI 100, equal weight
    assert out[8] == 10.0


def test_is_complete() -> None:
    n = node(1, current=100)
    assert g.is_complete(n, 100.0)
    assert not g.is_complete(n, 99.9)
    assert g.is_complete(node(1, status="done"), 20.0)


def test_goal_cycle_detected() -> None:
    parents = {1: None, 2: 1, 3: 2}
    assert g.would_cycle(1, 3, parents)  # 3 is a descendant of 1
    assert g.would_cycle(2, 2, parents)  # a goal under itself
    assert not g.would_cycle(3, 1, parents)
    assert not g.would_cycle(2, None, parents)
    with pytest.raises(g.GoalRuleError) as exc:
        g.depth_of(1, {1: 2, 2: 1})
    assert exc.value.code == "goal_cycle"


def test_depth_limit() -> None:
    parents = {1: None, 2: 1, 3: 2, 4: 3}
    assert g.depth_of(4, parents) == 4
    g.check_depth(3)  # a child of a depth-3 goal is the fourth level
    with pytest.raises(g.GoalRuleError) as exc:
        g.check_depth(4)
    assert exc.value.code == "depth_limit"
    # moving a subtree of height 2 under a depth-3 goal would make level 5
    assert g.subtree_height(2, {1: None, 2: 1, 3: 2}) == 2
    with pytest.raises(g.GoalRuleError):
        g.check_depth(3, 2)


def test_key_result_needs_an_objective_parent() -> None:
    kw = {
        "owner_kind": "person",
        "owner_employee_id": 1,
        "owner_department_id": None,
        "parent_department_id": None,
    }
    with pytest.raises(g.GoalRuleError) as exc:
        g.check_parent(kind="key_result", parent=None, **kw)
    assert exc.value.code == "key_result_needs_parent"
    g.check_parent(kind="kpi", parent=None, **kw)  # a KPI may stand alone
    with pytest.raises(g.GoalRuleError) as exc:
        g.check_parent(kind="kpi", parent=node(9, "kpi"), **kw)
    assert exc.value.code == "parent_not_objective"


def test_parent_scope_and_owner() -> None:
    person_parent = node(9, "objective", owner=2, baseline=None, target=None, current=None)
    with pytest.raises(g.GoalRuleError) as exc:
        g.check_parent(
            kind="key_result",
            owner_kind="person",
            owner_employee_id=1,
            owner_department_id=None,
            parent=person_parent,
            parent_department_id=None,
        )
    assert exc.value.code == "parent_owner"
    company = node(
        8, "objective", owner_kind="company", owner=None, baseline=None, target=None, current=None
    )
    with pytest.raises(g.GoalRuleError) as exc:
        g.check_parent(
            kind="objective",
            owner_kind="company",
            owner_employee_id=None,
            owner_department_id=None,
            parent=node(
                7,
                "objective",
                owner_kind="person",
                owner=1,
                baseline=None,
                target=None,
                current=None,
            ),
            parent_department_id=None,
        )
    assert exc.value.code == "parent_scope"
    g.check_parent(  # a person goal under a company goal is fine
        kind="key_result",
        owner_kind="person",
        owner_employee_id=1,
        owner_department_id=None,
        parent=company,
        parent_department_id=None,
    )
