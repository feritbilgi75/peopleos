"""Resource-level access policy for workforce data (pure domain logic, QA-SEC-002, QA-PRIV-001).

Decisions are made from the caller's role permissions *and* their relationship to the
target employee (self, reporting line). Kept free of HTTP and SQL so it is unit-tested
exhaustively and reused by any consumer (e.g. a future HR Copilot retrieval step).
"""

from __future__ import annotations

from enum import StrEnum

from app.platform.identity.permissions import Permission, Principal


class ProfileView(StrEnum):
    NONE = "none"
    BASIC = "basic"  # name, title, department, work e-mail, manager, location
    FULL = "full"  # + hire date, employment type, birth date, phone, home city


def relationship(principal: Principal, target_id: int, team_ids: frozenset[int]) -> str:
    if principal.employee_id is not None and principal.employee_id == target_id:
        return "self"
    if target_id in team_ids:
        return "report"
    return "other"


def profile_view(principal: Principal, target_id: int, team_ids: frozenset[int]) -> ProfileView:
    if not principal.has(Permission.DIRECTORY_READ):
        return ProfileView.NONE
    if principal.has(Permission.EMPLOYEE_READ_ALL):
        return ProfileView.FULL
    rel = relationship(principal, target_id, team_ids)
    if rel == "self":
        return ProfileView.FULL
    if rel == "report" and principal.has(Permission.EMPLOYEE_READ_TEAM):
        return ProfileView.FULL
    return ProfileView.BASIC


def can_read_compensation(principal: Principal, target_id: int) -> bool:
    """Only the employee themself or HR. Managers are deliberately excluded."""
    if principal.has(Permission.COMPENSATION_READ_ALL):
        return True
    return principal.employee_id is not None and principal.employee_id == target_id


def can_read_leave(principal: Principal, target_id: int, team_ids: frozenset[int]) -> bool:
    rel = relationship(principal, target_id, team_ids)
    if rel == "self" or principal.has(Permission.EMPLOYEE_READ_ALL):
        return True
    return rel == "report" and principal.has(Permission.EMPLOYEE_READ_TEAM)
