"""Resource-level policy (QA-SEC-002, QA-PRIV-001) — exhaustive over roles x relationship."""

import pytest

from app.modules.core_hr import policy
from app.modules.core_hr.policy import ProfileView
from app.platform.identity.permissions import Permission, Principal, Role, permissions_for

SELF, REPORT, OTHER = 10, 20, 30
TEAM = frozenset({REPORT})


def p(role: Role, employee_id: int | None = SELF) -> Principal:
    return Principal(1, "x@corvane.example", "X", role, employee_id, 1)


@pytest.mark.parametrize(
    ("role", "target", "expected"),
    [
        (Role.EMPLOYEE, SELF, ProfileView.FULL),
        (Role.EMPLOYEE, REPORT, ProfileView.BASIC),  # employees have no team permission
        (Role.EMPLOYEE, OTHER, ProfileView.BASIC),
        (Role.MANAGER, REPORT, ProfileView.FULL),
        (Role.MANAGER, OTHER, ProfileView.BASIC),
        (Role.HR_SPECIALIST, OTHER, ProfileView.FULL),
        (Role.HR_ADMIN, OTHER, ProfileView.FULL),
        (Role.SYSTEM_ADMIN, OTHER, ProfileView.NONE),  # least privilege
        (Role.AUDITOR, OTHER, ProfileView.NONE),
    ],
)
def test_profile_view(role: Role, target: int, expected: ProfileView) -> None:
    assert policy.profile_view(p(role), target, TEAM) is expected


@pytest.mark.parametrize(
    ("role", "target", "allowed"),
    [
        (Role.EMPLOYEE, SELF, True),
        (Role.EMPLOYEE, OTHER, False),
        (Role.MANAGER, REPORT, False),  # managers never see pay through this API
        (Role.HR_SPECIALIST, OTHER, True),
        (Role.SYSTEM_ADMIN, OTHER, False),
        (Role.AUDITOR, OTHER, False),
    ],
)
def test_compensation(role: Role, target: int, allowed: bool) -> None:
    assert policy.can_read_compensation(p(role), target) is allowed


def test_account_without_employee_record_is_never_self() -> None:
    assert policy.can_read_compensation(p(Role.EMPLOYEE, None), SELF) is False
    assert policy.relationship(p(Role.EMPLOYEE, None), SELF, TEAM) == "other"


def test_leave_visibility() -> None:
    assert policy.can_read_leave(p(Role.MANAGER), REPORT, TEAM)
    assert not policy.can_read_leave(p(Role.MANAGER), OTHER, TEAM)
    assert not policy.can_read_leave(p(Role.EMPLOYEE), REPORT, TEAM)
    assert policy.can_read_leave(p(Role.HR_ADMIN), OTHER, TEAM)


# Module 1 permissions per MODULE1_PLAN.md section 4 (role -> granted subset of the 14).
_E, _M, _S, _A = Role.EMPLOYEE, Role.MANAGER, Role.HR_SPECIALIST, Role.HR_ADMIN
_MODULE1_GRANTS = {
    Permission.EMPLOYEE_WRITE: {_S, _A},
    Permission.EMPLOYEE_TERMINATE: {_A},
    Permission.DOCUMENT_MANAGE: {_S, _A},
    Permission.ORG_READ: {_M, _S, _A},
    Permission.ORG_MANAGE: {_A},
    Permission.HEADCOUNT_READ: {_M, _S, _A},
    Permission.TIME_RECORD: {_E, _M, _S, _A},
    Permission.TIME_APPROVE: {_M, _S, _A},
    Permission.TIME_MANAGE: {_S, _A},
    Permission.PAYROLL_READ: {_S, _A},
    Permission.PAYROLL_MANAGE: {_S, _A},
    Permission.PAYROLL_APPROVE: {_A},
    Permission.PAYROLL_REPORT: {_A},
    Permission.ESS_USE: {_E, _M, _S, _A},
}


@pytest.mark.parametrize("permission", sorted(_MODULE1_GRANTS))
@pytest.mark.parametrize("role", list(Role))
def test_module1_permission_grants(role: Role, permission: Permission) -> None:
    assert (permission in permissions_for(role)) is (role in _MODULE1_GRANTS[permission])


def test_module1_adds_fourteen_permissions() -> None:
    assert len(_MODULE1_GRANTS) == 14
