"""Module 3 attrition prediction: demo model for the seeded company.

The seed runs a real training on the leaver history from the Module 1 and 2 ports, the
same code as the API. If test AUC reaches the floor, it activates the run and scores the
people employed today. No model values are made up.

While the Module 1 and 2 adapters are still stubs they raise ``NotImplementedError``;
then there is no history and the seed does nothing. The same happens when there are
fewer than 50 voluntary leavers (for example the small test seed). ``rng`` is unused:
training is deterministic (seed 411 inside ``ml.py``).
"""

from __future__ import annotations

import random
from contextlib import suppress
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.core.exceptions import Conflict
from app.modules.analytics.attrition.repository import AttritionRepository
from app.modules.analytics.attrition.service import (
    AttritionService,
    NotEnoughData,
    Sources,
)
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role

if TYPE_CHECKING:
    from app.container import Ports

MIN_GROUP_SIZE = 5  # same as the default survey_min_group_size
SEED_ACTOR = Principal(
    user_id=0,
    email="seed@peopleos.example",
    display_name="Demo seed",
    role=Role.HR_ADMIN,
    employee_id=None,
    session_id=0,
)


def seed_attrition(db: Session, rng: random.Random, ports: Ports) -> int | None:
    """Train once and activate when the run passes the AUC floor. Returns the run id."""
    if AttritionRepository(db).runs():
        return None  # already seeded
    clock = SystemClock()
    svc = AttritionService(
        db,
        Sources.from_ports(ports, db),
        AuditService(db, clock),
        clock,
        RequestMeta(),
        MIN_GROUP_SIZE,
    )
    try:
        run = svc.train(SEED_ACTOR)
    except (NotImplementedError, NotEnoughData):
        return None  # no leaver history yet
    with suppress(Conflict):  # AUC below the floor: the run stays a candidate, as in the UI
        svc.activate(SEED_ACTOR, run.id)
    return run.id
