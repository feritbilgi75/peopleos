"""Module 2 demo data entry point, called once from ``app/seed.py``.

Each slice gets its own generator, so slices never shift each other's values
and the existing seed (``Random(411)``) stays identical.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.talent.career.seed import seed_career
from app.modules.talent.learning.seed import seed_learning
from app.modules.talent.lifecycle.seed import seed_lifecycle
from app.modules.talent.performance.seed import seed_performance
from app.modules.talent.recruiting.seed import seed_recruiting

if TYPE_CHECKING:
    from app.container import Ports


def seed_talent(db: Session, ports: Ports) -> None:
    seed_recruiting(db, random.Random(4131), ports)  # noqa: S311 - demo data, not security
    seed_lifecycle(db, random.Random(4132), ports)  # noqa: S311
    seed_performance(db, random.Random(4133), ports)  # noqa: S311
    seed_learning(db, random.Random(4134), ports)  # noqa: S311
    seed_career(db, random.Random(4135), ports)  # noqa: S311
