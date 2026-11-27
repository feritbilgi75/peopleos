"""Unit tests for small-group suppression and the scope policy (pure; MODULE3_PLAN.md 2.4, 2.5)."""

from __future__ import annotations

import random

import pytest

from app.modules.analytics.domain import (
    PROTECTED_ATTRIBUTES,
    add_months,
    parse_month,
    suppress_cells,
    visible,
)
from app.modules.analytics.policy import (
    Scope,
    ScopeDenied,
    can_read_cost,
    dashboard_scope,
    reporting_tree,
)
from app.platform.identity.permissions import Permission, Role, permissions_for

K = 5


def test_cells_below_five_people_are_suppressed() -> None:
    assert not visible(4, K) and visible(5, K)
    assert suppress_cells({"a": 4, "b": 5, "c": 30}, K, total_shown=False) == ({"a"}, False)


def test_complementary_suppression_hides_second_smallest_cell() -> None:
    # Total shown: total - (b + c) would give "a" back, so the next smallest (b) goes too.
    assert suppress_cells({"a": 3, "b": 20, "c": 30}, K, total_shown=True) == ({"a", "b"}, True)


def test_complementary_suppression_continues_until_hidden_part_reaches_k() -> None:
    # a + b = 4 people is still a small group; c joins them.
    hidden, total_ok = suppress_cells({"a": 2, "b": 2, "c": 10, "d": 30}, K, total_shown=True)
    assert hidden == {"a", "b", "c"} and total_ok
    # Two hidden cells that already cover 8 people need no partner.
    assert suppress_cells({"a": 4, "b": 4, "c": 30}, K, total_shown=True) == ({"a", "b"}, True)


def test_total_is_hidden_when_no_partner_cell_is_left() -> None:
    # One small cell alone: the total would be that cell, so the total goes too.
    assert suppress_cells({"a": 3}, K, total_shown=True) == ({"a"}, False)
    assert suppress_cells({"a": 3, "b": 0}, K, total_shown=True) == ({"a"}, False)


def test_no_suppression_when_every_cell_is_large_or_empty() -> None:
    assert suppress_cells({"a": 6, "b": 7}, K, total_shown=True) == (set(), True)
    assert suppress_cells({"a": 0, "b": 10}, K, total_shown=True) == (set(), True)


def test_subtraction_never_reveals_fewer_than_k_people() -> None:
    """Differencing attack on many random breakdowns: total minus visible cells is
    either nobody or at least k people."""
    rng = random.Random(411)  # noqa: S311
    for _ in range(2000):
        cells = {i: rng.choice((0, 1, 2, 3, 4, 5, 6, 8, 12, 40)) for i in range(rng.randint(1, 9))}
        hidden, total_ok = suppress_cells(cells, K, total_shown=True)
        if not total_ok:
            continue  # nothing to subtract from
        rest = sum(cells.values()) - sum(n for c, n in cells.items() if c not in hidden)
        assert rest == 0 or rest >= K, (cells, hidden)
        assert all(cells[c] >= K for c in cells if c not in hidden and cells[c] > 0)


def test_month_helpers() -> None:
    assert parse_month("2026-02") == add_months(parse_month("2025-12"), 2)
    assert add_months(parse_month("2026-01"), -1) == parse_month("2025-12")
    for bad in ("2026-2", "26-02", "2026-13", "abc"):
        with pytest.raises(ValueError):
            parse_month(bad)


def test_protected_attributes_cover_the_plan_list() -> None:
    plan = {"age", "birth_date", "gender", "nationality", "home_city", "phone", "health"}
    assert plan <= PROTECTED_ATTRIBUTES
    assert {"family", "survey_answers"} <= PROTECTED_ATTRIBUTES


def _perms(role: Role) -> frozenset[Permission]:
    return permissions_for(role)


def test_scope_by_role() -> None:
    hr = _perms(Role.HR_SPECIALIST)
    assert dashboard_scope(hr, 7, None) == Scope("company")
    assert dashboard_scope(hr, 7, 3) == Scope("department", department_id=3)
    assert dashboard_scope(_perms(Role.MANAGER), 7, None) == Scope("team", root_employee_id=7)
    assert can_read_cost(hr) and can_read_cost(_perms(Role.HR_ADMIN))
    assert not can_read_cost(_perms(Role.MANAGER))


@pytest.mark.parametrize(
    ("role", "employee_id", "department_id", "reason"),
    [
        (Role.EMPLOYEE, 7, None, "missing_permission"),
        (Role.SYSTEM_ADMIN, None, None, "missing_permission"),
        (Role.AUDITOR, None, None, "missing_permission"),
        (Role.MANAGER, 7, 3, "department_outside_team_scope"),
        (Role.MANAGER, None, None, "no_employee_record"),
    ],
)
def test_scope_refusals(
    role: Role, employee_id: int | None, department_id: int | None, reason: str
) -> None:
    with pytest.raises(ScopeDenied) as exc:
        dashboard_scope(_perms(role), employee_id, department_id)
    assert exc.value.reason == reason


def test_reporting_tree_includes_indirect_reports_and_leavers_not_the_root() -> None:
    edges = [(2, 1), (3, 2), (4, 3), (5, 1), (9, 8), (1, 2)]  # (1, 2) makes a loop
    assert reporting_tree(edges, 2) == frozenset({1, 3, 4, 5})
    assert reporting_tree(edges, 4) == frozenset()
