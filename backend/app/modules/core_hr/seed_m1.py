"""Module 1 demo data entry point, called once from ``app/seed.py``.

Each slice gets its own generator, so slices never shift each other's values
and the existing seed (``Random(411)``) stays identical.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.core_hr.attendance.seed import seed_attendance
from app.modules.core_hr.hris.seed import seed_hris
from app.modules.core_hr.org.seed import assign_positions, seed_org
from app.modules.core_hr.payroll.seed import seed_payroll

if TYPE_CHECKING:
    from app.container import Ports


def seed_core_hr(db: Session, ports: Ports) -> None:
    seed_org(db, random.Random(4121), ports)  # noqa: S311 - demo data, not security
    seed_hris(db, random.Random(4122), ports)  # noqa: S311
    assign_positions(db)  # after HRIS: the history adds and removes people first
    seed_attendance(db, random.Random(4123), ports)  # noqa: S311
    seed_payroll(db, random.Random(4124), ports)  # noqa: S311
