"""Pure organisation rules (plan section 3.2): trees, cycles, headcount maths, policy."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.exceptions import Conflict
from app.modules.core_hr.org import domain
from app.modules.core_hr.org.domain import DeptNode, OrgInvalid, PositionFact
from app.platform.identity.permissions import Principal, Role


def D(value: str) -> Decimal:
    return Decimal(value)


def _principal(role: Role, employee_id: int | None = 7) -> Principal:
    return Principal(1, "p@example.test", "P", role, employee_id, 1)


def _nodes(*edges: tuple[int, int | None]) -> list[DeptNode]:
    return [DeptNode(i, f"D{i}", f"Dept {i}", parent) for i, parent in edges]


# --- tree ----------------------------------------------------------------------------------


def test_build_tree_lists_each_node_once_in_depth_first_order() -> None:
    nodes = _nodes((1, None), (2, 1), (3, 1), (4, 2), (5, None))
    rows = domain.build_tree(nodes, {2: 4})
    assert [r.node.id for r in rows] == [1, 2, 4, 3, 5]
    assert [r.depth for r in rows] == [1, 2, 3, 2, 1]
    assert [r.member_count for r in rows] == [0, 4, 0, 0, 0]


def test_build_tree_never_drops_orphans_or_cycles() -> None:
    # 9 points to a missing parent; 20 and 21 point at each other (corrupt data).
    nodes = _nodes((1, None), (9, 99), (20, 21), (21, 20))
    rows = domain.build_tree(nodes, {})
    assert sorted(r.node.id for r in rows) == [1, 9, 20, 21]
    assert len(rows) == 4


def test_depth_and_height() -> None:
    parent_of = {1: None, 2: 1, 3: 2, 4: 1}
    assert domain.depth_of(1, parent_of) == 1
    assert domain.depth_of(3, parent_of) == 3
    assert domain.subtree_height(1, parent_of) == 3
    assert domain.subtree_height(4, parent_of) == 1
    assert domain.descendants(1, parent_of) == {2, 3, 4}


def test_department_parent_rejects_self_and_descendants() -> None:
    parent_of = {1: None, 2: 1, 3: 2}
    for bad in (1, 2, 3):
        with pytest.raises(OrgInvalid) as e:
            domain.check_department_parent(1, bad, parent_of)
        assert e.value.code == "department_cycle"
    domain.check_department_parent(3, 1, parent_of)  # moving up is fine
    domain.check_department_parent(2, None, parent_of)  # top level is fine


def test_department_parent_must_exist() -> None:
    with pytest.raises(OrgInvalid) as e:
        domain.check_department_parent(None, 42, {1: None})
    assert e.value.code == "parent_not_found"


def test_department_depth_limit_counts_the_moved_subtree() -> None:
    n = domain.MAX_DEPARTMENT_DEPTH
    chain = {i: (i - 1 if i > 1 else None) for i in range(1, n + 1)}  # 1 <- 2 <- ... <- n
    with pytest.raises(OrgInvalid) as e:
        domain.check_department_parent(None, n, chain)  # a new child would be level n + 1
    assert e.value.code == "department_too_deep"
    domain.check_department_parent(None, n - 1, chain)  # level n is allowed
    # A separate two-level subtree moved under the deepest allowed parent is too deep.
    both = {**chain, 100: None, 101: 100}
    with pytest.raises(OrgInvalid):
        domain.check_department_parent(100, n - 1, both)


# --- reporting lines -----------------------------------------------------------------------


def test_manager_chain_is_nearest_first_and_survives_loops() -> None:
    assert domain.manager_chain(3, {1: None, 2: 1, 3: 2}) == [2, 1]
    assert domain.manager_chain(1, {1: None}) == []
    assert domain.manager_chain(1, {1: 2, 2: 1}) == [2]  # corrupt loop terminates


def test_reporting_line_rejects_self_and_cycles() -> None:
    manager_of = {1: None, 2: 1, 3: 2}
    with pytest.raises(OrgInvalid) as e:
        domain.check_reporting_line(2, 2, manager_of)
    assert e.value.code == "manager_self"
    with pytest.raises(OrgInvalid) as e:  # 3 reports to 2, so 2 cannot report to 3
        domain.check_reporting_line(2, 3, manager_of)
    assert e.value.code == "manager_cycle"
    with pytest.raises(OrgInvalid):
        domain.check_reporting_line(1, 3, manager_of)  # the top person under their own report
    domain.check_reporting_line(3, 1, manager_of)
    domain.check_reporting_line(3, None, manager_of)


def test_position_reports_to_rejects_cycles_and_unknown() -> None:
    reports_to = {1: None, 2: 1, 3: 2}
    with pytest.raises(OrgInvalid) as e:
        domain.check_position_reports_to(1, 3, reports_to)
    assert e.value.code == "position_cycle"
    with pytest.raises(OrgInvalid) as e:
        domain.check_position_reports_to(2, 2, reports_to)
    assert e.value.code == "position_cycle"
    with pytest.raises(OrgInvalid) as e:
        domain.check_position_reports_to(None, 77, reports_to)
    assert e.value.code == "position_not_found"
    domain.check_position_reports_to(3, 1, reports_to)


# --- positions and headcount ---------------------------------------------------------------


def test_fte_part_time_counts_half() -> None:
    assert domain.fte_of("part_time") == D("0.5")
    assert domain.fte_of("full_time") == D("1")
    assert domain.fte_of("contractor") == D("1")


def test_assign_checks_status_budget_and_override() -> None:
    kw = {"budgeted_fte": D("2"), "employee_fte": D("1"), "allow_over_budget": False}
    for status in ("frozen", "closed"):
        with pytest.raises(Conflict) as e:
            domain.check_can_assign(status=status, filled_fte=D("0"), **kw)
        assert e.value.code == "position_closed"
    assert domain.check_can_assign(status="active", filled_fte=D("1"), **kw) is False
    with pytest.raises(Conflict) as e:
        domain.check_can_assign(status="active", filled_fte=D("2"), **kw)
    assert e.value.code == "over_budget"
    over = {**kw, "allow_over_budget": True}
    assert domain.check_can_assign(status="active", filled_fte=D("2"), **over) is True
    # A part-timer fits into the last half FTE.
    half = {**kw, "employee_fte": D("0.5")}
    assert domain.check_can_assign(status="active", filled_fte=D("1.5"), **half) is False


def test_close_needs_an_empty_position() -> None:
    domain.check_can_close("closed", 0)
    domain.check_can_close("frozen", 3)
    with pytest.raises(Conflict) as e:
        domain.check_can_close("closed", 1)
    assert e.value.code == "position_occupied"


def test_headcount_summary_budget_filled_open_variance() -> None:
    positions = [
        PositionFact(1, 10, D("3"), "active"),
        PositionFact(2, 10, D("2"), "frozen"),  # frozen stays in the budget
        PositionFact(3, 10, D("5"), "closed"),  # closed leaves the budget
        PositionFact(4, 20, D("1"), "active"),
    ]
    filled = {1: D("2.5"), 2: D("0"), 4: D("2")}
    rows = {r.department_id: r for r in domain.headcount_summary([10, 20, 30], positions, filled)}
    assert (rows[10].budgeted_fte, rows[10].filled_fte) == (D("5"), D("2.5"))
    assert (rows[10].open_fte, rows[10].variance_fte) == (D("2.5"), D("-2.5"))
    assert (rows[20].open_fte, rows[20].variance_fte) == (D("0"), D("1"))  # over budget
    assert rows[30].budgeted_fte == rows[30].filled_fte == D("0")  # empty department listed


def test_headcount_counts_people_left_on_a_closed_position() -> None:
    rows = domain.headcount_summary([10], [PositionFact(1, 10, D("2"), "closed")], {1: D("1")})
    assert (rows[0].budgeted_fte, rows[0].filled_fte, rows[0].variance_fte) == (0, 1, 1)


# --- policy --------------------------------------------------------------------------------


def test_headcount_scope_hr_all_manager_headed_only() -> None:
    hr = _principal(Role.HR_SPECIALIST)
    mgr = _principal(Role.MANAGER)
    assert domain.headcount_scope(hr, frozenset(), None) is None
    assert domain.headcount_scope(hr, frozenset(), 5) is None
    assert domain.headcount_scope(mgr, frozenset({1, 2}), None) == {1, 2}
    assert domain.headcount_scope(mgr, frozenset({1, 2}), 2) == {2}
    assert domain.headcount_scope(mgr, frozenset({1, 2}), 3) == frozenset()
    assert domain.headcount_scope(mgr, frozenset(), None) == frozenset()


def test_nobody_changes_their_own_org_data() -> None:
    admin = _principal(Role.HR_ADMIN, employee_id=7)
    assert domain.may_change_own_org_data(admin, 8) is True
    assert domain.may_change_own_org_data(admin, 7) is False
