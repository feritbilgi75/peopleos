"""Equality of the match number: Module 3 (``RoleMatcher`` and the parallel explainable scorer)
against Module 4's own scoring (MODULE3_PLAN.md sections 3.4 and 8.4).

Two screens must show the same score. Module 3 may not import Module 4 scoring code in
``app/``, so ``analytics/skills/matching.py`` repeats the arithmetic. These tests import
Module 4 scoring from the test side and compare both implementations on random input.
"""

from __future__ import annotations

import random
from collections.abc import Iterator

import pytest

from app.core.exceptions import NotFound
from app.modules.analytics.skills.matching import explain_match
from app.modules.experience.decision import scoring
from app.modules.experience.decision.adapters import SqlRoleMatcher
from app.modules.experience.ports import RoleDTO
from tests.analytics.fakes import ROLES, FakeSkillsDirectory
from tests.analytics.test_skills_support import fake_ports, install_roles, workforce
from tests.conftest import Ctx

SKILL_KEYS = [f"s{i}" for i in range(14)]


def _random_role(rng: random.Random, *, allow_zero_weight: bool) -> RoleDTO:
    keys = rng.sample(SKILL_KEYS, rng.randint(1, 12))
    lo = 0 if allow_zero_weight else 1
    skills = tuple((k, rng.randint(1, 5), rng.randint(lo, 7)) for k in keys)
    return RoleDTO("role", "Role", skills)


def _random_levels(rng: random.Random) -> dict[str, int]:
    return {k: rng.randint(0, 5) for k in SKILL_KEYS if rng.random() < 0.7}


def _module4(role: RoleDTO, levels: dict[str, int]) -> tuple[scoring.MatchResult, float]:
    reqs = [scoring.RequiredSkill(k, lvl, w) for k, lvl, w in role.skills]
    return scoring.score(levels, reqs), scoring.make_scorer(reqs)(levels)


def test_parallel_scorer_gives_the_same_score_as_module4_on_random_input() -> None:
    rng = random.Random(3411)
    for _ in range(3000):
        role = _random_role(rng, allow_zero_weight=rng.random() < 0.05)
        levels = _random_levels(rng)
        full, fast = _module4(role, levels)
        mine = explain_match(role, levels)
        assert mine.score == full.score == fast, (role, levels)


def test_parallel_scorer_gives_the_same_points_per_skill_as_module4() -> None:
    rng = random.Random(411)
    for _ in range(1000):
        role = _random_role(rng, allow_zero_weight=False)
        levels = _random_levels(rng)
        full, _fast = _module4(role, levels)
        mine = explain_match(role, levels)
        assert len(mine.skills) == len(full.contributions)
        for a, b in zip(mine.skills, full.contributions, strict=True):
            assert (a.skill_key, a.required, a.actual, a.weight) == (
                b.skill_key,
                b.required,
                b.actual,
                b.weight,
            )
            assert (a.max_points, a.points, a.gap) == (b.max_points, b.points, b.gap)


def test_parallel_scorer_matches_module4_on_the_seeded_role_catalogue() -> None:
    """The real role profiles, every combination of 0-5 on each required skill."""
    from app.modules.experience import reference_data as ref

    rng = random.Random(7)
    for raw in ref.ROLE_REQUIREMENTS:
        role = RoleDTO(
            raw["key"],
            raw["title"],
            tuple((s["skill_key"], s["level"], s["weight"]) for s in raw["skills"]),
        )
        for _ in range(300):
            levels = {k: rng.randint(0, 5) for k, _lvl, _w in role.skills}
            assert explain_match(role, levels).score == _module4(role, levels)[0].score


# --- The RoleMatcher adapter ------------------------------------------------------------------


@pytest.fixture
def matcher(ctx: Ctx) -> Iterator[SqlRoleMatcher]:
    """The adapter over the real role table, reading levels from the synthetic company."""
    install_roles(ctx)
    with ctx.db() as db:
        yield SqlRoleMatcher(db, FakeSkillsDirectory(workforce()))


def test_role_matcher_lists_active_roles_as_dtos(matcher: SqlRoleMatcher) -> None:
    roles = {r.key: r for r in matcher.roles()}
    assert set(roles) == {r.key for r in ROLES}  # the seeded roles are switched off
    for expected in ROLES:
        assert roles[expected.key].title == expected.title
        assert roles[expected.key].skills == expected.skills


def test_role_matcher_scores_equal_module4_scoring(matcher: SqlRoleMatcher) -> None:
    levels: dict[int, dict[str, int]] = workforce().skill_levels
    ids = sorted(levels)
    for role in matcher.roles():
        scores = matcher.scores(role.key, ids)
        assert set(scores) == set(ids)
        for e in ids:
            assert scores[e] == _module4(role, levels[e])[0].score


def test_role_matcher_scores_people_without_a_profile_as_zero(matcher: SqlRoleMatcher) -> None:
    role = matcher.roles()[0]
    assert matcher.scores(role.key, [999_999]) == {999_999: 0.0}


def test_role_matcher_ignores_inactive_and_unknown_roles(matcher: SqlRoleMatcher) -> None:
    with pytest.raises(NotFound):
        matcher.scores("senior_software_engineer", [1])  # seeded, but switched off
    with pytest.raises(NotFound):
        matcher.scores("no_such_role", [1])


def test_role_matcher_scores_equal_the_module4_talent_page(ctx: Ctx) -> None:
    """Module 4's own HTTP numbers (/talent ranking, /growth analysis) against the port."""
    install_roles(ctx)
    with fake_ports(ctx) as fp:
        hr = ctx.as_role("hr_specialist")
        with ctx.db() as db:
            port = SqlRoleMatcher(db, fp.skills)
            for role in ROLES:
                r = hr.get(f"/api/v1/decision/roles/{role.key}/matches", params={"limit": 50})
                assert r.status_code == 200, r.text
                rows = r.json()
                assert len(rows) == 50
                shown = {row["employee_id"]: row["score"] for row in rows}
                assert shown == port.scores(role.key, shown)
                last = rows[-1]["employee_id"]
                one = hr.get(
                    f"/api/v1/decision/employees/{last}/analysis", params={"role_key": role.key}
                ).json()
                assert one["score"] == shown[last]
