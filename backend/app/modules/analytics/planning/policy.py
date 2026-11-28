"""Module 3 planning: resource policy (pure; MODULE3_PLAN.md sections 3.2, 3.5 and 4).

The role permission (``require(...)`` in the API) is the first gate. These rules are the
second one. They never look at the database.

| What                         | Rule                                                        |
|------------------------------|-------------------------------------------------------------|
| Forecast preview, list, read | ``analytics:read:all``                                      |
| Pay-based forecast target    | also ``analytics:cost:read`` (``labour_cost``)              |
| Save a forecast              | ``analytics:plan`` and ``analytics:read:all``               |
| Scenarios: simulate and view | ``analytics:read:all`` and ``analytics:cost:read``          |
| Scenarios: save, re-run      | ``analytics:plan`` and ``analytics:cost:read``              |
| Scenarios: change, delete    | ``analytics:plan``, and the owner or an HR admin            |
"""

from __future__ import annotations

from app.platform.identity.permissions import Permission, Role

COST_TARGETS = frozenset({"labour_cost"})


def can_forecast(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_READ_ALL in perms


def can_save_forecast(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_PLAN in perms and can_forecast(perms)


def can_read_cost(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_COST_READ in perms


def can_forecast_target(perms: frozenset[Permission], target: str) -> bool:
    return can_forecast(perms) and (target not in COST_TARGETS or can_read_cost(perms))


def can_view_scenarios(perms: frozenset[Permission]) -> bool:
    return can_forecast(perms) and can_read_cost(perms)


def can_save_scenario(perms: frozenset[Permission]) -> bool:
    return Permission.ANALYTICS_PLAN in perms and can_read_cost(perms)


def can_change_scenario(
    perms: frozenset[Permission], role: Role, user_id: int, owner_user_id: int
) -> bool:
    """Owner or HR admin may change or delete. Everyone else with read rights may only view."""
    return Permission.ANALYTICS_PLAN in perms and (
        role == Role.HR_ADMIN or user_id == owner_user_id
    )
