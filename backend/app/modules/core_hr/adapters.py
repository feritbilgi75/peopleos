"""SQL adapter implementing the CoreHRDirectory port over the synthetic ``hr_`` tables."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee, HrLeaveBalance
from app.modules.core_hr.ports import (
    CompensationDTO,
    DepartmentDTO,
    EmployeeDTO,
    InsufficientLeave,
    LeaveBalanceDTO,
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
        q = self._base().where(HrEmployee.status != "terminated")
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
        return [self._to_dto(e, d) for e, d in rows], int(total)

    def get(self, employee_id: int) -> EmployeeDTO | None:
        row = self._db.execute(self._base().where(HrEmployee.id == employee_id)).first()
        return self._to_dto(row[0], row[1]) if row else None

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
    def __init__(self, db: Session) -> None:
        self._db = db

    def book(self, employee_id: int, leave_type: str, year: int, days: Decimal) -> LeaveBalanceDTO:
        row = self._db.execute(
            select(HrLeaveBalance)
            .where(
                HrLeaveBalance.employee_id == employee_id,
                HrLeaveBalance.leave_type == leave_type,
                HrLeaveBalance.year == year,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None or row.used_days + days > row.entitled_days:
            raise InsufficientLeave(leave_type)
        row.used_days = row.used_days + days
        self._db.flush()
        return LeaveBalanceDTO(
            row.employee_id, row.leave_type, row.year, row.entitled_days, row.used_days
        )
