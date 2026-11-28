"""Module 3 skills: organisation skill supply (pure; MODULE3_PLAN.md section 3.4).

Supply answers: for one group of people and one skill, how many people are at each level?
The group is a department, or the part of a manager's reporting tree inside one department.
Headcount is the whole group, so a person with no assessed level for the skill still counts
in the denominator. Small-group hiding is done by the service with the shared
``analytics.domain.suppress_cells``; this file only counts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

LEVELS = (1, 2, 3, 4, 5)
SUPPLY_LEVEL = 3  # "supply" means people at this level or above (plan section 3.4)


@dataclass(frozen=True)
class SkillSupply:
    skill_key: str
    headcount: int  # everyone in the group, assessed or not
    counts: tuple[int, int, int, int, int]  # people at level 1, 2, 3, 4, 5

    @property
    def assessed(self) -> int:
        return sum(self.counts)

    def holders(self, level: int = SUPPLY_LEVEL) -> int:
        """People at ``level`` or above."""
        return sum(self.counts[max(level, 1) - 1 :])

    def share(self, level: int = SUPPLY_LEVEL) -> float:
        """Holders as a percentage of headcount, one decimal. Zero for an empty group."""
        if self.headcount == 0:
            return 0.0
        return round(100 * self.holders(level) / self.headcount, 1)

    @property
    def mean_level(self) -> float | None:
        """Mean level of the people who have the skill assessed. ``None`` if nobody has."""
        if self.assessed == 0:
            return None
        total = sum(level * n for level, n in zip(LEVELS, self.counts, strict=True))
        return round(total / self.assessed, 2)


def skill_supply(
    skill_key: str, members: Iterable[int], profiles: Mapping[int, Mapping[str, int]]
) -> SkillSupply:
    """Level distribution of one skill over ``members``. Levels outside 1-5 count as unassessed."""
    ids = list(dict.fromkeys(members))
    counts = [0, 0, 0, 0, 0]
    for member in ids:
        level = int(profiles.get(member, {}).get(skill_key, 0))
        if 1 <= level <= 5:
            counts[level - 1] += 1
    return SkillSupply(skill_key, len(ids), (counts[0], counts[1], counts[2], counts[3], counts[4]))


def supply_by_skill(
    skill_keys: Iterable[str], members: Iterable[int], profiles: Mapping[int, Mapping[str, int]]
) -> dict[str, SkillSupply]:
    ids = list(dict.fromkeys(members))
    return {key: skill_supply(key, ids, profiles) for key in skill_keys}
