"""Module 2 onboarding and offboarding: resource policy (pure).

The route checks the coarse permission first. These rules then look at the caller's
relationship to the case. Each ``deny_*`` function returns a short reason code when the
answer is no, and ``None`` when it is yes. The service writes the reason into the
``access.denied`` audit event.

Who sees what:
- HR sees every case, task and document.
- A manager sees the cases of their team, and the case of a new starter they are hiring.
- A person sees their own case once it is active. A leaver's draft stays private.
- Anyone else who holds a task in a case sees that case with their own tasks only.
"""

from __future__ import annotations

from collections.abc import Collection

from app.platform.identity.permissions import Permission, Principal

FULL = "full"
OWN_TASKS = "own_tasks"
# Statuses in which the person themself may see the case.
PERSON_VISIBLE = frozenset({"active", "completed"})


def is_hr(p: Principal) -> bool:
    return p.has(Permission.LIFECYCLE_MANAGE)


def is_self(p: Principal, employee_id: int | None) -> bool:
    return p.employee_id is not None and employee_id is not None and p.employee_id == employee_id


def is_team_case(
    p: Principal,
    employee_id: int | None,
    case_manager_id: int | None,
    team: Collection[int],
) -> bool:
    """The caller manages the person: directly or higher up, or hired them."""
    if p.employee_id is None:
        return False
    if case_manager_id is not None and case_manager_id == p.employee_id:
        return True
    return employee_id is not None and employee_id in team


def view_level(
    p: Principal,
    *,
    status: str,
    employee_id: int | None,
    case_manager_id: int | None,
    team: Collection[int],
    holds_task: bool,
) -> str | None:
    """``full``, ``own_tasks`` or ``None`` (no access). One rule for list and detail."""
    if is_hr(p):
        return FULL
    if is_team_case(p, employee_id, case_manager_id, team):
        return FULL
    if is_self(p, employee_id) and status in PERSON_VISIBLE:
        return FULL
    if holds_task and status in ("active", "completed"):
        return OWN_TASKS
    return None


def holds(p: Principal, assignee_employee_id: int | None, assignee_role: str | None) -> bool:
    """The task is assigned to the caller, or to the HR group and the caller is HR."""
    if assignee_role == "hr":
        return is_hr(p)
    return is_self(p, assignee_employee_id)


def deny_task_update(
    p: Principal, assignee_employee_id: int | None, assignee_role: str | None
) -> str | None:
    """The assignee and HR may update a task. HR may update any task."""
    if is_hr(p) or holds(p, assignee_employee_id, assignee_role):
        return None
    return "not_assignee"


def deny_approval(p: Principal, created_by_user_id: int | None) -> str | None:
    """Four eyes: the person who opened the case never approves or rejects it."""
    if created_by_user_id is not None and created_by_user_id == p.user_id:
        return "self_approval"
    return None


def deny_file(
    p: Principal,
    *,
    holds_item: bool,
    is_case_manager: bool,
) -> str | None:
    """Files on a task or document: the holder (the task's assignee, or the person for their own
    document), HR, and the person's manager. Same rule for upload, download and delete."""
    if is_hr(p) or holds_item or is_case_manager:
        return None
    return "file_not_in_scope"


def deny_access_list(p: Principal, employee_id: int, team: Collection[int]) -> str | None:
    """Access records: HR, or a manager above the person."""
    if is_hr(p) or employee_id in team:
        return None
    return "access_not_in_scope"
