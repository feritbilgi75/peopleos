"""Module 3 skills and talent intelligence: fictional demo targets in ``pa_skill_target``.

Every value here is a demo value, not a real HR decision. Each department gets targets for
the three skills most of its people already hold, so the gap list has something to show.
Rules: own tables only, other modules through ``ports``; use ``rng`` only, so the
existing seed values stay the same.
"""

from __future__ import annotations

import random
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.analytics.skills.gaps import SkillTarget
from app.modules.analytics.skills.repository import SkillTargetRepository
from app.modules.analytics.skills.supply import SUPPLY_LEVEL

if TYPE_CHECKING:
    from app.container import Ports

SEED_USER_ID = 0  # no account: the rows come from the seed
TARGETS_PER_DEPARTMENT = 3
SHARES = (50, 60, 70, 80)
LEVELS = (3, 3, 4)


def seed_skills(db: Session, rng: random.Random, ports: Ports) -> int:
    """Write demo targets once. Returns the number of rows written."""
    repo = SkillTargetRepository(db)
    if repo.count():
        return 0
    try:
        directory = ports.core_hr(db)
        skills = ports.skills(db)
        people, _ = directory.search(query=None, department_id=None, limit=100_000, offset=0)
        profiles = skills.profiles(e.id for e in people)
        now = datetime.now(UTC)
        written = 0
        for dept in sorted(directory.departments(), key=lambda d: d.id):
            members = [e.id for e in people if e.department_id == dept.id]
            held: Counter[str] = Counter()
            for m in members:
                for key, level in profiles.get(m, {}).items():
                    if level >= SUPPLY_LEVEL:
                        held[key] += 1
            top = sorted(held, key=lambda k: (-held[k], k))[:TARGETS_PER_DEPARTMENT]
            targets = [
                SkillTarget(key, rng.choice(LEVELS), Decimal(rng.choice(SHARES))) for key in top
            ]
            written += repo.replace(dept.id, targets, user_id=SEED_USER_ID, now=now)
        return written
    except NotImplementedError:
        return 0  # a Module 1 or 2 adapter is not built yet
