"""Module 1 organisation and positions: pure domain code (no FastAPI, SQLAlchemy or Pydantic).

Everything here works on plain ids, dicts and dataclasses so it is unit-tested without a
database: tree building, cycle checks, depth, reporting chains, headcount maths and the
resource policy for headcount.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from app.core.exceptions import AppError, Conflict
from app.platform.identity.permissions import Permission, Principal

MAX_DEPARTMENT_DEPTH = 6  # a top-level department has depth 1
MAX_BUDGETED_FTE = Decimal(50)

POSITION_ACTIVE = "active"
POSITION_FROZEN = "frozen"
POSITION_CLOSED = "closed"
POSITION_STATUSES = (POSITION_ACTIVE, POSITION_FROZEN, POSITION_CLOSED)

# Part-time counts half. Everything else counts one (plan section 3.2).
_PART_TIME_FTE = Decimal("0.5")
_FULL_FTE = Decimal(1)

# Audit event details, never values: reasons used in access.denied and 409/422 codes.
REASON_NOT_DEPARTMENT_HEAD = "not_department_head"
REASON_SELF_CHANGE = "self_change"


class OrgInvalid(AppError):
    """A well-formed request that breaks an organisation rule (HTTP 422)."""

    status_code = 422
    code = "org_invalid"

    def __init__(self, message: str, *, code: str, field: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


def fte_of(employment_type: str) -> Decimal:
    return _PART_TIME_FTE if employment_type == "part_time" else _FULL_FTE


# --- Department tree ---------------------------------------------------------------------


@dataclass(frozen=True)
class DeptNode:
    id: int
    code: str
    name: str
    parent_id: int | None
    head_employee_id: int | None = None


@dataclass(frozen=True)
class TreeRow:
    node: DeptNode
    depth: int  # top level = 1
    member_count: int


def children_of(nodes: Iterable[DeptNode]) -> dict[int | None, list[DeptNode]]:
    out: dict[int | None, list[DeptNode]] = {}
    for n in nodes:
        out.setdefault(n.parent_id, []).append(n)
    for kids in out.values():
        kids.sort(key=lambda n: (n.name.lower(), n.id))
    return out


def build_tree(nodes: list[DeptNode], member_counts: Mapping[int, int]) -> list[TreeRow]:
    """Depth-first rows, siblings by name. Every node appears exactly once.

    A node whose parent is missing, or that sits in a broken cycle, is shown at the top level
    instead of being dropped.
    """
    ids = {n.id for n in nodes}
    by_parent = children_of(nodes)
    rows: list[TreeRow] = []
    seen: set[int] = set()

    def walk(n: DeptNode, depth: int) -> None:
        if n.id in seen:
            return
        seen.add(n.id)
        rows.append(TreeRow(n, depth, member_counts.get(n.id, 0)))
        for kid in by_parent.get(n.id, []):
            walk(kid, depth + 1)

    roots = [n for n in nodes if n.parent_id is None or n.parent_id not in ids]
    for r in sorted(roots, key=lambda n: (n.name.lower(), n.id)):
        walk(r, 1)
    for n in sorted(nodes, key=lambda n: (n.name.lower(), n.id)):  # cycle leftovers
        walk(n, 1)
    return rows


def depth_of(department_id: int, parent_of: Mapping[int, int | None]) -> int:
    """Number of levels from the top to this department, counted inclusive."""
    depth, seen, cur = 1, {department_id}, parent_of.get(department_id)
    while cur is not None and cur not in seen:
        seen.add(cur)
        depth += 1
        cur = parent_of.get(cur)
    return depth


def subtree_height(department_id: int, parent_of: Mapping[int, int | None]) -> int:
    """Levels in the subtree under this department, counted inclusive (a leaf is 1)."""
    kids: dict[int, list[int]] = {}
    for child, parent in parent_of.items():
        if parent is not None:
            kids.setdefault(parent, []).append(child)
    best, frontier, seen = 1, [department_id], {department_id}
    while frontier:
        nxt = [c for d in frontier for c in kids.get(d, []) if c not in seen]
        seen.update(nxt)
        if nxt:
            best += 1
        frontier = nxt
    return best


def descendants(department_id: int, parent_of: Mapping[int, int | None]) -> set[int]:
    kids: dict[int, list[int]] = {}
    for child, parent in parent_of.items():
        if parent is not None:
            kids.setdefault(parent, []).append(child)
    found: set[int] = set()
    frontier = [department_id]
    while frontier:
        nxt = [c for d in frontier for c in kids.get(d, []) if c not in found]
        found.update(nxt)
        frontier = nxt
    found.discard(department_id)
    return found


def check_department_parent(
    department_id: int | None, new_parent_id: int | None, parent_of: Mapping[int, int | None]
) -> None:
    """Reject a parent that is the department itself or one of its descendants, and a tree
    that would grow deeper than ``MAX_DEPARTMENT_DEPTH``. ``department_id`` is None on create."""
    if new_parent_id is None:
        return
    if new_parent_id not in parent_of:
        raise OrgInvalid("Parent department not found.", code="parent_not_found", field="parent_id")
    if department_id is not None and (
        new_parent_id == department_id or new_parent_id in descendants(department_id, parent_of)
    ):
        raise OrgInvalid(
            "A department cannot sit under itself or one of its sub-departments.",
            code="department_cycle",
            field="parent_id",
        )
    height = 1 if department_id is None else subtree_height(department_id, parent_of)
    if depth_of(new_parent_id, parent_of) + height > MAX_DEPARTMENT_DEPTH:
        raise OrgInvalid(
            f"The department tree can have at most {MAX_DEPARTMENT_DEPTH} levels.",
            code="department_too_deep",
            field="parent_id",
        )


# --- Reporting lines ---------------------------------------------------------------------


def manager_chain(employee_id: int, manager_of: Mapping[int, int | None]) -> list[int]:
    """Manager ids, nearest first. Stops if the data loops."""
    chain: list[int] = []
    seen = {employee_id}
    cur = manager_of.get(employee_id)
    while cur is not None and cur not in seen:
        chain.append(cur)
        seen.add(cur)
        cur = manager_of.get(cur)
    return chain


def check_reporting_line(
    employee_id: int, manager_id: int | None, manager_of: Mapping[int, int | None]
) -> None:
    """The new manager must not be the employee or anyone who reports to them."""
    if manager_id is None:
        return
    if manager_id == employee_id:
        raise OrgInvalid("An employee cannot be their own manager.", code="manager_self")
    if employee_id in manager_chain(manager_id, manager_of):
        raise OrgInvalid(
            "This manager already reports to the employee, directly or indirectly.",
            code="manager_cycle",
        )


# --- Positions ---------------------------------------------------------------------------


def check_position_reports_to(
    position_id: int | None, reports_to_id: int | None, reports_to_of: Mapping[int, int | None]
) -> None:
    if reports_to_id is None:
        return
    if reports_to_id not in reports_to_of:
        raise OrgInvalid(
            "Position it reports to was not found.",
            code="position_not_found",
            field="reports_to_position_id",
        )
    if position_id is None:
        return
    if reports_to_id == position_id or position_id in manager_chain(reports_to_id, reports_to_of):
        raise OrgInvalid(
            "A position cannot report to itself or to a position below it.",
            code="position_cycle",
            field="reports_to_position_id",
        )


def check_can_assign(
    *,
    status: str,
    budgeted_fte: Decimal,
    filled_fte: Decimal,
    employee_fte: Decimal,
    allow_over_budget: bool,
) -> bool:
    """Return True when the assignment goes over budget under an explicit override.

    Raises ``Conflict`` for a frozen or closed position, and for an over-budget assignment
    without override.
    """
    if status != POSITION_ACTIVE:
        raise Conflict("This position is not open for assignment.", code="position_closed")
    if filled_fte + employee_fte <= budgeted_fte:
        return False
    if not allow_over_budget:
        raise Conflict("This assignment goes over the budgeted headcount.", code="over_budget")
    return True


def check_can_close(status_after: str, occupants: int) -> None:
    if status_after == POSITION_CLOSED and occupants > 0:
        raise Conflict(
            "Move the people in this position first, then close it.", code="position_occupied"
        )


# --- Headcount ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PositionFact:
    id: int
    department_id: int
    budgeted_fte: Decimal
    status: str


@dataclass(frozen=True)
class HeadcountRow:
    department_id: int
    budgeted_fte: Decimal
    filled_fte: Decimal
    open_fte: Decimal  # never below zero
    variance_fte: Decimal  # filled minus budgeted; above zero means over budget


def headcount_summary(
    department_ids: Iterable[int],
    positions: Iterable[PositionFact],
    filled_by_position: Mapping[int, Decimal],
) -> list[HeadcountRow]:
    """Budgeted versus filled FTE per department.

    Budget counts active and frozen positions; a closed position leaves the budget. People
    still on a closed position (old data) count as filled, so the variance shows them.
    """
    budget: dict[int, Decimal] = {d: Decimal(0) for d in department_ids}
    filled: dict[int, Decimal] = {d: Decimal(0) for d in budget}
    for p in positions:
        if p.department_id not in budget:
            continue
        if p.status != POSITION_CLOSED:
            budget[p.department_id] += p.budgeted_fte
        filled[p.department_id] += filled_by_position.get(p.id, Decimal(0))
    rows = []
    for dept, b in budget.items():
        f = filled[dept]
        rows.append(HeadcountRow(dept, b, f, max(b - f, Decimal(0)), f - b))
    return rows


# --- Resource policy ---------------------------------------------------------------------


def headcount_scope(
    principal: Principal, headed_department_ids: frozenset[int], requested: int | None
) -> frozenset[int] | None:
    """Which departments the caller may see: ``None`` means all, otherwise the allowed ids.

    HR sees everything. A manager sees only departments they head. An empty result for a
    non-HR caller means access is denied (reason ``not_department_head``).
    """
    if principal.has(Permission.EMPLOYEE_READ_ALL):
        return None
    if requested is not None:
        return frozenset({requested}) & headed_department_ids
    return headed_department_ids


def may_change_own_org_data(principal: Principal, employee_id: int) -> bool:
    """Nobody changes their own reporting line or position, HR admin included."""
    return principal.employee_id is None or principal.employee_id != employee_id
