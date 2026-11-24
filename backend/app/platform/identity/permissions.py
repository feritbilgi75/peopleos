"""Role-based access control model (pure domain: no framework imports).

The matrix below is the single source of truth for coarse-grained permissions; it is
mirrored in docs/security/PERMISSION_MATRIX.md. Resource-level rules (self, team) live
in the owning module's policy (e.g. app.modules.core_hr.policy).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    HR_SPECIALIST = "hr_specialist"
    HR_ADMIN = "hr_admin"
    SYSTEM_ADMIN = "system_admin"
    AUDITOR = "auditor"


class Permission(StrEnum):
    DIRECTORY_READ = "directory:read"
    EMPLOYEE_READ_TEAM = "employee:read:team"
    EMPLOYEE_READ_ALL = "employee:read:all"
    COMPENSATION_READ_ALL = "compensation:read:all"
    AUDIT_READ = "audit:read"
    SYSTEM_METRICS_READ = "system:metrics:read"
    # Module 4 — HR experience & automation
    EXPERIENCE_USE = "experience:use"  # Copilot, own requests, surveys, recognition
    WORKFLOW_APPROVE = "workflow:approve"
    WORKFLOW_READ_ALL = "workflow:read:all"
    WORKFLOW_ADMIN = "workflow:admin"  # workflow builder (definitions)
    POLICY_MANAGE = "policy:manage"  # policy knowledge base
    TALENT_RECOMMEND = "talent:recommend"  # decision support for team / all
    TALENT_CONFIGURE = "talent:configure"  # role requirements
    ENGAGEMENT_REPORT = "engagement:report"  # aggregate results (min group size)
    ENGAGEMENT_MANAGE = "engagement:manage"  # create surveys, read feedback inbox


_WORKFORCE = frozenset({Permission.DIRECTORY_READ, Permission.EXPERIENCE_USE})
_HR = _WORKFORCE | {
    Permission.EMPLOYEE_READ_ALL,
    Permission.COMPENSATION_READ_ALL,
    Permission.WORKFLOW_APPROVE,
    Permission.WORKFLOW_READ_ALL,
    Permission.POLICY_MANAGE,
    Permission.TALENT_RECOMMEND,
    Permission.ENGAGEMENT_REPORT,
    Permission.ENGAGEMENT_MANAGE,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.EMPLOYEE: _WORKFORCE,
    Role.MANAGER: _WORKFORCE
    | {
        Permission.EMPLOYEE_READ_TEAM,
        Permission.WORKFLOW_APPROVE,
        Permission.TALENT_RECOMMEND,
        Permission.ENGAGEMENT_REPORT,
    },
    Role.HR_SPECIALIST: frozenset(_HR),
    Role.HR_ADMIN: frozenset(_HR | {Permission.WORKFLOW_ADMIN, Permission.TALENT_CONFIGURE}),
    # Least privilege: operators run the platform but do not read HR content.
    Role.SYSTEM_ADMIN: frozenset({Permission.SYSTEM_METRICS_READ}),
    Role.AUDITOR: frozenset({Permission.AUDIT_READ}),
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


@dataclass(frozen=True)
class Principal:
    """The authenticated caller, as seen by application services."""

    user_id: int
    email: str
    display_name: str
    role: Role
    employee_id: int | None
    session_id: int

    @property
    def permissions(self) -> frozenset[Permission]:
        return permissions_for(self.role)

    def has(self, permission: Permission) -> bool:
        return permission in self.permissions
