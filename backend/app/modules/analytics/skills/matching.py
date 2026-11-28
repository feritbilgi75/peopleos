"""Module 3 skills: explainable employee-to-role match (pure; MODULE3_PLAN.md section 3.4).

The match number comes from Module 4 through the ``RoleMatcher`` port, so ``/talent`` and the
Module 3 pages show the same score. Module 3 may not import Module 4 scoring code, so this
file holds a parallel, explainable version: it splits the score into points per skill, finds
the missing skills and picks courses. ``tests/analytics/test_skills_matching.py`` runs both
implementations on random input and requires equal scores. If Module 4 changes its rules,
that test fails first.

Rule (same as Module 4): 100 points are shared out by weight in tenths (largest remainder).
A skill earns its points in proportion to ``min(actual / required, 1)``. Having more than
the required level earns nothing extra.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from app.modules.experience.ports import RoleDTO
from app.modules.talent.ports import CourseDTO

READY_FROM = 80.0  # score of 80 or more: ready now
DEVELOPMENT_FROM = 60.0  # 60 to under 80: ready with development
TOP_MATCHES = 3

READY = "ready"
DEVELOPMENT = "development"
REST = "rest"


@dataclass(frozen=True)
class SkillPoints:
    skill_key: str
    required: int
    actual: int
    weight: int
    max_points: float
    points: float

    @property
    def gap(self) -> int:
        return max(0, self.required - self.actual)


@dataclass(frozen=True)
class RoleMatch:
    role_key: str
    title: str
    score: float  # 0-100
    skills: tuple[SkillPoints, ...]

    @property
    def missing(self) -> tuple[SkillPoints, ...]:
        return tuple(s for s in self.skills if s.gap > 0)


@dataclass(frozen=True)
class CourseHint:
    course: CourseDTO
    skill_key: str
    gap: int  # levels missing for the role


def allocate(weights: Sequence[int]) -> list[float]:
    """Split 100 points by weight in tenths with the largest-remainder rule, so the
    per-skill maxima add up to exactly 100."""
    total = sum(weights)
    raw = [1000 * w / total for w in weights]
    tenths = [int(r) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - tenths[i]), i))
    for i in order[: 1000 - sum(tenths)]:
        tenths[i] += 1
    return [t / 10 for t in tenths]


def explain_match(role: RoleDTO, levels: Mapping[str, int]) -> RoleMatch:
    """Score one person against one role, with points per skill."""
    weights = [weight for _key, _level, weight in role.skills]
    if sum(weights) <= 0:
        return RoleMatch(role.key, role.title, 0.0, ())
    skills = []
    for (key, required, weight), max_points in zip(role.skills, allocate(weights), strict=True):
        actual = int(levels.get(key, 0))
        points = round(max_points * min(actual / required, 1.0), 1) if required > 0 else max_points
        skills.append(SkillPoints(key, required, actual, weight, max_points, points))
    return RoleMatch(
        role.key, role.title, min(round(sum(s.points for s in skills), 1), 100.0), tuple(skills)
    )


def band(score: float) -> str:
    """Bench-strength band of one score."""
    if score >= READY_FROM:
        return READY
    if score >= DEVELOPMENT_FROM:
        return DEVELOPMENT
    return REST


def count_bands(scores: Iterable[float]) -> dict[str, int]:
    counts = {READY: 0, DEVELOPMENT: 0, REST: 0}
    for score in scores:
        counts[band(score)] += 1
    return counts


def suggest_courses(match: RoleMatch, courses: Sequence[CourseDTO]) -> list[CourseHint]:
    """One course per missing skill. Take the shortest course that reaches the required level.
    If none does, take the most advanced course for that skill, so the gap at least shrinks.
    Skills with no course that raises the level get no hint."""
    hints = []
    for need in match.missing:
        options = [
            c for c in courses if c.skill_key == need.skill_key and c.target_level > need.actual
        ]
        if not options:
            continue
        reaching = [c for c in options if c.target_level >= need.required]
        pick = (
            min(reaching, key=lambda c: (c.target_level, c.hours, c.key))
            if reaching
            else max(options, key=lambda c: (c.target_level, -c.hours, c.key))
        )
        hints.append(CourseHint(pick, need.skill_key, need.gap))
    return hints


def describe(match: RoleMatch, score: float, names: Mapping[str, str]) -> str:
    """One plain sentence group: the score, what is met and what is missing."""
    met = [s for s in match.skills if s.gap == 0]
    parts = [f"Score {score:g} of 100 from {len(match.skills)} weighted skills."]
    if met:
        parts.append(
            "Meets the level for "
            + ", ".join(names.get(s.skill_key, s.skill_key) for s in met)
            + "."
        )
    if match.missing:
        parts.append(
            "Below the level for "
            + ", ".join(
                f"{names.get(s.skill_key, s.skill_key)} ({s.actual} of {s.required})"
                for s in match.missing
            )
            + "."
        )
    return " ".join(parts)


def rank_matches(scored: Iterable[tuple[float, RoleMatch]]) -> list[tuple[float, RoleMatch]]:
    """Best ``TOP_MATCHES`` roles: highest score first, then title and key for a stable order."""
    ordered = sorted(scored, key=lambda sm: (-sm[0], sm[1].title, sm[1].role_key))
    return ordered[:TOP_MATCHES]
