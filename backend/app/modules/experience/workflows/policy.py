"""Who may see and act on workflow requests (pure domain; FR-WORKFLOW-004).

The role permission (``workflow:approve``) is necessary but never sufficient: the caller
must also be the step's assignee, and nobody may approve their own request.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.platform.identity.permissions import Permission, Principal, Role

# Assignee groups a step can be routed to (besides "the requester's manager").
ASSIGNEE_GROUPS: dict[str, frozenset[Role]] = {
    "hr": frozenset({Role.HR_SPECIALIST, Role.HR_ADMIN}),
    "hr_admin": frozenset({Role.HR_ADMIN}),
}
STEP_ASSIGNEES = frozenset({"manager", *ASSIGNEE_GROUPS})


@dataclass(frozen=True)
class TaskRef:
    status: str
    assignee_employee_id: int | None
    assignee_group: str | None


def is_assignee(p: Principal, task: TaskRef) -> bool:
    if task.assignee_employee_id is not None:
        return p.employee_id is not None and p.employee_id == task.assignee_employee_id
    if task.assignee_group is not None:
        return p.role in ASSIGNEE_GROUPS.get(task.assignee_group, frozenset())
    return False


def can_act(p: Principal, task: TaskRef, requester_user_id: int) -> tuple[bool, str]:
    """Return (allowed, reason) for approving/rejecting/completing ``task``."""
    if not p.has(Permission.WORKFLOW_APPROVE):
        return False, "missing_permission"
    if p.user_id == requester_user_id:
        return False, "own_request"
    if not is_assignee(p, task):
        return False, "not_assignee"
    return True, "ok"


def can_view(
    p: Principal,
    *,
    requester_user_id: int,
    requester_employee_id: int | None,
    tasks: list[TaskRef],
    team_ids: frozenset[int],
) -> bool:
    if p.user_id == requester_user_id or p.has(Permission.WORKFLOW_READ_ALL):
        return True
    if any(is_assignee(p, t) for t in tasks):
        return True
    return (
        requester_employee_id is not None
        and requester_employee_id in team_ids
        and p.has(Permission.EMPLOYEE_READ_TEAM)
    )


def can_cancel(p: Principal, requester_user_id: int) -> bool:
    return p.user_id == requester_user_id or p.has(Permission.WORKFLOW_READ_ALL)
