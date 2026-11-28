"""Module 2 recruitment and applicant tracking: resource policy (pure domain).

The route checks the coarse permission with ``require(...)``. These functions then answer
"may this person act on this record". Hiding a button is never the guard.

* HR (``recruit:manage``) sees every requisition and every candidate.
* A hiring manager sees requisitions for themselves or their reports, and the candidates of
  the requisitions they are the hiring manager of. No other candidate.
* A panelist sees the summary of an interview they are on, and nothing else.
* An employee who is not a panelist gets nothing.
"""

from __future__ import annotations

from collections.abc import Collection

from app.platform.identity.permissions import Permission, Principal


def is_hr(p: Principal) -> bool:
    return p.has(Permission.RECRUIT_MANAGE)


def is_hiring_manager(p: Principal, hiring_manager_employee_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == hiring_manager_employee_id


def can_raise_for(p: Principal, hiring_manager_employee_id: int, reports: Collection[int]) -> bool:
    """HR may name any hiring manager. A manager may name themselves or one of their reports."""
    if is_hr(p):
        return True
    return is_hiring_manager(p, hiring_manager_employee_id) or hiring_manager_employee_id in reports


def can_see_requisition(
    p: Principal, hiring_manager_employee_id: int, created_by_user_id: int, reports: Collection[int]
) -> bool:
    if is_hr(p):
        return True
    if not p.has(Permission.RECRUIT_READ):
        return False
    return (
        created_by_user_id == p.user_id
        or is_hiring_manager(p, hiring_manager_employee_id)
        or hiring_manager_employee_id in reports
    )


def can_see_applicants(p: Principal, hiring_manager_employee_id: int) -> bool:
    """Applications and candidate profiles of one requisition: HR or its hiring manager."""
    if is_hr(p):
        return True
    return p.has(Permission.RECRUIT_READ) and is_hiring_manager(p, hiring_manager_employee_id)


def can_edit_requisition(p: Principal, created_by_user_id: int) -> bool:
    return p.has(Permission.RECRUIT_REQUISITION_CREATE) and created_by_user_id == p.user_id


def is_self_approval(p: Principal, created_by_user_id: int) -> bool:
    return created_by_user_id == p.user_id


def can_decide(p: Principal, hiring_manager_employee_id: int) -> bool:
    """The hiring manager of the requisition, or HR admin. HR specialists never decide."""
    if not p.has(Permission.RECRUIT_DECIDE):
        return False
    return is_hr(p) or is_hiring_manager(p, hiring_manager_employee_id)


def is_panelist(p: Principal, panelist_employee_ids: Collection[int]) -> bool:
    return p.employee_id is not None and p.employee_id in panelist_employee_ids


def can_read_feedback_of(
    p: Principal, hiring_manager_employee_id: int, panelist_employee_id: int
) -> bool:
    """HR and the hiring manager read all feedback. A panelist reads only their own."""
    if can_see_applicants(p, hiring_manager_employee_id):
        return True
    return p.employee_id is not None and p.employee_id == panelist_employee_id
