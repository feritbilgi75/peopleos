"""Core HR port: the interface other modules use to read workforce data (Ports & Adapters).

Consumers depend on this Protocol and the DTOs, never on ORM models, so the synthetic
adapter can be replaced by a real HRIS integration without changing them (QAS-MOD-1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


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
    """

    def book(
        self, employee_id: int, leave_type: str, year: int, days: Decimal
    ) -> LeaveBalanceDTO: ...
