"""Who may see and act on workflow requests (pure domain; FR-WORKFLOW-004, -012, -013).

The role permission (``workflow:approve``) is necessary but never sufficient: the caller
must also be the step's assignee, and nobody may approve their own request.

A step can also go to a department's queue (FR-WORKFLOW-013): the assignee is
``dept:<code>`` and the team's approvers are the people in that department who hold
``workflow:approve``. The caller's department code comes from Module 1 through the port;
this file only compares it.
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
TEAM_PREFIX = "dept:"


def team_code(assignee: str | None) -> str | None:
    """The department code of a ``dept:<code>`` assignee, else None."""
    if assignee and assignee.startswith(TEAM_PREFIX) and len(assignee) > len(TEAM_PREFIX):
        return assignee[len(TEAM_PREFIX) :]
    return None


def team_assignee(code: str) -> str:
    return f"{TEAM_PREFIX}{code}"


def is_valid_step_assignee(assignee: str, team_codes: frozenset[str]) -> bool:
    code = team_code(assignee)
    return assignee in STEP_ASSIGNEES if code is None else code in team_codes


@dataclass(frozen=True)
class TaskRef:
    status: str
    assignee_employee_id: int | None
    assignee_group: str | None


def is_assignee(p: Principal, task: TaskRef, team: str | None = None) -> bool:
    """``team`` is the caller's department code (None when unknown or not an employee)."""
    if task.assignee_employee_id is not None:
        return p.employee_id is not None and p.employee_id == task.assignee_employee_id
    if task.assignee_group is not None:
        code = team_code(task.assignee_group)
        if code is not None:
            return team is not None and team == code and p.has(Permission.WORKFLOW_APPROVE)
        return p.role in ASSIGNEE_GROUPS.get(task.assignee_group, frozenset())
    return False


def can_act(
    p: Principal, task: TaskRef, requester_user_id: int, team: str | None = None
) -> tuple[bool, str]:
    """Return (allowed, reason) for approving/rejecting/completing ``task``."""
    if not p.has(Permission.WORKFLOW_APPROVE):
        return False, "missing_permission"
    if p.user_id == requester_user_id:
        return False, "own_request"
    if not is_assignee(p, task, team):
        return False, "not_assignee"
    return True, "ok"


def can_view(
    p: Principal,
    *,
    requester_user_id: int,
    requester_employee_id: int | None,
    tasks: list[TaskRef],
    team_ids: frozenset[int],
    team: str | None = None,
) -> bool:
    if p.user_id == requester_user_id or p.has(Permission.WORKFLOW_READ_ALL):
        return True
    if any(is_assignee(p, t, team) for t in tasks):
        return True
    return (
        requester_employee_id is not None
        and requester_employee_id in team_ids
        and p.has(Permission.EMPLOYEE_READ_TEAM)
    )


def can_cancel(p: Principal, requester_user_id: int) -> bool:
    return p.user_id == requester_user_id or p.has(Permission.WORKFLOW_READ_ALL)


# --- Attached documents (FR-WORKFLOW-012) ------------------------------------------------
# Narrower than ``can_view``: a line manager who only sees the request because the
# requester reports to them does not see the files unless they hold a step on it.

OPEN_FOR_DOCUMENTS = frozenset({"submitted", "pending_approval", "in_progress"})


def can_view_documents(
    p: Principal, *, requester_user_id: int, tasks: list[TaskRef], team: str | None = None
) -> bool:
    if p.user_id == requester_user_id or p.has(Permission.WORKFLOW_READ_ALL):
        return True
    return any(is_assignee(p, t, team) for t in tasks)


def can_add_document(p: Principal, *, requester_user_id: int, state: str) -> tuple[bool, str]:
    if p.user_id != requester_user_id:
        return False, "not_requester"
    if state not in OPEN_FOR_DOCUMENTS:
        return False, "request_closed"
    return True, "ok"


def can_review_documents(
    p: Principal, *, requester_user_id: int, tasks: list[TaskRef], team: str | None = None
) -> bool:
    """An approver of the request (or HR) confirms or corrects the suggested reading."""
    if p.user_id == requester_user_id or not p.has(Permission.WORKFLOW_APPROVE):
        return False
    return p.has(Permission.WORKFLOW_READ_ALL) or any(is_assignee(p, t, team) for t in tasks)
