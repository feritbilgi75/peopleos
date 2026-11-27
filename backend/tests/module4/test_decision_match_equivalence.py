"""The batched role ranking must give exactly the results of the one-by-one scoring."""

from __future__ import annotations

import random

from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.experience.decision import scoring
from app.modules.talent.adapters import SqlSkillsDirectory
from tests.conftest import Ctx

API = "/api/v1/decision"
ROLE = "senior_software_engineer"


def test_scorer_equals_score_for_random_inputs() -> None:
    rng = random.Random(7)
    keys = [f"s{i}" for i in range(14)]
    for _ in range(400):
        reqs = [
            scoring.RequiredSkill(k, rng.randint(1, 5), rng.randint(1, 5))
            for k in rng.sample(keys, rng.randint(1, 12))
        ]
        levels = {k: rng.randint(1, 5) for k in keys if rng.random() < 0.6}
        assert scoring.make_scorer(reqs)(levels) == scoring.score(levels, reqs).score
    assert scoring.make_scorer([])({}) == scoring.score({}, []).score == 0.0


def test_match_ranking_equals_reference_ranking(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    with ctx.db() as db:
        directory, skills = SqlCoreHRDirectory(db), SqlSkillsDirectory(db)
        emps, _ = directory.search(query=None, department_id=None, limit=10_000, offset=0)
        profiles = skills.profiles(e.id for e in emps)
        role = next(r for r in hr.get(f"{API}/roles").json() if r["key"] == ROLE)
    reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role["skills"]]
    reference = sorted(
        emps, key=lambda e: (-scoring.score(profiles.get(e.id, {}), reqs).score, e.last_name, e.id)
    )
    for limit in (1, 5, 10, 50):
        got = hr.get(f"{API}/roles/{ROLE}/matches", params={"limit": limit}).json()
        assert [m["employee_id"] for m in got] == [e.id for e in reference[:limit]]
        assert [m["score"] for m in got] == [
            scoring.score(profiles.get(e.id, {}), reqs).score for e in reference[:limit]
        ]
