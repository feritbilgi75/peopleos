"""SQL adapter for the OrgDirectory port (MODULE1_PLAN.md section 8).

Wired in ``app/container.py``. The port carries no authorization: the caller applies its own.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.core_hr.org import domain
from app.modules.core_hr.org.repository import OrgRepository
from app.modules.core_hr.ports import DepartmentNodeDTO, HeadcountDTO, PositionDTO


class SqlOrgDirectory:
    def __init__(self, db: Session) -> None:
        self._repo = OrgRepository(db)

    def department_tree(self) -> list[DepartmentNodeDTO]:
        """Departments in tree order (parents before children, siblings by name)."""
        rows = domain.build_tree(self._repo.department_nodes(), {})
        return [
            DepartmentNodeDTO(
                r.node.id, r.node.code, r.node.name, r.node.parent_id, r.node.head_employee_id
            )
            for r in rows
        ]

    def positions(self, *, department_id: int | None, status: str | None) -> list[PositionDTO]:
        return [
            PositionDTO(
                p.id, p.code, p.title, p.department_id, p.pay_grade, p.budgeted_fte, p.status
            )
            for p in self._repo.positions(department_id=department_id, status=status)
        ]

    def manager_chain(self, employee_id: int) -> list[int]:
        return domain.manager_chain(employee_id, self._repo.manager_map())

    def headcount(self, as_of: date) -> list[HeadcountDTO]:
        rows = domain.headcount_summary(
            [d.id for d in self._repo.department_nodes()],
            self._repo.position_facts(),
            self._repo.filled_fte(as_of),
        )
        return [
            HeadcountDTO(r.department_id, r.budgeted_fte, r.filled_fte, r.open_fte) for r in rows
        ]
