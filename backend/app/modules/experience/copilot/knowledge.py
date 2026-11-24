"""Policy visibility rules (pure domain; FR-AI-004)."""

from __future__ import annotations

from app.platform.identity.permissions import Principal, Role

VISIBILITY: dict[str, frozenset[Role]] = {
    "all": frozenset({Role.EMPLOYEE, Role.MANAGER, Role.HR_SPECIALIST, Role.HR_ADMIN}),
    "managers": frozenset({Role.MANAGER, Role.HR_SPECIALIST, Role.HR_ADMIN}),
    "hr": frozenset({Role.HR_SPECIALIST, Role.HR_ADMIN}),
}
CATEGORIES = ("leave", "payroll", "benefits", "workplace", "onboarding", "conduct", "management")


def visible_levels(p: Principal) -> list[str]:
    return [level for level, roles in VISIBILITY.items() if p.role in roles]


def can_read(p: Principal, visibility: str) -> bool:
    return p.role in VISIBILITY.get(visibility, frozenset())
