"""Module 3 skills: skill gap maths (pure; MODULE3_PLAN.md section 3.4, FR-ANALYTICS-304).

HR sets, per department and skill, a target level and a target share. The actual share is the
part of the group at that level or above. Everything is exact: shares are fractions, and only
the numbers that leave this file are rounded.

- gap (percentage points) = target share - actual share. Positive means a gap.
- people short = ceil(gap x headcount), that is ``ceil(target x n) - holders``, never below 0.
- coverage = actual share / target share, capped at 1. A target of 0 is always covered.
- critical = there is a gap and coverage is below ``CRITICAL_COVERAGE`` (half of the target).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import ceil

from app.modules.analytics.skills.supply import SkillSupply

# Audit event names of this slice (the shared domain file is frozen).
SKILLS_TARGETS_UPDATED = "skills.targets_updated"
SKILLS_MATCHES_VIEWED = "skills.matches_viewed"

CRITICAL_COVERAGE = Fraction(1, 2)


@dataclass(frozen=True)
class SkillTarget:
    skill_key: str
    target_level: int  # 1-5
    target_share: Decimal  # 0-100, percent of the group


@dataclass(frozen=True)
class SkillGap:
    skill_key: str
    target_level: int
    target_share: float
    headcount: int
    holders: int  # people at the target level or above
    actual_share: float  # percent
    gap_pp: float  # target - actual, percentage points
    people_short: int
    coverage: float  # 0-1
    critical: bool


def skill_gap(target: SkillTarget, supply: SkillSupply) -> SkillGap:
    n = supply.headcount
    holders = supply.holders(target.target_level)
    goal = Fraction(target.target_share)
    actual = Fraction(holders, n) * 100 if n else Fraction(0)
    gap = goal - actual
    short = max(0, ceil(goal * n / 100) - holders)
    coverage = Fraction(1) if goal <= 0 else min(Fraction(1), actual / goal)
    return SkillGap(
        skill_key=target.skill_key,
        target_level=target.target_level,
        target_share=float(goal),
        headcount=n,
        holders=holders,
        actual_share=round(float(actual), 1),
        gap_pp=round(float(gap), 1),
        people_short=short,
        coverage=round(float(coverage), 3),
        critical=gap > 0 and coverage < CRITICAL_COVERAGE,
    )


def rank_gaps(gaps: Iterable[SkillGap]) -> list[SkillGap]:
    """Largest shortage first: most people short, then widest gap, then skill key."""
    return sorted(gaps, key=lambda g: (-g.people_short, -g.gap_pp, g.skill_key))
