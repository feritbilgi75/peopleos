"""Transparent, weighted skill scoring (pure domain; PDF §4.2.3, FR-DECISION-001…003).

Inputs are skill levels and role requirements only. Personal attributes (age, gender,
nationality, health, family, home address) are not parameters of any function here,
so they cannot influence a score (tested). Every score comes with a per-skill breakdown
whose points add up to the total, so a reviewer can see exactly why.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from app.modules.talent.ports import CourseDTO

# Attributes that must never be an input to decision support. Used by tests and by the
# API schema check to prove the input surface stays job-related.
PROTECTED_ATTRIBUTES = frozenset(
    {
        "age",
        "birth_date",
        "gender",
        "sex",
        "nationality",
        "ethnicity",
        "religion",
        "marital_status",
        "pregnancy",
        "disability",
        "health",
        "home_city",
        "phone",
        "photo",
    }
)


@dataclass(frozen=True)
class RequiredSkill:
    skill_key: str
    level: int  # 1–5
    weight: int  # relative importance, 1–5


@dataclass(frozen=True)
class Contribution:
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
class MatchResult:
    score: float  # 0–100
    contributions: tuple[Contribution, ...]

    @property
    def gaps(self) -> tuple[Contribution, ...]:
        return tuple(c for c in self.contributions if c.gap > 0)


@dataclass(frozen=True)
class CourseSuggestion:
    course: CourseDTO
    addresses: Contribution


def _allocate(weights: Sequence[int]) -> list[float]:
    """Split 100 points by weight in tenths (largest remainder), so the per-skill
    maxima shown to reviewers add up to exactly 100."""
    total = sum(weights)
    raw = [1000 * w / total for w in weights]
    tenths = [int(r) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - tenths[i]), i))
    for i in order[: 1000 - sum(tenths)]:
        tenths[i] += 1
    return [t / 10 for t in tenths]


def score(levels: Mapping[str, int], requirements: Sequence[RequiredSkill]) -> MatchResult:
    """Each requirement is worth its share of 100 points by weight, earned in proportion
    to ``min(actual / required, 1)``. Over-qualification earns no extra points."""
    if sum(r.weight for r in requirements) <= 0:
        return MatchResult(0.0, ())
    contributions = []
    for r, max_points in zip(
        requirements, _allocate([r.weight for r in requirements]), strict=True
    ):
        actual = int(levels.get(r.skill_key, 0))
        points = round(max_points * min(actual / r.level, 1.0), 1) if r.level > 0 else max_points
        contributions.append(
            Contribution(r.skill_key, r.level, actual, r.weight, max_points, points)
        )
    total = round(sum(c.points for c in contributions), 1)
    return MatchResult(min(total, 100.0), tuple(contributions))


def make_scorer(requirements: Sequence[RequiredSkill]) -> Callable[[Mapping[str, int]], float]:
    """Score-only fast path for ranking many people against one role.

    Same arithmetic, in the same order, as ``score(...).score`` (tested for equality), but the
    point allocation is computed once and no per-skill objects are built.
    """
    if sum(r.weight for r in requirements) <= 0:
        return lambda levels: 0.0
    plan = [
        (r.skill_key, r.level, max_points)
        for r, max_points in zip(
            requirements, _allocate([r.weight for r in requirements]), strict=True
        )
    ]

    def total(levels: Mapping[str, int]) -> float:
        points = [
            round(max_points * min(int(levels.get(key, 0)) / level, 1.0), 1)
            if level > 0
            else max_points
            for key, level, max_points in plan
        ]
        return min(round(sum(points), 1), 100.0)

    return total


def suggest_courses(result: MatchResult, courses: Sequence[CourseDTO]) -> list[CourseSuggestion]:
    """One course per gap: the smallest course that reaches the required level, otherwise
    the most advanced course available for that skill."""
    out = []
    for gap in result.gaps:
        options = [
            c for c in courses if c.skill_key == gap.skill_key and c.target_level > gap.actual
        ]
        if not options:
            continue
        reaching = [c for c in options if c.target_level >= gap.required]
        pick = (
            min(reaching, key=lambda c: (c.target_level, c.hours, c.key))
            if reaching
            else max(options, key=lambda c: (c.target_level, -c.hours, c.key))
        )
        out.append(CourseSuggestion(pick, gap))
    return out


def explain(result: MatchResult, names: Mapping[str, str]) -> str:
    met = [c for c in result.contributions if c.gap == 0]
    parts = [f"Score {result.score:g} of 100 from {len(result.contributions)} weighted skills."]
    if met:
        parts.append(
            "Meets the level for "
            + ", ".join(names.get(c.skill_key, c.skill_key) for c in met)
            + "."
        )
    if result.gaps:
        parts.append(
            "Below the level for "
            + ", ".join(
                f"{names.get(c.skill_key, c.skill_key)} ({c.actual} of {c.required})"
                for c in result.gaps
            )
            + "."
        )
    return " ".join(parts)
