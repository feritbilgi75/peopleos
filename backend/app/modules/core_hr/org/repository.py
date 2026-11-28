"""Module 1 organisation and positions: repository (infrastructure, SQLAlchemy only)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, and_, func, not_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import Conflict
from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.core_hr.org import domain
from app.modules.core_hr.org.models import HrPosition


def _is_active_on(as_of: date) -> ColumnElement[bool]:
    """SQL condition: hired by ``as_of`` and not terminated on or before it."""
    terminated_by = and_(
        HrEmployee.status == "terminated",
        or_(HrEmployee.termination_date.is_(None), HrEmployee.termination_date <= as_of),
    )
    return and_(HrEmployee.hire_date <= as_of, not_(terminated_by))


class OrgRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- departments ---------------------------------------------------------------------

    def departments(self) -> list[HrDepartment]:
        return list(self._db.execute(select(HrDepartment).order_by(HrDepartment.name)).scalars())

    def department(self, department_id: int) -> HrDepartment | None:
        return self._db.get(HrDepartment, department_id)

    def department_by_code(self, code: str) -> HrDepartment | None:
        return self._db.execute(
            select(HrDepartment).where(HrDepartment.code == code)
        ).scalar_one_or_none()

    def department_parents(self) -> dict[int, int | None]:
        return {
            i: p for i, p in self._db.execute(select(HrDepartment.id, HrDepartment.parent_id)).all()
        }

    def department_nodes(self) -> list[domain.DeptNode]:
        return [
            domain.DeptNode(d.id, d.code, d.name, d.parent_id, d.head_employee_id)
            for d in self.departments()
        ]

    def add_department(self, code: str, name: str, parent_id: int | None, head: int | None) -> int:
        row = HrDepartment(code=code, name=name, parent_id=parent_id, head_employee_id=head)
        self._flush_unique(row, "code_taken", "This department code is already in use.")
        return row.id

    def headed_department_ids(self, employee_id: int) -> frozenset[int]:
        return frozenset(
            self._db.execute(
                select(HrDepartment.id).where(HrDepartment.head_employee_id == employee_id)
            ).scalars()
        )

    def member_counts(self) -> dict[int, int]:
        """Active people per department (terminated people are not members)."""
        rows = self._db.execute(
            select(HrEmployee.department_id, func.count())
            .where(HrEmployee.status != "terminated")
            .group_by(HrEmployee.department_id)
        ).all()
        return {d: int(n) for d, n in rows}

    # --- employees -----------------------------------------------------------------------

    def employee(self, employee_id: int) -> HrEmployee | None:
        return self._db.get(HrEmployee, employee_id)

    def employees(self, ids: list[int]) -> dict[int, HrEmployee]:
        if not ids:
            return {}
        rows = self._db.execute(select(HrEmployee).where(HrEmployee.id.in_(ids))).scalars()
        return {e.id: e for e in rows}

    def manager_map(self) -> dict[int, int | None]:
        return {i: m for i, m in self._db.execute(select(HrEmployee.id, HrEmployee.manager_id))}

    def direct_reports(self, manager_id: int) -> list[HrEmployee]:
        return list(
            self._db.execute(
                select(HrEmployee)
                .where(HrEmployee.manager_id == manager_id, HrEmployee.status != "terminated")
                .order_by(HrEmployee.last_name, HrEmployee.first_name, HrEmployee.id)
            ).scalars()
        )

    def department_names(self) -> dict[int, str]:
        return {i: n for i, n in self._db.execute(select(HrDepartment.id, HrDepartment.name))}

    # --- positions -----------------------------------------------------------------------

    def positions(self, *, department_id: int | None, status: str | None) -> list[HrPosition]:
        q = select(HrPosition).order_by(HrPosition.code)
        if department_id is not None:
            q = q.where(HrPosition.department_id == department_id)
        if status is not None:
            q = q.where(HrPosition.status == status)
        return list(self._db.execute(q).scalars())

    def position(self, position_id: int, *, lock: bool = False) -> HrPosition | None:
        if lock:
            return self._db.execute(
                select(HrPosition).where(HrPosition.id == position_id).with_for_update()
            ).scalar_one_or_none()
        return self._db.get(HrPosition, position_id)

    def position_by_code(self, code: str) -> HrPosition | None:
        return self._db.execute(
            select(HrPosition).where(HrPosition.code == code)
        ).scalar_one_or_none()

    def position_reports_to(self) -> dict[int, int | None]:
        return {
            i: r
            for i, r in self._db.execute(select(HrPosition.id, HrPosition.reports_to_position_id))
        }

    def add_position(
        self,
        *,
        code: str,
        title: str,
        department_id: int,
        pay_grade: str,
        budgeted_fte: Decimal,
        reports_to_position_id: int | None,
        created_at: datetime,
    ) -> HrPosition:
        row = HrPosition(
            code=code,
            title=title,
            department_id=department_id,
            pay_grade=pay_grade,
            budgeted_fte=budgeted_fte,
            reports_to_position_id=reports_to_position_id,
            status=domain.POSITION_ACTIVE,
            created_at=created_at,
        )
        self._flush_unique(row, "code_taken", "This position code is already in use.")
        return row

    def filled_fte(self, as_of: date, position_id: int | None = None) -> dict[int, Decimal]:
        """Filled FTE per position: people on it who are active on ``as_of``."""
        q = (
            select(HrEmployee.position_id, HrEmployee.employment_type, func.count())
            .where(HrEmployee.position_id.is_not(None), _is_active_on(as_of))
            .group_by(HrEmployee.position_id, HrEmployee.employment_type)
        )
        if position_id is not None:
            q = q.where(HrEmployee.position_id == position_id)
        out: dict[int, Decimal] = defaultdict(Decimal)
        for pos, etype, n in self._db.execute(q).all():
            if pos is not None:
                out[pos] += domain.fte_of(etype) * int(n)
        return dict(out)

    def occupant_count(self, position_id: int) -> int:
        """People on the position who are not terminated."""
        return int(
            self._db.execute(
                select(func.count()).where(
                    HrEmployee.position_id == position_id, HrEmployee.status != "terminated"
                )
            ).scalar_one()
        )

    def position_facts(self) -> list[domain.PositionFact]:
        return [
            domain.PositionFact(p.id, p.department_id, p.budgeted_fte, p.status)
            for p in self.positions(department_id=None, status=None)
        ]

    # --- helpers -------------------------------------------------------------------------

    def flush(self) -> None:
        self._db.flush()

    def _flush_unique(self, row: object, code: str, message: str) -> None:
        """Insert inside a savepoint so a unique race becomes a 409, not a 500."""
        try:
            with self._db.begin_nested():
                self._db.add(row)
                self._db.flush()
        except IntegrityError as exc:
            raise Conflict(message, code=code) from exc
