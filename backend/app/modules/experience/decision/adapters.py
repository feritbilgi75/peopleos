"""Module 4 adapter for the ``RoleMatcher`` port (MODULE3_PLAN.md section 8.4, ADR-012).

Module 3 asks for role requirements and match scores here, so its pages show the same number
as Module 4's ``/talent`` page. The score comes from ``scoring.make_scorer``, the function
``DecisionService.match`` uses. Nothing in Module 4 changed: this file only reads.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFound
from app.modules.experience.decision import scoring
from app.modules.experience.decision.models import XpRoleRequirement
from app.modules.experience.ports import RoleDTO
from app.modules.talent.ports import SkillsDirectory


class SqlRoleMatcher:
    def __init__(self, db: Session, skills: SkillsDirectory) -> None:
        self._db = db
        self._skills = skills

    def _active(self) -> Select[tuple[XpRoleRequirement]]:
        return select(XpRoleRequirement).where(XpRoleRequirement.is_active.is_(True))

    def roles(self) -> list[RoleDTO]:
        rows = self._db.execute(self._active().order_by(XpRoleRequirement.title)).scalars()
        return [
            RoleDTO(
                r.key,
                r.title,
                tuple((s["skill_key"], int(s["level"]), int(s["weight"])) for s in r.skills),
            )
            for r in rows
        ]

    def scores(self, role_key: str, employee_ids: Iterable[int]) -> dict[int, float]:
        role = self._db.execute(
            self._active().where(XpRoleRequirement.key == role_key)
        ).scalar_one_or_none()
        if role is None:
            raise NotFound("Role profile not found.")
        ids = list(dict.fromkeys(employee_ids))
        scorer = scoring.make_scorer(
            [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role.skills]
        )
        profiles = self._skills.profiles(ids)
        return {i: scorer(profiles.get(i, {})) for i in ids}
