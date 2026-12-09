"""Transparent, weighted skill scoring (pure domain; PDF §4.2.3, FR-DECISION-001…003).

Inputs are skill levels and role requirements only. Personal attributes (age, gender,
nationality, health, family, home address) are not parameters of any function here,
so they cannot influence a score (tested). Every score comes with a per-skill breakdown
whose points add up to the total, so a reviewer can see exactly why.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from app.modules.experience.ports import StaffingPictureDTO
from app.modules.talent.ports import CourseDTO, ScreenedApplicationDTO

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


# --- Recruitment shortlist (FR-DECISION-007) ---------------------------------------------
# Ranks open applications by Module 2's own CV screening score (``talent.recruiting.screening``),
# reused, not recomputed. The input DTO has no name, e-mail, photo, source or any field from
# PROTECTED_ATTRIBUTES, so none of them can move a rank (tested).


@dataclass(frozen=True)
class RankedApplication:
    rank: int
    application_id: int
    stage: str
    score: float | None
    rules_version: str | None
    matched: tuple[str, ...]
    unmatched: tuple[str, ...]
    missing_required: tuple[str, ...]
    reasons: tuple[str, ...]


def _application_reasons(a: ScreenedApplicationDTO) -> tuple[str, ...]:
    if a.score is None:
        return (
            "Not screened yet: run the CV screening in Recruiting first. Listed last until then.",
        )
    out = [f"CV screening score {a.score:g} of 100 (Module 2 rules {a.rules_version})."]
    matched = [t.label for t in a.terms if t.matched]
    unmatched = [t.label for t in a.terms if not t.matched and not t.required]
    if matched:
        out.append("Found in the CV: " + ", ".join(matched) + ".")
    if a.missing_required:
        out.append("Missing required: " + ", ".join(a.missing_required) + ".")
    if unmatched:
        out.append("Not found: " + ", ".join(unmatched) + ".")
    return tuple(out)


def rank_applications(apps: Sequence[ScreenedApplicationDTO]) -> list[RankedApplication]:
    """Highest screening score first, then fewer missing required terms, then the older
    application. Applications without a screening come last."""
    order = sorted(
        apps,
        key=lambda a: (
            a.score is None,
            -(a.score or 0.0),
            len(a.missing_required),
            a.application_id,
        ),
    )
    return [
        RankedApplication(
            rank=i,
            application_id=a.application_id,
            stage=a.stage,
            score=a.score,
            rules_version=a.rules_version,
            matched=tuple(t.label for t in a.terms if t.matched),
            unmatched=tuple(t.label for t in a.terms if not t.matched),
            missing_required=a.missing_required,
            reasons=_application_reasons(a),
        )
        for i, a in enumerate(order, start=1)
    ]


def shortlist_reasons(title: str, headcount: int, ranked: Sequence[RankedApplication]) -> list[str]:
    screened = sum(1 for r in ranked if r.score is not None)
    opening = "opening" if headcount == 1 else "openings"
    out = [
        f"Ranks {len(ranked)} open applications for {title} ({headcount} {opening}); "
        f"{screened} have a CV screening score from Module 2.",
        "Only the requisition's skills and keywords count. Name, e-mail, photo, source and "
        "personal attributes such as age, gender, nationality or disability are not inputs.",
        "A suggestion only: nobody is rejected, moved to another stage or hired by it.",
    ]
    if ranked and ranked[0].score is not None:
        out.append(f"Application #{ranked[0].application_id} ranks first with {ranked[0].score:g}.")
    return out


# --- Workforce allocation (FR-DECISION-008) ----------------------------------------------
# Counts per team and skill only. A donor team has people at the needed level beyond what its
# own target for that skill asks for; a team that is short of the skill itself never donates.

READY_SCORE = 80.0  # role match of 80 or more: "ready now", as on Module 3's skills page


@dataclass(frozen=True)
class DonorTeam:
    department_id: int
    holders: int  # people at the needed level or above
    spare: int  # holders beyond the team's own target for this skill


@dataclass(frozen=True)
class AllocationOption:
    department_id: int
    skill_key: str
    target_level: int
    people_short: int
    gap_pp: float
    critical: bool
    mode: str  # temporary | permanent
    donors: tuple[DonorTeam, ...]


def plan_allocation(
    picture: StaffingPictureDTO,
    members: Mapping[int, Sequence[int]],
    profiles: Mapping[int, Mapping[str, int]],
) -> list[AllocationOption]:
    """One option per visible shortage, in Module 3's order (largest shortage first)."""
    own = {(p.department_id, p.skill_key): p for p in picture.positions}
    out = []
    for pos in picture.positions:
        if pos.people_short <= 0:
            continue
        donors = []
        for dept in sorted(picture.visible_department_ids):
            if dept == pos.department_id:
                continue
            mine = own.get((dept, pos.skill_key))
            if mine is not None and mine.people_short > 0:
                continue
            holders = sum(
                1
                for m in members.get(dept, ())
                if int(profiles.get(m, {}).get(pos.skill_key, 0)) >= pos.target_level
            )
            spare = max(0, holders - (mine.need if mine is not None else 0))
            if spare > 0:
                donors.append(DonorTeam(dept, holders, spare))
        donors.sort(key=lambda d: (-d.spare, d.department_id))
        out.append(
            AllocationOption(
                department_id=pos.department_id,
                skill_key=pos.skill_key,
                target_level=pos.target_level,
                people_short=pos.people_short,
                gap_pp=pos.gap_pp,
                critical=pos.critical,
                mode="permanent" if pos.critical else "temporary",
                donors=tuple(donors),
            )
        )
    return out


def allocation_reasons(
    o: AllocationOption,
    dept_names: Mapping[int, str],
    skill_name: str,
    min_group_size: int,
) -> list[str]:
    team = dept_names.get(o.department_id, f"Department {o.department_id}")
    people = "person" if o.people_short == 1 else "people"
    out = [
        f"{team} is {o.people_short} {people} short of its Module 3 target for {skill_name} "
        f"at level {o.target_level} ({o.gap_pp:g} percentage points below target).",
        "Coverage is below half of the target, so a permanent move is worth discussing."
        if o.mode == "permanent"
        else "Part of the target is covered, so a temporary assignment may bridge the gap "
        "while training closes it.",
    ]
    for d in o.donors[:3]:
        donor = dept_names.get(d.department_id, f"Department {d.department_id}")
        out.append(
            f"{donor} has {d.spare} more people at level {o.target_level} or above "
            "than its own target asks for."
        )
    if not o.donors:
        out.append(
            "No other team has spare people at this level: consider a requisition or training."
        )
    out.append(
        f"Counts per team only, no names and no pay. Teams under {min_group_size} people "
        "are left out."
    )
    out.append("A suggestion only: nobody moves until the people involved and HR agree.")
    return out
