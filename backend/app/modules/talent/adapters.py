"""SQL adapter implementing the SkillsDirectory port over the synthetic ``ta_`` tables."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.talent.models import TaCourse, TaEmployeeSkill, TaSkill
from app.modules.talent.ports import CourseDTO, SkillDTO


class SqlSkillsDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def skills(self) -> list[SkillDTO]:
        rows = self._db.execute(select(TaSkill).order_by(TaSkill.category, TaSkill.name)).scalars()
        return [SkillDTO(s.key, s.name, s.category) for s in rows]

    def profile(self, employee_id: int) -> dict[str, int]:
        return self.profiles([employee_id]).get(employee_id, {})

    def profiles(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]:
        ids = list(set(employee_ids))
        out: dict[int, dict[str, int]] = defaultdict(dict)
        # Chunk to stay well below driver parameter limits for large organisations.
        for i in range(0, len(ids), 500):
            # Three columns, not ORM objects: building one object per row took about three
            # times as long for 5,000 people (QA-PERF-004). Same rows, same order.
            rows = self._db.execute(
                select(
                    TaEmployeeSkill.employee_id, TaEmployeeSkill.skill_key, TaEmployeeSkill.level
                ).where(TaEmployeeSkill.employee_id.in_(ids[i : i + 500]))
            )
            for employee_id, skill_key, level in rows:
                out[employee_id][skill_key] = level
        return dict(out)

    def courses(self) -> list[CourseDTO]:
        # Inactive courses stay out of Module 4's suggestions. Seeded courses are active.
        rows = self._db.execute(
            select(TaCourse).where(TaCourse.active.is_(True)).order_by(TaCourse.title)
        ).scalars()
        return [CourseDTO(c.key, c.title, c.skill_key, c.target_level, c.hours) for c in rows]
