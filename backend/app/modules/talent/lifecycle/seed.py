"""Module 2 onboarding and offboarding: fictional demo data. Skeleton: WP-2b fills it.

Rules: own tables only, other modules through ``ports``; use ``rng`` only, so the
existing seed values stay the same.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from app.container import Ports


def seed_lifecycle(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point. Empty until WP-2b fills it."""
