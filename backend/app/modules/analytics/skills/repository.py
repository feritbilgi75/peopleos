"""Module 3 skills: ``pa_skill_target`` persistence (infrastructure)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.analytics.models import PaSkillTarget
from app.modules.analytics.skills.gaps import SkillTarget


class SkillTargetRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def count(self) -> int:
        return int(self._db.execute(select(func.count()).select_from(PaSkillTarget)).scalar_one())

    def list(self, department_id: int | None = None) -> list[tuple[int, SkillTarget]]:
        """``(department_id, target)`` rows, for one department or for all of them."""
        q = select(PaSkillTarget).order_by(PaSkillTarget.department_id, PaSkillTarget.skill_key)
        if department_id is not None:
            q = q.where(PaSkillTarget.department_id == department_id)
        return [
            (r.department_id, SkillTarget(r.skill_key, r.target_level, r.target_share))
            for r in self._db.execute(q).scalars()
        ]

    def replace(
        self,
        department_id: int,
        targets: Iterable[SkillTarget],
        *,
        user_id: int,
        now: datetime,
    ) -> int:
        """Make ``targets`` the complete set of one department. Returns how many it holds.

        Existing rows are updated in place and missing ones deleted, so the primary key
        never clashes inside one flush.
        """
        wanted = {t.skill_key: t for t in targets}
        current = {
            r.skill_key: r
            for r in self._db.execute(
                select(PaSkillTarget).where(PaSkillTarget.department_id == department_id)
            ).scalars()
        }
        for key, row in current.items():
            if key not in wanted:
                self._db.delete(row)
        for key, target in wanted.items():
            existing = current.get(key)
            row = existing or PaSkillTarget(department_id=department_id, skill_key=key)
            if existing is None:
                self._db.add(row)
            row.target_level = target.target_level
            row.target_share = target.target_share
            row.updated_at = now
            row.updated_by_user_id = user_id
        self._db.flush()
        return len(wanted)
