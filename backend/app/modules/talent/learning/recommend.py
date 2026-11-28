"""Module 2 learning: explainable learning suggestions (pure, no web framework or ORM).

Rules (MODULE2_PLAN.md section 3.4):
1. For each skill gap, take active courses on that skill that aim above the current level.
2. Drop courses the person already passed or is enrolled in.
3. Rank by ``gap x weight`` (high first), then fewer hours, then course key.
4. Add a renewal item for each certification that expires within 60 days (or has expired).
At most 5 items. Every item has a plain reason. The inputs hold job facts only: no name,
age, gender or other personal field can reach this function. Suggestions are advice;
enrolling is a separate human action.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.modules.talent.learning.levels import (
    EXPIRY_WARNING_DAYS,
    GapItem,
    certification_status,
)

MAX_ITEMS = 5


@dataclass(frozen=True)
class CourseOption:
    key: str
    title: str
    skill_key: str
    target_level: int
    hours: int


@dataclass(frozen=True)
class EnrolmentFact:
    course_key: str
    status: str  # enrolled | completed | withdrawn
    outcome: str | None  # pass | fail


@dataclass(frozen=True)
class CertificationFact:
    id: int
    name: str
    expires_on: date | None
    revoked: bool


@dataclass(frozen=True)
class Suggestion:
    kind: str  # course | renewal
    skill_key: str | None
    course_key: str | None
    certification_id: int | None
    title: str
    hours: int | None
    priority: int  # gap x weight for courses; 0 for renewals
    reason: str


def _skip_keys(enrolments: Iterable[EnrolmentFact]) -> set[str]:
    return {
        e.course_key
        for e in enrolments
        if e.status == "enrolled" or (e.status == "completed" and e.outcome == "pass")
    }


def _course_reason(gap: GapItem, course: CourseOption, step_title: str) -> str:
    closes = course.target_level >= gap.required
    effect = (
        f"This course targets level {course.target_level} ({course.hours} h)."
        if closes
        else f"This course targets level {course.target_level} ({course.hours} h) "
        f"and closes part of the gap."
    )
    need = f"{gap.skill_name}: you are at level {gap.current}, {step_title} needs {gap.required}."
    return f"{need} {effect}"


def _renewal(cert: CertificationFact, today: date) -> Suggestion | None:
    status = certification_status(cert.expires_on, cert.revoked, today)
    if cert.revoked or status.days_left is None or status.days_left > EXPIRY_WARNING_DAYS:
        return None
    when = (
        f"expired {abs(status.days_left)} days ago"
        if status.days_left < 0
        else f"expires in {status.days_left} days"
    )
    return Suggestion(
        "renewal",
        None,
        None,
        cert.id,
        f"Renew {cert.name}",
        None,
        0,
        f"{cert.name} {when}. Renew it to keep the certification valid.",
    )


def recommend(
    *,
    gaps: Iterable[GapItem],
    courses: Iterable[CourseOption],
    enrolments: Iterable[EnrolmentFact],
    certifications: Iterable[CertificationFact],
    step_title: str,
    today: date,
    limit: int = MAX_ITEMS,
) -> list[Suggestion]:
    """Up to ``limit`` suggestions: renewals first (time critical), then ranked courses."""
    skip = _skip_keys(enrolments)
    by_skill: dict[str, list[CourseOption]] = {}
    for c in courses:
        if c.key not in skip:
            by_skill.setdefault(c.skill_key, []).append(c)

    ranked: list[tuple[int, int, str, Suggestion]] = []
    for gap in gaps:
        if gap.gap <= 0:
            continue
        for c in by_skill.get(gap.skill_key, []):
            if c.target_level <= gap.current:
                continue
            score = gap.gap * gap.weight
            ranked.append(
                (
                    -score,
                    c.hours,
                    c.key,
                    Suggestion(
                        "course",
                        gap.skill_key,
                        c.key,
                        None,
                        c.title,
                        c.hours,
                        score,
                        _course_reason(gap, c, step_title),
                    ),
                )
            )
    ranked.sort(key=lambda r: r[:3])

    renewals = [s for c in certifications if (s := _renewal(c, today)) is not None]
    renewals.sort(key=lambda s: s.certification_id or 0)
    items = renewals + [r[3] for r in ranked]
    return items[:limit]
