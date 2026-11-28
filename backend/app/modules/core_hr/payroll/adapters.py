"""SQL adapters for the payroll ports (wired in ``app/container.py``).

Raw pay never leaves Core HR: these return sums and ratios only. Groups of fewer than
``MIN_GROUP_SIZE`` people are never returned on their own (k-anonymity, plan section 8).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.core_hr.models import HrCompensation
from app.modules.core_hr.payroll import calc, domain
from app.modules.core_hr.payroll.models import HrPayChange, HrPayrollRun, HrPayslip
from app.modules.core_hr.payroll.repository import PayrollRepository, latest_effective
from app.modules.core_hr.ports import CostCellDTO, DepartmentPayTotalsDTO, PayFeatureDTO

MIN_GROUP_SIZE = 5
POOLED_GRADE = "other"

# Fictional grade midpoints (annual), the same bands the seed draws pay from.
GRADE_MIDPOINTS: dict[str, Decimal] = {
    "E1": Decimal(540_000),
    "E2": Decimal(780_000),
    "E3": Decimal(1_020_000),
    "E4": Decimal(1_380_000),
    "E5": Decimal(2_100_000),
}


class SqlPayrollTotals:
    def __init__(self, db: Session) -> None:
        self._db = db

    def department_totals(self, period: str) -> list[DepartmentPayTotalsDTO]:
        """Totals per department of the approved run. Departments under k are left out."""
        rows = self._db.execute(
            select(HrPayslip)
            .join(HrPayrollRun, HrPayrollRun.id == HrPayslip.run_id)
            .where(HrPayrollRun.period == period, HrPayrollRun.status == domain.APPROVED)
        ).scalars()
        acc: dict[int, list[Decimal]] = defaultdict(lambda: [Decimal(0)] * 4)
        for s in rows:
            a = acc[s.department_id]
            a[0] += 1
            a[1] += s.gross
            a[2] += s.net
            a[3] += s.employer_cost
        return [
            DepartmentPayTotalsDTO(
                period=period,
                department_id=dept,
                headcount=int(a[0]),
                total_gross=a[1],
                total_net=a[2],
                total_employer_cost=a[3],
            )
            for dept, a in sorted(acc.items())
            if a[0] >= MIN_GROUP_SIZE
        ]


def _months(start: date, end: date) -> list[str]:
    out: list[str] = []
    p = domain.period_of(start)
    last = domain.period_of(end)
    while p <= last:
        out.append(p)
        p = domain.add_months(p, 1)
    return out


def _pool_small_cells(cells: dict[str, list[Decimal]]) -> dict[str, list[Decimal]]:
    """Merge grade cells under k into one pooled cell. Keep merging the next smallest
    cell until the pool reaches k, so subtraction cannot reveal a small group.
    Returns {} when the whole department is under k."""
    if sum(c[0] for c in cells.values()) < MIN_GROUP_SIZE:
        return {}
    ordered = sorted(cells.items(), key=lambda kv: (kv[1][0], kv[0]))
    small = [kv for kv in ordered if kv[1][0] < MIN_GROUP_SIZE]
    if not small:
        return cells
    rest = [kv for kv in ordered if kv[1][0] >= MIN_GROUP_SIZE]
    pool = [Decimal(0), Decimal(0)]
    for _, c in small:
        pool[0] += c[0]
        pool[1] += c[1]
    while pool[0] < MIN_GROUP_SIZE and rest:
        _, c = rest.pop(0)
        pool[0] += c[0]
        pool[1] += c[1]
    out = dict(rest)
    out[POOLED_GRADE] = pool
    return out


class SqlPayrollAggregates:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = PayrollRepository(db)

    def _pay_on(
        self, rows: list[HrPayChange], comp: HrCompensation | None, on: date
    ) -> tuple[Decimal, Decimal, str, date] | None:
        """(annual base, bonus target %, grade, effective from) valid on ``on``."""
        row = latest_effective(rows, on)
        if row is not None:
            return row.annual_base, row.bonus_target_pct, row.pay_grade, row.effective_from
        if comp is not None and not rows and comp.effective_from <= on:
            return comp.annual_base, comp.bonus_target_pct, comp.pay_grade, comp.effective_from
        return None

    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]:
        """Cost per month, department and grade: annual base / 12 * (1 + target %)."""
        pay_rows = self._repo.all_pay_changes()
        comps = self._repo.compensations()
        employees = self._repo.all_employees()
        out: list[CostCellDTO] = []
        for period in _months(start, end):
            first = domain.period_start(period)
            cells: dict[int, dict[str, list[Decimal]]] = defaultdict(
                lambda: defaultdict(lambda: [Decimal(0), Decimal(0)])
            )
            for e in employees:
                if not domain.is_paid_in(e.hire_date, e.termination_date, period):
                    continue
                pay = self._pay_on(pay_rows.get(e.id, []), comps.get(e.id), first)
                if pay is None:
                    continue
                annual, pct, grade, _ = pay
                cell = cells[e.department_id][grade]
                cell[0] += 1
                cell[1] += annual / 12 * (1 + pct / 100)
            for dept in sorted(cells):
                for grade, (n, cost) in sorted(_pool_small_cells(cells[dept]).items()):
                    out.append(CostCellDTO(first, dept, grade, int(n), calc.money(cost)))
        return out

    def pay_features(self, *, as_of: date, employee_ids: Iterable[int]) -> dict[int, PayFeatureDTO]:
        """Ratios only: compa ratio to the grade midpoint and months since the last change."""
        ids = set(employee_ids)
        if not ids:
            return {}
        pay_rows = self._repo.all_pay_changes()
        comps = {
            c.employee_id: c
            for c in self._db.execute(
                select(HrCompensation).where(HrCompensation.employee_id.in_(ids))
            ).scalars()
        }
        out: dict[int, PayFeatureDTO] = {}
        for emp_id in sorted(ids):
            pay = self._pay_on(pay_rows.get(emp_id, []), comps.get(emp_id), as_of)
            if pay is None:
                continue
            annual, _, grade, since = pay
            midpoint = GRADE_MIDPOINTS.get(grade)
            if midpoint is None:
                continue
            months = (as_of.year - since.year) * 12 + (as_of.month - since.month)
            if as_of.day < since.day:
                months -= 1
            out[emp_id] = PayFeatureDTO(
                employee_id=emp_id,
                compa_ratio=round(float(annual / midpoint), 4),
                months_since_pay_change=max(months, 0),
            )
        return out
