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
    # Module 1 — Core HR & workforce administration (MODULE1_PLAN.md section 4)
    EMPLOYEE_WRITE = "employee:write"  # hire, edit, contracts, qualifications
    EMPLOYEE_TERMINATE = "employee:terminate"
    DOCUMENT_MANAGE = "document:manage"  # any employee file
    ORG_READ = "org:read"  # positions list
    ORG_MANAGE = "org:manage"  # departments, positions, reporting lines
    HEADCOUNT_READ = "headcount:read"
    TIME_RECORD = "time:record"  # own time, timesheet, flex request
    TIME_APPROVE = "time:approve"  # timesheet and flex decisions, team week
    TIME_MANAGE = "time:manage"  # absences, leave adjustments, entitlement run
    PAYROLL_READ = "payroll:read"
    PAYROLL_MANAGE = "payroll:manage"  # pay changes, benefits, runs, bank changes
    PAYROLL_APPROVE = "payroll:approve"  # four eyes on a run
    PAYROLL_REPORT = "payroll:report"  # statutory summary
    ESS_USE = "ess:use"  # /hr/me/*
    # Module 2 — Talent acquisition & development (MODULE2_PLAN.md section 4)
    RECRUIT_READ = "recruit:read"
    RECRUIT_REQUISITION_CREATE = "recruit:requisition:create"
    RECRUIT_MANAGE = "recruit:manage"
    RECRUIT_INTERVIEW = "recruit:interview"
    RECRUIT_DECIDE = "recruit:decide"  # hiring manager or HR admin
    LIFECYCLE_READ = "lifecycle:read"
    LIFECYCLE_TASK = "lifecycle:task"
    LIFECYCLE_MANAGE = "lifecycle:manage"
    PERFORMANCE_USE = "performance:use"
    PERFORMANCE_REVIEW_TEAM = "performance:review:team"
    PERFORMANCE_MANAGE = "performance:manage"
    LEARNING_USE = "learning:use"
    LEARNING_TEAM = "learning:team"
    LEARNING_MANAGE = "learning:manage"
    CAREER_USE = "career:use"
    CAREER_TEAM = "career:team"
    CAREER_MANAGE = "career:manage"
    # Module 3 — People analytics (MODULE3_PLAN.md section 4)
    ANALYTICS_READ_TEAM = "analytics:read:team"
    ANALYTICS_READ_ALL = "analytics:read:all"
    ANALYTICS_COST_READ = "analytics:cost:read"  # any number derived from pay
    ANALYTICS_PLAN = "analytics:plan"  # save forecasts, scenarios, targets
    ATTRITION_READ = "attrition:read"  # individual risk scores (HR admin only)
    ATTRITION_MODEL_MANAGE = "attrition:model:manage"


_WORKFORCE = frozenset(
    {
        Permission.DIRECTORY_READ,
        Permission.EXPERIENCE_USE,
        Permission.TIME_RECORD,
        Permission.ESS_USE,
        Permission.RECRUIT_INTERVIEW,
        Permission.LIFECYCLE_READ,
        Permission.LIFECYCLE_TASK,
        Permission.PERFORMANCE_USE,
        Permission.LEARNING_USE,
        Permission.CAREER_USE,
    }
)
_HR = _WORKFORCE | {
    Permission.EMPLOYEE_READ_ALL,
    Permission.COMPENSATION_READ_ALL,
    Permission.WORKFLOW_APPROVE,
    Permission.WORKFLOW_READ_ALL,
    Permission.POLICY_MANAGE,
    Permission.TALENT_RECOMMEND,
    Permission.ENGAGEMENT_REPORT,
    Permission.ENGAGEMENT_MANAGE,
    Permission.EMPLOYEE_WRITE,
    Permission.DOCUMENT_MANAGE,
    Permission.ORG_READ,
    Permission.HEADCOUNT_READ,
    Permission.TIME_APPROVE,
    Permission.TIME_MANAGE,
    Permission.PAYROLL_READ,
    Permission.PAYROLL_MANAGE,
    Permission.RECRUIT_READ,
    Permission.RECRUIT_REQUISITION_CREATE,
    Permission.RECRUIT_MANAGE,
    Permission.LIFECYCLE_MANAGE,
    Permission.PERFORMANCE_MANAGE,
    Permission.LEARNING_TEAM,
    Permission.LEARNING_MANAGE,
    Permission.CAREER_TEAM,
    Permission.CAREER_MANAGE,
    Permission.ANALYTICS_READ_ALL,
    Permission.ANALYTICS_COST_READ,
    Permission.ANALYTICS_PLAN,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.EMPLOYEE: _WORKFORCE,
    Role.MANAGER: _WORKFORCE
    | {
        Permission.EMPLOYEE_READ_TEAM,
        Permission.WORKFLOW_APPROVE,
        Permission.TALENT_RECOMMEND,
        Permission.ENGAGEMENT_REPORT,
        Permission.ORG_READ,
        Permission.HEADCOUNT_READ,
        Permission.TIME_APPROVE,
        Permission.RECRUIT_READ,
        Permission.RECRUIT_REQUISITION_CREATE,
        Permission.RECRUIT_DECIDE,
        Permission.PERFORMANCE_REVIEW_TEAM,
        Permission.LEARNING_TEAM,
        Permission.CAREER_TEAM,
        Permission.ANALYTICS_READ_TEAM,
    },
    Role.HR_SPECIALIST: frozenset(_HR),
    Role.HR_ADMIN: frozenset(
        _HR
        | {
            Permission.WORKFLOW_ADMIN,
            Permission.TALENT_CONFIGURE,
            Permission.EMPLOYEE_TERMINATE,
            Permission.ORG_MANAGE,
            Permission.PAYROLL_APPROVE,
            Permission.PAYROLL_REPORT,
            Permission.RECRUIT_DECIDE,
            Permission.ATTRITION_READ,
            Permission.ATTRITION_MODEL_MANAGE,
        }
    ),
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
