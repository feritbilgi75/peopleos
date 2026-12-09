"""Module 3 adapter for Module 4's ``StaffingSignals`` port (FR-DECISION-008, ADR-012).

Module 4 may not import Module 3, so Module 4 owns the contract (``experience/ports.py``) and
this file fills it with the same maths as the skill gaps page: ``skill_gap`` over
``skill_supply``, with ``suppress_cells`` hiding departments under ``k`` people. It only reads.
"""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from math import ceil

from sqlalchemy.orm import Session

from app.modules.analytics.domain import suppress_cells
from app.modules.analytics.skills.gaps import shortage_key, skill_gap
from app.modules.analytics.skills.repository import SkillTargetRepository
from app.modules.analytics.skills.supply import skill_supply
from app.modules.core_hr.ports import CoreHRDirectory
from app.modules.experience.ports import SkillPositionDTO, StaffingPictureDTO
from app.modules.talent.ports import SkillsDirectory

PAGE = 5000


class SqlStaffingSignals:
    def __init__(self, db: Session, directory: CoreHRDirectory, skills: SkillsDirectory) -> None:
        self._repo = SkillTargetRepository(db)
        self._dir = directory
        self._skills = skills

    def _members(self) -> dict[int, list[int]]:
        by_dept: dict[int, list[int]] = defaultdict(list)
        seen = 0
        while True:
            page, total = self._dir.search(query=None, department_id=None, limit=PAGE, offset=seen)
            for e in page:
                by_dept[e.department_id].append(e.id)
            seen += len(page)
            if not page or seen >= total:
                return dict(by_dept)

    def skill_picture(self, *, min_group_size: int) -> StaffingPictureDTO:
        members = self._members()
        hidden, _ = suppress_cells(
            {d: len(ids) for d, ids in members.items()}, min_group_size, total_shown=False
        )
        shown = {d: ids for d, ids in members.items() if d not in hidden}
        profiles = self._skills.profiles(m for ids in shown.values() for m in ids)
        rows = []
        for dept, target in self._repo.list():
            if dept not in shown:
                continue
            gap = skill_gap(target, skill_supply(target.skill_key, shown[dept], profiles))
            need = ceil(Fraction(target.target_share) * gap.headcount / 100)
            rows.append(
                (
                    shortage_key(gap),
                    dept,
                    SkillPositionDTO(
                        department_id=dept,
                        skill_key=gap.skill_key,
                        target_level=gap.target_level,
                        headcount=gap.headcount,
                        holders=gap.holders,
                        need=need,
                        people_short=gap.people_short,
                        gap_pp=gap.gap_pp,
                        critical=gap.critical,
                    ),
                )
            )
        rows.sort(key=lambda r: (r[0], r[1]))
        return StaffingPictureDTO(
            min_group_size=min_group_size,
            positions=tuple(r[2] for r in rows),
            visible_department_ids=frozenset(shown),
            hidden_departments=len(hidden),
        )
