"""Module 2 performance and goals: pure goal rules (no framework, no SQL).

A goal is an objective, a key result or a KPI. Key results and KPIs are measured with
a baseline, a target and a current value. Objectives have no value of their own: their
progress is the weighted mean of their children. Nothing here reads a person's name,
rating or any other personal data.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

KINDS = ("objective", "key_result", "kpi")
OWNER_KINDS = ("company", "department", "person")
STATUSES = ("active", "done", "dropped")
MEASURED = frozenset({"key_result", "kpi"})
MAX_DEPTH = 4
# company goals sit above department goals, which sit above person goals
_LEVEL = {"company": 0, "department": 1, "person": 2}


class GoalRuleError(Exception):
    """A goal rule is broken. ``code`` is stable; the API turns it into 422 or 409."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


@dataclass(frozen=True)
class GoalNode:
    """The fields progress needs, and nothing else."""

    id: int
    parent_id: int | None
    kind: str
    owner_kind: str
    owner_employee_id: int | None
    weight: float
    status: str
    baseline: float | None
    target: float | None
    current: float | None


def check_measure(baseline: float | None, target: float | None) -> None:
    """A measured goal needs a baseline and a different target."""
    if baseline is None or target is None:
        raise GoalRuleError("measure_required", "Give a baseline and a target.", "target")
    if target == baseline:
        raise GoalRuleError(
            "target_equals_baseline", "The target must differ from the baseline.", "target"
        )


def measure_progress(baseline: float, target: float, current: float) -> float:
    """``(current - baseline) / (target - baseline)`` as a percent, clamped to 0-100.

    The same formula works when the target is below the baseline (for example fewer defects).
    """
    check_measure(baseline, target)
    share = (current - baseline) / (target - baseline)
    return round(min(100.0, max(0.0, share * 100.0)), 1)


def weighted_progress(items: Sequence[tuple[float | None, float]]) -> float | None:
    """Weighted mean of ``(progress, weight)`` pairs. Pairs without progress do not count.

    Returns ``None`` when nothing can be measured yet. That is not the same as 0 %.
    """
    counted = [(p, w) for p, w in items if p is not None and w > 0]
    total = sum(w for _, w in counted)
    if total <= 0:
        return None
    return round(sum(p * w for p, w in counted) / total, 1)


def rollup(nodes: Sequence[GoalNode]) -> dict[int, float | None]:
    """Progress of every goal. Dropped goals count for nothing, in their parent too."""
    children: dict[int, list[GoalNode]] = {}
    for n in nodes:
        if n.parent_id is not None:
            children.setdefault(n.parent_id, []).append(n)
    by_id = {n.id: n for n in nodes}
    memo: dict[int, float | None] = {}

    def visit(node_id: int, seen: frozenset[int]) -> float | None:
        if node_id in memo:
            return memo[node_id]
        n = by_id[node_id]
        if n.id in seen:  # a broken tree must not loop forever
            return None
        if n.kind in MEASURED:
            if n.baseline is None or n.target is None or n.baseline == n.target:
                value = None
            else:
                value = measure_progress(
                    n.baseline, n.target, n.current if n.current is not None else n.baseline
                )
        else:
            value = weighted_progress(
                [
                    (visit(c.id, seen | {n.id}), c.weight)
                    for c in children.get(n.id, [])
                    if c.status != "dropped"
                ]
            )
        memo[node_id] = value
        return value

    return {n.id: visit(n.id, frozenset()) for n in nodes}


def person_progress_map(nodes: Sequence[GoalNode]) -> dict[int, float | None]:
    """Overall goal progress of every person who owns goals.

    It takes the person's top-level goals: their goals whose parent is not another goal of
    theirs. Each counts by its weight. Dropped goals count for nothing.
    """
    progress = rollup(nodes)
    mine: dict[int, set[int]] = {}
    for n in nodes:
        if n.owner_kind == "person" and n.owner_employee_id is not None:
            mine.setdefault(n.owner_employee_id, set()).add(n.id)
    out: dict[int, float | None] = {}
    for employee_id, ids in mine.items():
        tops = [n for n in nodes if n.id in ids and (n.parent_id is None or n.parent_id not in ids)]
        out[employee_id] = weighted_progress(
            [(progress[n.id], n.weight) for n in tops if n.status != "dropped"]
        )
    return out


def is_complete(node: GoalNode, progress: float | None) -> bool:
    return node.status == "done" or (progress is not None and progress >= 100.0)


def depth_of(goal_id: int, parents: Mapping[int, int | None]) -> int:
    """Number of goals from the root down to ``goal_id``. A root has depth 1."""
    depth, seen, cursor = 1, {goal_id}, parents.get(goal_id)
    while cursor is not None:
        if cursor in seen:
            raise GoalRuleError("goal_cycle", "The goal tree has a cycle.")
        seen.add(cursor)
        depth += 1
        cursor = parents.get(cursor)
    return depth


def subtree_height(goal_id: int, parents: Mapping[int, int | None]) -> int:
    """Number of levels in the subtree under ``goal_id``, counting itself (a leaf is 1)."""
    kids: dict[int, list[int]] = {}
    for child, parent in parents.items():
        if parent is not None:
            kids.setdefault(parent, []).append(child)

    def height(node: int, seen: frozenset[int]) -> int:
        if node in seen:
            return 0
        return 1 + max((height(k, seen | {node}) for k in kids.get(node, [])), default=0)

    return height(goal_id, frozenset())


def would_cycle(goal_id: int, new_parent_id: int | None, parents: Mapping[int, int | None]) -> bool:
    """True when ``new_parent_id`` is the goal itself or one of its descendants."""
    cursor, seen = new_parent_id, set()
    while cursor is not None and cursor not in seen:
        if cursor == goal_id:
            return True
        seen.add(cursor)
        cursor = parents.get(cursor)
    return False


def check_depth(parent_depth: int, goal_height: int = 1) -> None:
    """``parent_depth`` is the depth of the new parent (0 for a root goal)."""
    if parent_depth + goal_height > MAX_DEPTH:
        raise GoalRuleError(
            "depth_limit", f"Goals can nest at most {MAX_DEPTH} levels.", "parent_goal_id"
        )


def check_parent(
    *,
    kind: str,
    owner_kind: str,
    owner_employee_id: int | None,
    owner_department_id: int | None,
    parent: GoalNode | None,
    parent_department_id: int | None,
) -> None:
    """The parent must be an objective that sits at the same or a wider scope."""
    if kind == "key_result" and parent is None:
        raise GoalRuleError(
            "key_result_needs_parent", "A key result belongs under an objective.", "parent_goal_id"
        )
    if parent is None:
        return
    if parent.kind != "objective":
        raise GoalRuleError(
            "parent_not_objective", "The parent must be an objective.", "parent_goal_id"
        )
    if _LEVEL[owner_kind] < _LEVEL[parent.owner_kind]:
        raise GoalRuleError(
            "parent_scope", "A goal cannot sit under a goal of a narrower scope.", "parent_goal_id"
        )
    if (
        owner_kind == "person"
        and parent.owner_kind == "person"
        and parent.owner_employee_id != owner_employee_id
    ):
        raise GoalRuleError(
            "parent_owner",
            "A personal goal sits under your own goals or a team goal.",
            "parent_goal_id",
        )
    if (
        owner_kind == "department"
        and parent.owner_kind == "department"
        and parent_department_id != owner_department_id
    ):
        raise GoalRuleError(
            "parent_department", "Both goals must belong to one department.", "parent_goal_id"
        )
