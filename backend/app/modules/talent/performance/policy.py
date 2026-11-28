"""Module 2 performance: resource policy (pure).

The route checks the coarse permission first. These rules then look at the caller's
relationship to the person: themself, a manager above them, or HR. Each ``deny_*``
function returns a short reason code when the answer is no, and ``None`` when it is yes.
The service writes the reason into the ``access.denied`` audit event.

Who sees what:
- An employee sees their own goals and self review. They see the manager review and the
  final rating only after release. A manager's draft is never visible to the employee.
- A manager (direct or indirect) sees the team's goals and submitted self reviews.
- HR sees everything, but HR does not write review content and does not calibrate their own.
- Nobody sees who wrote a 360 answer.
"""

from __future__ import annotations

from collections.abc import Collection

from app.platform.identity.permissions import Permission, Principal


def is_hr(p: Principal) -> bool:
    return p.has(Permission.PERFORMANCE_MANAGE)


def is_self(p: Principal, employee_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == employee_id


def in_chain(p: Principal, manager_chain: Collection[int]) -> bool:
    """True when the caller is a direct or indirect manager of the person."""
    return p.employee_id is not None and p.employee_id in manager_chain


def can_see_person(p: Principal, employee_id: int, manager_chain: Collection[int]) -> bool:
    return is_self(p, employee_id) or in_chain(p, manager_chain) or is_hr(p)


# --- Goals -------------------------------------------------------------------------


def goal_visible(
    p: Principal, owner_kind: str, owner_employee_id: int | None, manager_chain: Collection[int]
) -> bool:
    """Company and department goals are shared with everyone. Personal goals are not."""
    if owner_kind != "person" or owner_employee_id is None:
        return True
    return can_see_person(p, owner_employee_id, manager_chain)


def deny_goal_create(
    p: Principal,
    owner_kind: str,
    owner_employee_id: int | None,
    department_head_id: int | None,
    manager_chain: Collection[int],
) -> str | None:
    """Person goals: yourself or someone you manage. Company: HR. Department: HR or its head."""
    if owner_kind == "company":
        return None if is_hr(p) else "company_goal_hr_only"
    if owner_kind == "department":
        if is_hr(p) or (department_head_id is not None and is_self(p, department_head_id)):
            return None
        return "department_goal_head_only"
    if owner_employee_id is None:
        return "no_owner"
    if is_self(p, owner_employee_id) or in_chain(p, manager_chain):
        return None
    return "goal_for_other_person"


def deny_goal_edit(
    p: Principal,
    owner_kind: str,
    owner_employee_id: int | None,
    department_head_id: int | None,
    manager_chain: Collection[int],
) -> str | None:
    """The owner, the owner's managers and HR may edit. Company goals need HR."""
    if is_hr(p):
        return None
    if owner_kind == "company":
        return "company_goal_hr_only"
    if owner_kind == "department":
        if department_head_id is not None and is_self(p, department_head_id):
            return None
        return "department_goal_head_only"
    if owner_employee_id is not None and (
        is_self(p, owner_employee_id) or in_chain(p, manager_chain)
    ):
        return None
    return "goal_not_yours"


def deny_checkin(
    p: Principal,
    owner_kind: str,
    owner_employee_id: int | None,
    department_head_id: int | None,
    manager_chain: Collection[int],
) -> str | None:
    """Check-ins come from the owner or the owner's manager. HR can only read person goals."""
    if owner_kind == "person":
        if owner_employee_id is not None and (
            is_self(p, owner_employee_id) or in_chain(p, manager_chain)
        ):
            return None
        return "checkin_not_owner_or_manager"
    return deny_goal_edit(p, owner_kind, owner_employee_id, department_head_id, manager_chain)


# --- Reviews -----------------------------------------------------------------------


def deny_manager_review(
    p: Principal, employee_id: int, manager_chain: Collection[int]
) -> str | None:
    """A manager reviews people below them, never themself."""
    if is_self(p, employee_id):
        return "self_review"
    if not in_chain(p, manager_chain):
        return "not_a_report"
    return None


def can_read_self_review(
    p: Principal, employee_id: int, manager_chain: Collection[int], submitted: bool
) -> bool:
    """The author always reads it. Managers and HR read it once it is submitted."""
    if is_self(p, employee_id):
        return True
    return submitted and (in_chain(p, manager_chain) or is_hr(p))


def can_read_manager_review(
    p: Principal, employee_id: int, manager_chain: Collection[int], released: bool
) -> bool:
    """The employee reads the manager review only after release."""
    if is_self(p, employee_id):
        return released
    return in_chain(p, manager_chain) or is_hr(p)


def can_read_result(
    p: Principal, employee_id: int, manager_chain: Collection[int], released: bool
) -> bool:
    """The final rating: the employee after release, managers and HR at any time."""
    return can_read_manager_review(p, employee_id, manager_chain, released)


def deny_calibration(p: Principal, employee_id: int) -> str | None:
    """HR calibrates other people's ratings, never their own."""
    if is_self(p, employee_id):
        return "self_calibration"
    return None


# --- 360 feedback ------------------------------------------------------------------


def deny_feedback_request(
    p: Principal, subject_id: int, manager_chain: Collection[int]
) -> str | None:
    """You ask for feedback on yourself, or on a person you manage."""
    if is_self(p, subject_id) or in_chain(p, manager_chain):
        return None
    return "feedback_subject_not_yours"


def deny_feedback_summary(
    p: Principal, subject_id: int, manager_chain: Collection[int], released: bool
) -> str | None:
    """The subject reads their summary after release. Managers and HR read it once the
    feedback phase has closed (the service checks the phase)."""
    if is_self(p, subject_id):
        return None if released else "summary_not_released"
    if in_chain(p, manager_chain) or is_hr(p):
        return None
    return "summary_not_yours"
