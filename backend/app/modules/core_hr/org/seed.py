"""Module 1 organisation and positions: fictional demo data.

Creates a budget of positions for every department. People are not assigned to positions
here: ``tests/core_hr/test_core_columns.py`` pins ``hr_employee.position_id`` to null after
the seed, so HR assigns people through the API or the screen.

Rules: own tables only, other modules through ``ports``; use ``rng`` only, so the
existing seed values stay the same.
"""

from __future__ import annotations

import random
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.core_hr.models import HrDepartment
from app.modules.core_hr.org.models import HrPosition

if TYPE_CHECKING:
    from app.container import Ports

# (title, pay grade, budget range in FTE); the head reports to nobody, the lead to the head
_ROLE_TEMPLATE = [
    ("Head of {dept}", "E5", (1, 1)),
    ("Team Lead, {dept}", "E4", (1, 3)),
    ("Senior Specialist, {dept}", "E3", (2, 6)),
    ("Specialist, {dept}", "E2", (3, 10)),
    ("Associate, {dept}", "E1", (1, 5)),
]


def seed_org(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    now = SystemClock().now()
    depts = db.execute(select(HrDepartment).order_by(HrDepartment.code)).scalars().all()
    for index, dept in enumerate(depts):
        head: HrPosition | None = None
        lead: HrPosition | None = None
        for n, (title, grade, (low, high)) in enumerate(_ROLE_TEMPLATE, start=1):
            parent = None if n == 1 else (head if n == 2 else lead)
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
    db.flush()
