"""Shared helpers for the skills tests (no tests here; the name keeps it in the WP-3d file set).

The container's Module 3 ports are swapped for ``tests/analytics/fakes.py``. The ``RoleMatcher``
stays the real Module 4 adapter, reading the ``xp_role_requirement`` table, because the
tests must prove it gives Module 4's own numbers. Its levels come from the fake skills port.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.modules.analytics.models import PaSkillTarget
from app.modules.experience.decision.adapters import SqlRoleMatcher
from app.modules.experience.decision.models import XpRoleRequirement
from app.modules.experience.ports import RoleDTO
from tests.analytics.fakes import ROLES, FakePorts, SyntheticWorkforce
from tests.conftest import Ctx


@functools.cache
def workforce() -> SyntheticWorkforce:
    return SyntheticWorkforce()


def install_roles(ctx: Ctx, roles: tuple[RoleDTO, ...] = ROLES) -> None:
    """Make ``roles`` the only active role profiles; drop the seeded targets."""
    with ctx.db() as db, db.begin():
        db.execute(update(XpRoleRequirement).values(is_active=False))
        db.execute(delete(PaSkillTarget))
        for r in roles:
            db.add(
                XpRoleRequirement(
                    key=r.key,
                    title=r.title,
                    description="test role",
                    skills=[{"skill_key": k, "level": lvl, "weight": w} for k, lvl, w in r.skills],
                    is_active=True,
                    updated_at=ctx.clock.now(),
                )
            )


@contextmanager
def fake_ports(ctx: Ctx, skills: Any = None) -> Iterator[FakePorts]:
    """Swap the Module 3 sources for the fakes. ``skills`` replaces the fake skills port."""
    fakes = FakePorts(workforce())
    directory = skills if skills is not None else fakes.skills
    container = ctx.client.app.state.container
    original = container.ports
    ports = fakes.ports()
    skills_factory: Callable[[Session], Any] = lambda _db: directory  # noqa: E731
    ports.skills = skills_factory
    ports.role_matcher = lambda db: SqlRoleMatcher(db, directory)
    container.ports = ports
    try:
        yield fakes
    finally:
        container.ports = original
