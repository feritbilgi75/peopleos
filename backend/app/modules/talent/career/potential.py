"""Module 2 career: pure rules for readiness, high potential and succession (no framework).

No FastAPI, SQLAlchemy or Pydantic here (MODULE2_PLAN.md section 3.5). Inputs are plain
values, so every rule is unit-tested without a database.

Fairness (R8): the potential rule reads job facts only. These are the latest released
rating, goal progress, readiness for the target step and passed courses. Age, gender,
tenure and any other personal field are not inputs, and a test pins the field names.
A suggestion is advice. A person flags another person and HR confirms; the rule never decides.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

RULE_VERSION = "potential-1"

RATING_MIN = 4
PROGRESS_MIN = 80.0
READINESS_MIN = 70.0
PASSED_COURSES_MIN = 2
SUGGEST_AT_LEAST = 2  # criteria met, out of three

READY_NOW_MIN = 80.0
ONE_TO_TWO_MIN = 50.0

READY_NOW = "ready_now"
ONE_TO_TWO = "one_to_two_years"
LATER = "later"
READINESS_LEVELS = (READY_NOW, ONE_TO_TWO, LATER)
READINESS_TEXT = {
    READY_NOW: "Ready now",
    ONE_TO_TWO: "In 1 to 2 years",
    LATER: "In 3 or more years",
}

RISK_LEVELS = ("low", "medium", "high")


# --- Readiness for a career step --------------------------------------------------------


@dataclass(frozen=True)
class StepSkill:
    """One skill a career step asks for."""

    skill_key: str
    skill_name: str
    required_level: int
    weight: int


@dataclass(frozen=True)
class SkillGap:
    skill_key: str
    skill_name: str
    required: int
    current: int  # 0 when the person has no level for the skill
    weight: int


@dataclass(frozen=True)
class Readiness:
    pct: float  # 0-100, weighted share of step skills that are met
    met: int
    total: int
    missing: list[SkillGap] = field(default_factory=list)


def readiness(requirements: Iterable[StepSkill], profile: dict[str, int]) -> Readiness:
    """Weighted share of the step's skills where the current level reaches the required one.

    A skill the person has no level for counts as level 0. A step with no skills gives 0.
    """
    reqs = list(requirements)
    total_weight = sum(r.weight for r in reqs)
    met_weight = 0
    met = 0
    missing: list[SkillGap] = []
    for r in reqs:
        have = profile.get(r.skill_key, 0)
        if have >= r.required_level:
            met_weight += r.weight
            met += 1
        else:
            missing.append(SkillGap(r.skill_key, r.skill_name, r.required_level, have, r.weight))
    pct = 0.0 if total_weight == 0 else round(100 * met_weight / total_weight, 1)
    missing.sort(key=lambda g: (-g.weight, -(g.required - g.current), g.skill_name))
    return Readiness(pct, met, len(reqs), missing)


def suggest_readiness(pct: float | None) -> str:
    """The succession level a readiness score points to. No score means the longest wait."""
    if pct is None:
        return LATER
    if pct >= READY_NOW_MIN:
        return READY_NOW
    if pct >= ONE_TO_TWO_MIN:
        return ONE_TO_TWO
    return LATER


# --- High potential -----------------------------------------------------------------------


@dataclass(frozen=True)
class PotentialFacts:
    """Everything the rule may read. Job facts only."""

    rating: int | None  # latest released overall rating, 1-5
    goal_progress_pct: float | None  # weighted progress of the person's goals in that cycle
    readiness_pct: float | None  # against the person's target step; None without a target
    target_step: str | None  # name of that step, for the explanation
    passed_courses_12m: int  # courses passed in the last 12 months


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    rule: str  # the threshold in words
    met: bool
    has_data: bool
    value: str  # what was measured, or "No data"
    detail: str  # one plain sentence explaining the result


@dataclass(frozen=True)
class PotentialAssessment:
    criteria: list[Criterion]
    met_count: int
    suggested: bool


def _rating(facts: PotentialFacts) -> Criterion:
    rule = f"Latest released rating is {RATING_MIN} or higher"
    if facts.rating is None:
        return Criterion(
            "rating", "Performance rating", rule, False, False, "No data", "No released rating yet."
        )
    met = facts.rating >= RATING_MIN
    verb = "meets" if met else "is below"
    return Criterion(
        "rating", "Performance rating", rule, met, True, f"{facts.rating} of 5",
        f"Latest released rating is {facts.rating} of 5, which {verb} the bar of {RATING_MIN}.",
    )  # fmt: skip


def _goals(facts: PotentialFacts) -> Criterion:
    rule = f"Goal progress is {PROGRESS_MIN:.0f}% or higher"
    pct = facts.goal_progress_pct
    if pct is None:
        return Criterion(
            "goals",
            "Goal progress",
            rule,
            False,
            False,
            "No data",
            "No measured goals in that cycle.",
        )
    met = pct >= PROGRESS_MIN
    verb = "meets" if met else "is below"
    return Criterion(
        "goals", "Goal progress", rule, met, True, f"{pct:.0f}%",
        f"Goal progress is {pct:.0f}%, which {verb} the bar of {PROGRESS_MIN:.0f}%.",
    )  # fmt: skip


def _growth(facts: PotentialFacts) -> Criterion:
    rule = (
        f"Ready for the target step at {READINESS_MIN:.0f}% or more, "
        f"or {PASSED_COURSES_MIN} courses passed in 12 months"
    )
    pct, courses = facts.readiness_pct, facts.passed_courses_12m
    by_readiness = pct is not None and pct >= READINESS_MIN
    by_courses = courses >= PASSED_COURSES_MIN
    met = by_readiness or by_courses
    if pct is None and courses == 0:
        return Criterion(
            "growth",
            "Readiness or learning",
            rule,
            False,
            False,
            "No data",
            "No target step is set and no course was passed in the last 12 months.",
        )
    parts = []
    if pct is not None:
        step = f" for {facts.target_step}" if facts.target_step else ""
        parts.append(f"readiness{step} is {pct:.0f}%")
    parts.append(f"{courses} {'course' if courses == 1 else 'courses'} passed in 12 months")
    sentence = ", ".join(parts)
    value = f"{pct:.0f}% ready, {courses} passed" if pct is not None else f"{courses} passed"
    return Criterion(
        "growth", "Readiness or learning", rule, met, True, value,
        f"{sentence[0].upper()}{sentence[1:]}: {'met' if met else 'not met'}.",
    )  # fmt: skip


def assess_potential(facts: PotentialFacts) -> PotentialAssessment:
    """Three criteria, each met or not met. Suggested when at least two are met.

    Missing data counts as not met and says "No data". The result is advice only.
    """
    criteria = [_rating(facts), _goals(facts), _growth(facts)]
    met = sum(1 for c in criteria if c.met)
    return PotentialAssessment(criteria, met, met >= SUGGEST_AT_LEAST)


# --- Succession ----------------------------------------------------------------------------

NO_PLAN = "no_plan"
VACANT = "vacant"
NO_SUCCESSOR = "no_successor"
NO_READY_SUCCESSOR = "no_ready_successor"
WARNING_TEXT = {
    NO_PLAN: "No succession plan yet",
    VACANT: "No incumbent named",
    NO_SUCCESSOR: "No successor named",
    NO_READY_SUCCESSOR: "No successor is ready now",
}


def succession_warnings(
    *, has_plan: bool, has_incumbent: bool, successor_readiness: Sequence[str]
) -> list[str]:
    """Warning codes for one critical position, most serious first."""
    if not has_plan:
        return [NO_PLAN]
    out: list[str] = []
    if not has_incumbent:
        out.append(VACANT)
    if not successor_readiness:
        out.append(NO_SUCCESSOR)
    elif READY_NOW not in successor_readiness:
        out.append(NO_READY_SUCCESSOR)
    return out


# --- Internal moves -------------------------------------------------------------------------


@dataclass(frozen=True)
class PathSteps:
    path_key: str
    steps: list[tuple[int, str]]  # (position, title)


def _norm(title: str) -> str:
    return " ".join(title.lower().split())


def classify_move(from_title: str, to_title: str, paths: Iterable[PathSteps]) -> str:
    """ "promotion" when the new title is a later step than the old one on the same path.

    Without such a path the move is "lateral" (MODULE2_PLAN.md section 8).
    """
    old, new = _norm(from_title), _norm(to_title)
    for path in paths:
        before = [pos for pos, title in path.steps if _norm(title) == old]
        after = [pos for pos, title in path.steps if _norm(title) == new]
        if before and after and max(after) > min(before):
            return "promotion"
    return "lateral"
