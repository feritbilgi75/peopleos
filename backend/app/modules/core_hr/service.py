"""Directory application service: applies the access policy to data read via the port."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.clock import Clock
from app.core.exceptions import NotFound, PermissionDenied
from app.modules.core_hr import policy
from app.modules.core_hr.ports import (
    CompensationDTO,
    CoreHRDirectory,
    DepartmentDTO,
    EmployeeDTO,
    LeaveBalanceDTO,
)
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Permission, Principal


@dataclass(frozen=True)
class ProfileResult:
    employee: EmployeeDTO
    view: policy.ProfileView
    relationship: str


class AccessDeniedAudited(PermissionDenied):
    """Raised after an ``access.denied`` audit row has been written; the API layer
    commits the transaction before returning the 403 so the evidence is kept."""


class DirectoryService:
    def __init__(
        self, port: CoreHRDirectory, audit: AuditService, clock: Clock, meta: RequestMeta
    ) -> None:
        self._port = port
        self._audit = audit
        self._clock = clock
        self._meta = meta

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.EMPLOYEE_READ_TEAM):
            return frozenset()
        return self._port.reports_of(p.employee_id)

    def _deny(self, p: Principal, target: str, reason: str) -> AccessDeniedAudited:
        self._audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details={"reason": reason},
        )
        return AccessDeniedAudited("You do not have access to this resource.")

    def search(
        self,
        p: Principal,
        *,
        query: str | None,
        department_id: int | None,
        limit: int,
        offset: int,
    ) -> tuple[list[EmployeeDTO], int]:
        return self._port.search(
            query=query, department_id=department_id, limit=limit, offset=offset
        )

    def profile(self, p: Principal, employee_id: int) -> ProfileResult:
        emp = self._port.get(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        team = self._team(p)
        return ProfileResult(
            emp,
            policy.profile_view(p, employee_id, team),
            policy.relationship(p, employee_id, team),
        )

    def compensation(self, p: Principal, employee_id: int) -> CompensationDTO:
        if self._port.get(employee_id) is None:
            raise NotFound("Employee not found.")
        if not policy.can_read_compensation(p, employee_id):
            raise self._deny(p, f"employee:{employee_id}:compensation", "not_self_or_hr")
        comp = self._port.compensation(employee_id)
        if comp is None:
            raise NotFound("No compensation record.")
        if p.employee_id != employee_id:
            self._audit.record(
                AuditEventType.SENSITIVE_READ,
                AuditOutcome.SUCCESS,
                actor_user_id=p.user_id,
                actor_label=p.email,
                target=f"employee:{employee_id}:compensation",
                meta=self._meta,
            )
        return comp

    def leave(self, p: Principal, employee_id: int) -> list[LeaveBalanceDTO]:
        if self._port.get(employee_id) is None:
            raise NotFound("Employee not found.")
        if not policy.can_read_leave(p, employee_id, self._team(p)):
            raise self._deny(p, f"employee:{employee_id}:leave", "not_self_team_or_hr")
        return self._port.leave_balances(employee_id, self._clock.now().year)

    def departments(self) -> list[DepartmentDTO]:
        return self._port.departments()
