"""Module 3 resource policy (pure): which aggregate a caller may see (MODULE3_PLAN.md 2.5, 3.1).

The role permission (``require(...)`` in the API) is the first gate. This file is the
second: it turns the caller's permissions into a scope and refuses anything outside it.

| Permission            | Scope                                                     |
|-----------------------|-----------------------------------------------------------|
| ``analytics:read:all``  | Whole company, or any one department                       |
| ``analytics:read:team`` | The caller's own reporting tree only; no department filter |
| ``analytics:cost:read`` | Adds the pay-based indicators; without it they are left out |
| ``analytics:plan`` + ``analytics:read:all`` | Enter, correct and delete work output (HR) |
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.platform.identity.permissions import Permission

ScopeKind = Literal["company", "department", "team"]


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    department_id: int | None = None
    root_employee_id: int | None = None  # the manager, for kind == "team"


class ScopeDenied(Exception):
    """The caller asked for data outside their scope. ``reason`` goes into the audit row."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def can_read_dashboard(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_READ_ALL in perms or Permission.ANALYTICS_READ_TEAM in perms


def can_read_cost(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_COST_READ in perms


def can_manage_output(perms: frozenset[Permission]) -> bool:
    """HR enters work output. Output is company data, so a team-only reader never may."""
    return Permission.ANALYTICS_PLAN in perms and Permission.ANALYTICS_READ_ALL in perms


def dashboard_scope(
    perms: frozenset[Permission], employee_id: int | None, department_id: int | None
) -> Scope:
    """Scope for indicator reads. Raises ``ScopeDenied`` when the request is outside it.

    A team-scope caller may not pass a department: the department filter would let them
    see people outside their tree, and ``tree - (tree and department)`` would reveal a
    small group by subtraction.
    """
    if Permission.ANALYTICS_READ_ALL in perms:
        if department_id is None:
            return Scope("company")
        return Scope("department", department_id=department_id)
    if Permission.ANALYTICS_READ_TEAM in perms:
        if employee_id is None:
            raise ScopeDenied("no_employee_record")
        if department_id is not None:
            raise ScopeDenied("department_outside_team_scope")
        return Scope("team", root_employee_id=employee_id)
    raise ScopeDenied("missing_permission")


def reporting_tree(edges: Iterable[tuple[int, int | None]], root: int) -> frozenset[int]:
    """All direct and indirect reports of ``root`` from ``(employee_id, manager_id)`` pairs.

    Built from employment spells, so people who already left still count as part of the
    tree they left from (needed for turnover). The root is not part of its own tree.
    """
    children: dict[int, set[int]] = defaultdict(set)
    for employee_id, manager_id in edges:
        if manager_id is not None and manager_id != employee_id:
            children[manager_id].add(employee_id)
    seen: set[int] = set()
    stack = [root]
    while stack:
        for child in children.get(stack.pop(), ()):
            if child not in seen and child != root:
                seen.add(child)
                stack.append(child)
    return frozenset(seen)
