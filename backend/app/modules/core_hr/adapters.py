"""SQL adapter implementing the CoreHRDirectory port over the synthetic ``hr_`` tables."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import cast

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.core_hr.attendance.models import HrAbsence
from app.modules.core_hr.attendance.repository import LeaveBalanceStore, TimeRepository
from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee, HrLeaveBalance
from app.modules.core_hr.ports import (
    CompensationDTO,
    DepartmentDTO,
    EmployeeDTO,
    LeaveBalanceDTO,
)

# The ``hr_employee`` columns ``SqlCoreHRDirectory._to_dto`` reads (keep the two in step).
_DTO_COLUMNS = (
    HrEmployee.id,
    HrEmployee.employee_number,
    HrEmployee.first_name,
    HrEmployee.last_name,
    HrEmployee.work_email,
    HrEmployee.job_title,
    HrEmployee.department_id,
    HrEmployee.manager_id,
    HrEmployee.location,
    HrEmployee.hire_date,
    HrEmployee.employment_type,
    HrEmployee.birth_date,
    HrEmployee.phone,
    HrEmployee.home_city,
)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SqlCoreHRDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def _base(self) -> Select[HrEmployee, str]:
        return select(HrEmployee, HrDepartment.name).join(
            HrDepartment, HrDepartment.id == HrEmployee.department_id
        )

    @staticmethod
    def _to_dto(e: HrEmployee, dept_name: str) -> EmployeeDTO:
        return EmployeeDTO(
            id=e.id,
            employee_number=e.employee_number,
            first_name=e.first_name,
            last_name=e.last_name,
            work_email=e.work_email,
            job_title=e.job_title,
            department_id=e.department_id,
            department_name=dept_name,
            manager_id=e.manager_id,
            location=e.location,
            hire_date=e.hire_date,
            employment_type=e.employment_type,
            birth_date=e.birth_date,
            phone=e.phone,
            home_city=e.home_city,
        )

    def search(
        self, *, query: str | None, department_id: int | None, limit: int, offset: int
    ) -> tuple[list[EmployeeDTO], int]:
        # Terminated employees drop out of search; get() still returns them (plan section 2.1).
        # Columns, not ORM objects (QA-PERF-004): the rows carry the same attribute names, so
        # ``_to_dto`` builds the same DTOs at less than half the cost for 5,000 people.
        q = (
            select(*_DTO_COLUMNS, HrDepartment.name.label("department_name"))
            .join(HrDepartment, HrDepartment.id == HrEmployee.department_id)
            .where(HrEmployee.status != "terminated")
        )
        if query:
            like = f"%{_escape_like(query.strip().lower())}%"
            full_name = func.lower(HrEmployee.first_name + " " + HrEmployee.last_name)
            q = q.where(
                or_(
                    full_name.like(like, escape="\\"),
                    func.lower(HrEmployee.job_title).like(like, escape="\\"),
                )
            )
        if department_id is not None:
            q = q.where(HrEmployee.department_id == department_id)
        total = self._db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = self._db.execute(
            q.order_by(HrEmployee.last_name, HrEmployee.first_name, HrEmployee.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._to_dto(cast(HrEmployee, r), r.department_name) for r in rows], int(total)

    def get(self, employee_id: int) -> EmployeeDTO | None:
        row = self._db.execute(self._base().where(HrEmployee.id == employee_id)).first()
        return self._to_dto(row[0], row[1]) if row else None

    def get_many(self, employee_ids: Iterable[int]) -> list[EmployeeDTO]:
        """``get`` for many ids in one read per 500: found people, in the order asked."""
        ids = list(dict.fromkeys(employee_ids))
        found: dict[int, EmployeeDTO] = {}
        for i in range(0, len(ids), 500):
            q = (
                select(*_DTO_COLUMNS, HrDepartment.name.label("department_name"))
                .join(HrDepartment, HrDepartment.id == HrEmployee.department_id)
                .where(HrEmployee.id.in_(ids[i : i + 500]))
            )
            for r in self._db.execute(q):
                found[r.id] = self._to_dto(cast(HrEmployee, r), r.department_name)
        return [found[i] for i in ids if i in found]

    def reports_of(self, manager_employee_id: int) -> frozenset[int]:
        # Breadth-first walk of the reporting tree; depth is bounded by org height.
        found: set[int] = set()
        frontier = {manager_employee_id}
        while frontier:
            children = (
                set(
                    self._db.execute(
                        select(HrEmployee.id).where(HrEmployee.manager_id.in_(frontier))
                    ).scalars()
                )
                - found
            )
            found |= children
            frontier = children
        return frozenset(found)

    def compensation(self, employee_id: int) -> CompensationDTO | None:
        c = self._db.get(HrCompensation, employee_id)
        if c is None:
            return None
        return CompensationDTO(
            employee_id=c.employee_id,
            currency=c.currency,
            annual_base=c.annual_base,
            bonus_target_pct=c.bonus_target_pct,
            pay_grade=c.pay_grade,
            effective_from=c.effective_from,
        )

    def leave_balances(self, employee_id: int, year: int) -> list[LeaveBalanceDTO]:
        rows = self._db.execute(
            select(HrLeaveBalance)
            .where(HrLeaveBalance.employee_id == employee_id, HrLeaveBalance.year == year)
            .order_by(HrLeaveBalance.leave_type)
        ).scalars()
        return [
            LeaveBalanceDTO(r.employee_id, r.leave_type, r.year, r.entitled_days, r.used_days)
            for r in rows
        ]

    def departments(self) -> list[DepartmentDTO]:
        rows = self._db.execute(select(HrDepartment).order_by(HrDepartment.name)).scalars()
        return [DepartmentDTO(d.id, d.name, d.code, d.head_employee_id) for d in rows]


class SqlLeaveLedger:
    """Books approved leave. Keeps ``hr_leave_balance`` as the balance of record and appends one
    ``hr_leave_entry`` line (source ``workflow``) in the same transaction (MODULE1_PLAN 2.1.3)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def book(
        self,
        employee_id: int,
        leave_type: str,
        year: int,
        days: Decimal,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> LeaveBalanceDTO:
        row = LeaveBalanceStore(self._db).consume(
            employee_id, leave_type, year, days, source="workflow"
        )
        if start_date is not None and end_date is not None and days > 0:
            self._record_absence(employee_id, leave_type, days, start_date, end_date)
        return LeaveBalanceDTO(
            row.employee_id, row.leave_type, row.year, row.entitled_days, row.used_days
        )

    def _record_absence(
        self, employee_id: int, leave_type: str, days: Decimal, start: date, end: date
    ) -> None:
        """One ``hr_absence`` row for the booked days. Sick leave is unplanned absence, other
        leave is planned (``leave``). Skipped when HR already recorded an absence on those days,
        so the same days are never counted twice."""
        repo = TimeRepository(self._db)
        if end < start or repo.overlapping_absence(employee_id, start, end):
            return
        repo.add_absence(
            HrAbsence(
                employee_id=employee_id,
                kind="sick" if leave_type == "sick" else "leave",
                start_date=start,
                end_date=end,
                days=days,
                note="Booked from an approved leave request",
                recorded_by_user_id=None,
                recorded_at=SystemClock().now(),
            )
        )
