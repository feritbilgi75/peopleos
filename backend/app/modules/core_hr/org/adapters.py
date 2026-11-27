"""SQL adapter for the OrgDirectory port. Skeleton: WP-1b implements every method.

Wired in ``app/container.py``. Nothing calls it until WP-1b lands.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.core_hr.ports import DepartmentNodeDTO, HeadcountDTO, PositionDTO

_TODO = "Not built yet: WP-1b (MODULE1_PLAN.md section 3.2)"


class SqlOrgDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def department_tree(self) -> list[DepartmentNodeDTO]:
        raise NotImplementedError(_TODO)

    def positions(self, *, department_id: int | None, status: str | None) -> list[PositionDTO]:
        raise NotImplementedError(_TODO)

    def manager_chain(self, employee_id: int) -> list[int]:
        raise NotImplementedError(_TODO)

    def headcount(self, as_of: date) -> list[HeadcountDTO]:
        raise NotImplementedError(_TODO)
