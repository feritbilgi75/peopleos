"""Module 1 organisation and positions: fictional demo data.

``seed_org`` creates a budget of positions for every department, a CEO position, and puts two
support departments under Operations. ``assign_positions`` runs after the HRIS seed: it puts
every active employee on a position of their own department and raises each budget to cover
the people on it, plus one open vacancy. Then headcount shows real numbers.

Consistency (pinned by ``tests/core_hr/test_core_columns.py``): the position's department is
the employee's department, filled FTE never exceeds the budget, no cycles, and nobody sits on
a frozen position. A position holds at most ``GROUP_FTE`` people; larger groups get more
positions with the same title, because the budget column allows 50 FTE at most.

Rules: own tables only, other modules through ``ports``; use ``rng`` only, so the
existing seed values stay the same.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.core_hr.org import domain
from app.modules.core_hr.org.models import HrPosition

if TYPE_CHECKING:
    from app.container import Ports

# (title, pay grade, budget range in FTE); the head reports to the CEO, the lead to the head
_ROLE_TEMPLATE = [
    ("Head of {dept}", "E5", (1, 1)),
    ("Team Lead, {dept}", "E4", (1, 3)),
    ("Senior Specialist, {dept}", "E3", (2, 6)),
    ("Specialist, {dept}", "E2", (3, 10)),
    ("Associate, {dept}", "E1", (1, 5)),
]
CEO_POSITION_CODE = "OPS-00"  # the CEO sits in Operations in the base seed
# These support departments are sub-departments of Operations.
SUB_DEPARTMENTS = {"SUP": "OPS", "ITS": "OPS"}
GROUP_FTE = Decimal(40)  # people per position, below the 50 FTE budget limit
RECENT_HIRE = date(2023, 1, 1)  # hired from here on: Associate instead of Specialist


def seed_org(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    now = SystemClock().now()
    depts = db.execute(select(HrDepartment).order_by(HrDepartment.code)).scalars().all()
    ceo = HrPosition(
        code=CEO_POSITION_CODE,
        title="Chief Executive Officer",
        department_id=next(d.id for d in depts if d.code == "OPS"),
        pay_grade="E5",
        budgeted_fte=Decimal(1),
        reports_to_position_id=None,
        status="active",
        created_at=now,
    )
    db.add(ceo)
    db.flush()
    for index, dept in enumerate(depts):
        head: HrPosition | None = None
        lead: HrPosition | None = None
        for n, (title, grade, (low, high)) in enumerate(_ROLE_TEMPLATE, start=1):
            parent = ceo if n == 1 else (head if n == 2 else lead)
            row = HrPosition(
                code=f"{dept.code}-{n:02d}",
                title=title.format(dept=dept.name),
                department_id=dept.id,
                pay_grade=grade,
                budgeted_fte=Decimal(rng.randint(low, high)),
                reports_to_position_id=parent.id if parent else None,
                status="active",
                created_at=now,
            )
            db.add(row)
            db.flush()
            if n == 1:
                head = row
            elif n == 2:
                lead = row
        # A hiring freeze in every second department keeps the status pills meaningful.
        if index % 2 == 0:
            row.status = "frozen"
    by_code = {d.code: d for d in depts}
    for child, parent_code in SUB_DEPARTMENTS.items():
        if child in by_code and parent_code in by_code:
            by_code[child].parent_id = by_code[parent_code].id
    db.flush()


def _slot(title: str, hired: date) -> int:
    """Which role of the template a job title belongs to (1 head ... 5 associate)."""
    if title.startswith(("Head of", "Chief")):
        return 1
    if "Lead" in title or title == "Engineering Manager":
        return 2
    if title.startswith("Senior"):
        return 3
    return 5 if hired >= RECENT_HIRE else 4


def assign_positions(db: Session) -> None:
    """Put every active employee without a position on one, and size the budgets.

    Deterministic and idempotent: people who already have a position stay as they are.
    """
    positions = {p.code: p for p in db.execute(select(HrPosition)).scalars()}
    depts = {d.id: d for d in db.execute(select(HrDepartment)).scalars()}
    now = SystemClock().now()
    people = db.execute(
        select(HrEmployee)
        .where(HrEmployee.position_id.is_(None), HrEmployee.status != "terminated")
        .order_by(HrEmployee.id)
    ).scalars()
    groups: dict[tuple[int, int], list[HrEmployee]] = defaultdict(list)
    for e in people:
        if e.job_title == "Chief Executive Officer":
            groups[(positions[CEO_POSITION_CODE].department_id, 0)].append(e)
            continue
        slot = _slot(e.job_title, e.hire_date)
        dept = depts[e.department_id]
        base = positions.get(f"{dept.code}-{slot:02d}")
        if base is not None and base.status != "active":
            slot = 4  # nobody is put on a frozen position
        groups[(e.department_id, slot)].append(e)

    updates: list[dict[str, int]] = []  # bulk update rows: primary key and new position
    for (dept_id, slot), members in sorted(groups.items()):
        code = CEO_POSITION_CODE if slot == 0 else f"{depts[dept_id].code}-{slot:02d}"
        base = positions[code]
        cap = Decimal(1) if slot in (0, 1) else GROUP_FTE
        chunks: list[tuple[list[HrEmployee], Decimal]] = [([], Decimal(0))]
        for e in members:
            fte = domain.fte_of(e.employment_type)
            current, used = chunks[-1]
            if current and used + fte > cap:
                chunks.append(([], Decimal(0)))
                current, used = chunks[-1]
            current.append(e)
            chunks[-1] = (current, used + fte)
        for k, (chunk, used) in enumerate(chunks, start=1):
            position = base
            if k > 1:
                position = HrPosition(
                    code=f"{base.code}-{k}",
                    title=f"{base.title} ({k})",
                    department_id=base.department_id,
                    pay_grade=base.pay_grade,
                    budgeted_fte=Decimal(1),
                    reports_to_position_id=base.reports_to_position_id,
                    status=base.status,
                    created_at=now,
                )
                db.add(position)
                db.flush()
            open_seat = 0 if slot in (0, 1) else 1  # one vacancy keeps headcount meaningful
            filled = Decimal(math.ceil(used))
            position.budgeted_fte = max(
                position.budgeted_fte if k == 1 else Decimal(0), filled + open_seat
            )
            updates.extend({"id": e.id, "position_id": position.id} for e in chunk)
    db.flush()
    if updates:
        db.execute(update(HrEmployee), updates)
    db.flush()
