"""Module 3 demo data entry point, called once from ``app/seed.py``.

Runs after Modules 1, 2 and 4 are seeded. Each slice gets its own generator.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.analytics.attrition.seed import seed_attrition
from app.modules.analytics.dashboard.seed import seed_dashboard, seed_output
from app.modules.analytics.planning.seed import seed_planning
from app.modules.analytics.skills.seed import seed_skills

if TYPE_CHECKING:
    from app.container import Ports


def seed_analytics(db: Session, ports: Ports) -> None:
    seed_dashboard(db, random.Random(4141), ports)  # noqa: S311 - demo data, not security
    seed_output(db, random.Random(4145), ports)  # noqa: S311 - demo work output, not security
    seed_planning(db, random.Random(4142), ports)  # noqa: S311
    seed_attrition(db, random.Random(4143), ports)  # noqa: S311
    seed_skills(db, random.Random(4144), ports)  # noqa: S311
