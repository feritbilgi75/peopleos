"""Module 2 career: resource policy (pure domain logic, no web framework or ORM).

Each function returns ``None`` when the caller may act, or a short reason code for the
``access.denied`` audit row. The route still checks the coarse permission first.

Who may do what:
- A person: career paths, their own target, internal openings and their own applications.
  Never potential flags or succession plans, not even their own.
- A manager (``career:team``): potential suggestions and nominations for the reporting line.
- HR (``career:manage``): paths, decisions on nominations, critical positions and succession,
  and applying an internal hire to the employee record (never their own).
"""

from __future__ import annotations

from app.platform.identity.permissions import Permission, Principal

OUT_OF_SCOPE = "out_of_scope"
SELF_NOMINATION = "self_nomination"
SELF_REVIEW = "self_review"  # the nominator tries to decide the nomination
SELF_APPROVAL = "self_approval"  # the nominee tries to decide their own nomination
HIRING_MANAGER = "hiring_manager"
SELF_SUCCESSOR = "self_successor"
NO_EMPLOYEE_RECORD = "no_employee_record"
NOT_NOMINATOR = "not_nominator"
NOT_HR = "not_hr"
SELF_MOVE = "self_move"  # HR tries to apply their own internal move


def is_self(p: Principal, employee_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == employee_id


def is_hr(p: Principal) -> bool:
    return p.has(Permission.CAREER_MANAGE)


def nominate_denial(p: Principal, employee_id: int, team_ids: frozenset[int]) -> str | None:
    """Put a person forward as high potential: a report, or anyone for HR. Never yourself."""
    if is_self(p, employee_id):
        return SELF_NOMINATION
    if is_hr(p) or employee_id in team_ids:
        return None
    return OUT_OF_SCOPE


def view_nomination_denial(p: Principal, employee_id: int, team_ids: frozenset[int]) -> str | None:
    if is_self(p, employee_id):
        return SELF_NOMINATION
    if is_hr(p) or employee_id in team_ids:
        return None
    return OUT_OF_SCOPE


def decide_denial(p: Principal, employee_id: int, nominator_user_id: int) -> str | None:
    """Confirm or decline a nomination. Not the nominator, and not the person nominated."""
    if p.user_id == nominator_user_id:
        return SELF_REVIEW
    if is_self(p, employee_id):
        return SELF_APPROVAL
    return None


def withdraw_denial(p: Principal, nominator_user_id: int) -> str | None:
    """The nominator withdraws their own nomination. HR may withdraw any."""
    if p.user_id == nominator_user_id or is_hr(p):
        return None
    return NOT_NOMINATOR


def apply_denial(p: Principal, hiring_manager_employee_id: int) -> str | None:
    """Apply for an internal opening. Not for a requisition you are the hiring manager of."""
    if p.employee_id is None:
        return NO_EMPLOYEE_RECORD
    if p.employee_id == hiring_manager_employee_id:
        return HIRING_MANAGER
    return None


def successor_denial(p: Principal, employee_id: int) -> str | None:
    """HR does not put themselves on a succession list."""
    return SELF_SUCCESSOR if is_self(p, employee_id) else None


def move_denial(p: Principal, employee_id: int) -> str | None:
    """Apply an internal hire to the employee record: HR only, never your own move."""
    if not is_hr(p):
        return NOT_HR
    if is_self(p, employee_id):
        return SELF_MOVE
    return None
