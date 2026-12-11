"""Core HR port: the interface other modules use to read workforce data (Ports & Adapters).

Consumers depend on this Protocol and the DTOs, never on ORM models, so the synthetic
adapter can be replaced by a real HRIS integration without changing them (QAS-MOD-1).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from app.platform.identity.permissions import Principal


@dataclass(frozen=True)
class DepartmentDTO:
    id: int
    name: str
    code: str
    head_employee_id: int | None


@dataclass(frozen=True)
class EmployeeDTO:
    id: int
    employee_number: str
    first_name: str
    last_name: str
    work_email: str
    job_title: str
    department_id: int
    department_name: str
    manager_id: int | None
    location: str
    # Restricted personal fields (privacy class "restricted", see DATA_DICTIONARY.md).
    hire_date: date
    employment_type: str
    birth_date: date
    phone: str
    home_city: str


@dataclass(frozen=True)
class CompensationDTO:
    employee_id: int
    currency: str
    annual_base: Decimal
    bonus_target_pct: Decimal
    pay_grade: str
    effective_from: date


@dataclass(frozen=True)
class LeaveBalanceDTO:
    employee_id: int
    leave_type: str
    year: int
    entitled_days: Decimal
    used_days: Decimal

    @property
    def remaining_days(self) -> Decimal:
        return self.entitled_days - self.used_days


class CoreHRDirectory(Protocol):
    def search(
        self, *, query: str | None, department_id: int | None, limit: int, offset: int
    ) -> tuple[list[EmployeeDTO], int]: ...

    def get(self, employee_id: int) -> EmployeeDTO | None: ...

    def get_many(self, employee_ids: Iterable[int]) -> list[EmployeeDTO]:
        """Same as ``get`` for each id (terminated included), unknown ids left out."""
        ...

    def reports_of(self, manager_employee_id: int) -> frozenset[int]:
        """All direct and indirect reports of a manager."""
        ...

    def compensation(self, employee_id: int) -> CompensationDTO | None: ...

    def leave_balances(self, employee_id: int, year: int) -> list[LeaveBalanceDTO]: ...

    def departments(self) -> list[DepartmentDTO]: ...


class InsufficientLeave(Exception):
    """Raised by a LeaveLedger when a booking would exceed the remaining balance."""


class LeaveLedger(Protocol):
    """Write port: the only way another module may change Core HR leave data.

    Module 4 calls it when a leave request is finally approved, inside the same
    transaction as the workflow transition, so both commit or neither does.

    With ``start_date`` and ``end_date`` the booking also becomes an absence record, so the
    time module and People Analytics see the days (sick leave counts as unplanned absence).
    Both are optional: a caller without dates only changes the balance, as before.
    """

    def book(
        self,
        employee_id: int,
        leave_type: str,
        year: int,
        days: Decimal,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> LeaveBalanceDTO: ...


# --- Leave requests (FR-TIME-009): Module 1 owns the contract, Module 4 fills it ---
# Module 1 gives employees and managers their own leave-request endpoints, but the request
# record, the approval routing, the balance check and the ledger booking stay in Module 4's
# workflow engine, so there is one approval engine and one booking path. Module 1 may not
# import Module 4, so the contract lives here and the adapter lives in
# ``experience/workflows/adapters.py`` (dependency inversion, ADR-012; wired in container.py).
#
# Module 1 applies its own rule first (own request, team scope, HR, no self-approval). The
# engine then applies its rules as well (assignee of the open step, balance, transitions),
# and its errors (404, 409, 422, audited 403) pass through unchanged.


@dataclass(frozen=True)
class LeaveRequestDTO:
    id: int
    requester_user_id: int
    requester_employee_id: int | None
    requester_name: str
    leave_type: str
    start_date: date
    end_date: date
    days: Decimal  # working days the request books when approved
    note: str | None
    state: str  # submitted | pending_approval | approved | rejected | cancelled | ...
    created_at: datetime
    updated_at: datetime
    waiting_on: str | None  # name of the open approval step
    decision_note: str | None  # comment of the latest decided step
    can_decide: bool  # the engine would let the actor decide the open step now


class LeaveRequests(Protocol):
    def create_request(
        self,
        actor: Principal,
        *,
        leave_type: str,
        start_date: date,
        end_date: date,
        note: str | None,
        idempotency_key: str,
    ) -> tuple[LeaveRequestDTO, bool]:
        """(request, created). A repeated key with the same body returns the first request."""
        ...

    def by_idempotency_key(self, actor: Principal, key: str) -> LeaveRequestDTO | None:
        """The actor's leave request created earlier with this key, if any."""
        ...

    def list_own(self, actor: Principal) -> list[LeaveRequestDTO]: ...

    def get(self, actor: Principal, request_id: int) -> LeaveRequestDTO | None:
        """Any leave request by id (no access check: the caller applies its own policy)."""
        ...

    def cancel(self, actor: Principal, request_id: int, reason: str | None) -> LeaveRequestDTO: ...

    def list_for_approver(
        self, actor: Principal, requester_employee_ids: frozenset[int] | None
    ) -> list[LeaveRequestDTO]:
        """Requests waiting for a decision, from these employees (None: everyone), never
        the actor's own."""
        ...

    def decide(
        self, actor: Principal, request_id: int, *, approve: bool, note: str | None
    ) -> LeaveRequestDTO: ...


# --- Module 1 ports offered to other modules (MODULE1_PLAN.md section 8) ---
# Contracts only. Each owning work package writes the SQL adapter in its sub-package.
# Ports carry no authorization: the consuming module applies its own permission and policy.


@dataclass(frozen=True)
class DepartmentNodeDTO:
    id: int
    code: str
    name: str
    parent_id: int | None
    head_employee_id: int | None


@dataclass(frozen=True)
class PositionDTO:
    id: int
    code: str
    title: str
    department_id: int
    pay_grade: str
    budgeted_fte: Decimal
    status: str  # active | frozen | closed


@dataclass(frozen=True)
class HeadcountDTO:
    department_id: int
    budgeted_fte: Decimal
    filled_fte: Decimal
    open_fte: Decimal


@dataclass(frozen=True)
class EmployeeFactDTO:
    """Analytics-safe fields only: no names, birth date, phone or city."""

    employee_id: int
    department_id: int
    position_id: int | None
    pay_grade: str | None
    employment_type: str
    hire_date: date
    termination_date: date | None
    status: str


@dataclass(frozen=True)
class JobEventDTO:
    employee_id: int
    effective_date: date
    change_type: str  # hire | promotion | transfer | title_change | manager_change | termination
    department_id: int


@dataclass(frozen=True)
class QualificationDTO:
    employee_id: int
    kind: str
    title: str
    awarded_on: date
    expires_on: date | None


@dataclass(frozen=True)
class AbsenceFactDTO:
    employee_id: int
    department_id: int
    kind: str
    start_date: date
    end_date: date
    days: Decimal


@dataclass(frozen=True)
class OvertimeFactDTO:
    employee_id: int
    department_id: int
    iso_year: int
    iso_week: int
    overtime_minutes: int


@dataclass(frozen=True)
class DepartmentPayTotalsDTO:
    """Aggregates of one approved run. Never per-employee pay."""

    period: str
    department_id: int
    headcount: int
    total_gross: Decimal
    total_net: Decimal
    total_employer_cost: Decimal


@dataclass(frozen=True)
class HireCommand:
    first_name: str
    last_name: str
    work_email: str
    job_title: str
    department_id: int
    manager_id: int | None
    position_id: int | None
    location: str
    employment_type: str
    contract_type: str
    start_date: date
    end_date: date | None


class OrgDirectory(Protocol):
    def department_tree(self) -> list[DepartmentNodeDTO]: ...

    def positions(self, *, department_id: int | None, status: str | None) -> list[PositionDTO]: ...

    def manager_chain(self, employee_id: int) -> list[int]:
        """Manager ids, nearest manager first."""
        ...

    def headcount(self, as_of: date) -> list[HeadcountDTO]: ...


class EmployeeLifecycle(Protocol):
    """Write port for Module 2 (hire from recruiting, offboarding).

    Runs the same service code as the HR endpoints and writes the same audit events.
    """

    def hire(self, cmd: HireCommand, *, actor_user_id: int) -> EmployeeDTO: ...

    def terminate(self, employee_id: int, on: date, reason: str, *, actor_user_id: int) -> None: ...


@dataclass(frozen=True)
class JobMoveCommand:
    """An internal move decided in Module 2 (promotion or lateral move)."""

    employee_id: int
    effective_date: date
    job_title: str
    department_id: int
    manager_id: int | None
    position_id: int | None
    promotion: bool
    note: str  # kept on the job-history rows, e.g. "Internal move (application 42)"


class JobMoves(Protocol):
    """Write port for Module 2: applies an approved internal move to the employee record.

    Runs the HRIS job-change rules (active employee, known department, no reporting loop,
    effective date not before the hire date and not in the future) and writes one
    job-history row per changed job field plus the same audit event as an HR edit.
    The caller makes the call once per move; this port does not deduplicate.
    """

    def apply(self, cmd: JobMoveCommand, *, actor_user_id: int) -> list[str]:
        """The job-history change types written ([] when nothing changed)."""
        ...


class QualificationDirectory(Protocol):
    def qualifications(self, employee_id: int) -> list[QualificationDTO]: ...


class WorkforceFacts(Protocol):
    """Read port for Module 3 analytics."""

    def employees_as_of(self, as_of: date) -> list[EmployeeFactDTO]: ...

    def job_events(self, start: date, end: date) -> list[JobEventDTO]: ...


class TimeFacts(Protocol):
    def absences(self, start: date, end: date) -> list[AbsenceFactDTO]: ...

    def overtime(self, start: date, end: date) -> list[OvertimeFactDTO]: ...

    def leave_usage(self, year: int) -> list[LeaveBalanceDTO]: ...


class PayrollTotals(Protocol):
    def department_totals(self, period: str) -> list[DepartmentPayTotalsDTO]:
        """Returns [] when the period has no approved run."""
        ...


# --- Ports Module 3 needs from Module 1 (MODULE3_PLAN.md section 8.2) ---
# Bulk reads only. No names, birth dates, home city or raw salary (ADR-012).


@dataclass(frozen=True)
class EmploymentSpellDTO:
    employee_id: int
    department_id: int
    manager_id: int | None
    hire_date: date
    termination_date: date | None
    termination_type: str | None  # voluntary | involuntary
    fte: Decimal  # 1.0 full time, 0.5 part time, 1.0 contractor
    pay_grade: str


# Age bands for the attrition fairness audit (FR-ATTR-009). Only the band leaves Module 1:
# the birth date itself never reaches Module 3.
AGE_BANDS: tuple[str, ...] = ("Under 30", "30 to 44", "45 or older")


class EmploymentHistory(Protocol):
    def spells(self, *, start: date, end: date) -> list[EmploymentSpellDTO]:
        """Every spell that overlaps [start, end], leavers included."""
        ...

    def age_bands(self, *, as_of: date) -> dict[int, str]:
        """Age band (one of ``AGE_BANDS``) of each person, as a protected-group audit input.

        Age is taken on ``as_of``, or on the last day of employment for someone who left
        earlier. A person whose birth date is missing, a placeholder or implausible is left
        out, so no band is ever invented. For the fairness audit only: never a model feature.
        """
        ...


@dataclass(frozen=True)
class MonthlyAbsenceDTO:
    employee_id: int
    month: date  # first day of the month
    planned_days: Decimal  # annual leave and other booked leave
    unplanned_days: Decimal  # sickness and other unplanned absence


class AbsenceRecords(Protocol):
    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]: ...


@dataclass(frozen=True)
class CostCellDTO:
    month: date
    department_id: int
    pay_grade: str
    headcount: int
    monthly_cost: Decimal  # sum of annual_base / 12 * (1 + bonus_target_pct / 100)


@dataclass(frozen=True)
class PayFeatureDTO:
    employee_id: int
    compa_ratio: float  # pay / grade midpoint
    months_since_pay_change: int


class PayrollAggregates(Protocol):
    """Keeps raw pay inside Core HR. Module 3 receives sums and ratios only."""

    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]: ...

    def pay_features(
        self, *, as_of: date, employee_ids: Iterable[int]
    ) -> dict[int, PayFeatureDTO]: ...


# --- Benefits of one person (FR-AI-001: HR Copilot answers "which benefits do I have?") ---
# Module 4 reads the asker's own benefit enrolments through this port. It carries no
# authorization: the consumer passes the employee id of the signed-in person only.


@dataclass(frozen=True)
class BenefitDTO:
    employee_id: int
    plan_code: str
    plan_name: str
    kind: str  # meal | transport | health | pension
    monthly_value: Decimal
    taxable: bool
    start_period: str  # "YYYY-MM"
    end_period: str | None


class BenefitsDirectory(Protocol):
    def active_benefits(self, employee_id: int, period: str) -> list[BenefitDTO]:
        """Enrolments of one employee in active plans that cover ``period`` ("YYYY-MM")."""
        ...
