"""SQL adapters for the payroll ports. Skeleton: WP-1d implements every method.

Wired in ``app/container.py``. Nothing calls them until WP-1d lands.
Raw pay never leaves Core HR: these return sums and ratios only.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from sqlalchemy.orm import Session

from app.modules.core_hr.ports import CostCellDTO, DepartmentPayTotalsDTO, PayFeatureDTO

_TODO = "Not built yet: WP-1d (MODULE1_PLAN.md section 3.4)"


class SqlPayrollTotals:
    def __init__(self, db: Session) -> None:
        self._db = db

    def department_totals(self, period: str) -> list[DepartmentPayTotalsDTO]:
        raise NotImplementedError(_TODO)


class SqlPayrollAggregates:
    def __init__(self, db: Session) -> None:
        self._db = db

    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]:
        raise NotImplementedError(_TODO)

    def pay_features(self, *, as_of: date, employee_ids: Iterable[int]) -> dict[int, PayFeatureDTO]:
        raise NotImplementedError(_TODO)
