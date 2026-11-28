"""Module 2 learning: resource policy (pure domain logic, no web framework or ORM).

Each function returns ``None`` when the caller may act, or a short reason code for the
``access.denied`` audit row. The route still checks the coarse permission first.

Who may do what:
- A person: their own plan and skills.
- A manager (``learning:team``): the whole reporting line below them.
- HR (``learning:manage``): everyone.
"""

from __future__ import annotations

from app.platform.identity.permissions import Permission, Principal

OUT_OF_SCOPE = "out_of_scope"
SELF_COMPLETION = "self_completion"
NOT_SELF = "not_self"
SELF_AS_MANAGER = "self_manager_assessment"
NEEDS_TEAM_PERMISSION = "missing_team_permission"


def is_self(p: Principal, target_id: int) -> bool:
    return p.employee_id is not None and p.employee_id == target_id


def is_hr(p: Principal) -> bool:
    return p.has(Permission.LEARNING_MANAGE)


def in_line(p: Principal, target_id: int, team_ids: frozenset[int]) -> bool:
    return p.has(Permission.LEARNING_TEAM) and target_id in team_ids


def view_denial(p: Principal, target_id: int, team_ids: frozenset[int]) -> str | None:
    """Read skills, gaps, suggestions, enrolments or certifications of one person."""
    if is_self(p, target_id) or is_hr(p) or in_line(p, target_id, team_ids):
        return None
    return OUT_OF_SCOPE


def enrol_denial(p: Principal, target_id: int, team_ids: frozenset[int]) -> str | None:
    """Enrol, or withdraw, a person: themself, their manager line, or HR."""
    return view_denial(p, target_id, team_ids)


def complete_denial(p: Principal, target_id: int, team_ids: frozenset[int]) -> str | None:
    """Mark an enrolment completed. Nobody completes their own, HR included."""
    if is_self(p, target_id):
        return SELF_COMPLETION
    if is_hr(p) or in_line(p, target_id, team_ids):
        return None
    return OUT_OF_SCOPE


def assess_denial(
    p: Principal, target_id: int, team_ids: frozenset[int], source: str
) -> str | None:
    """Write a competency assessment. Only ``self`` and ``manager`` come from a person."""
    if source == "self":
        return None if is_self(p, target_id) else NOT_SELF
    if source != "manager":
        return OUT_OF_SCOPE
    if not p.has(Permission.LEARNING_TEAM):
        return NEEDS_TEAM_PERMISSION
    if is_self(p, target_id):
        return SELF_AS_MANAGER
    if is_hr(p) or target_id in team_ids:
        return None
    return OUT_OF_SCOPE
