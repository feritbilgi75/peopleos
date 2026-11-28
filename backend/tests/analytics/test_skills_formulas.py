"""Skill supply, gap and role-band formulas (MODULE3_PLAN.md section 3.4). Pure, no I/O."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.analytics.skills import gaps, matching, supply
from app.modules.analytics.skills.gaps import SkillTarget, skill_gap
from app.modules.analytics.skills.matching import (
    DEVELOPMENT,
    READY,
    REST,
    band,
    count_bands,
    explain_match,
    suggest_courses,
)
from app.modules.analytics.skills.supply import SkillSupply, skill_supply, supply_by_skill
from app.modules.experience.ports import RoleDTO
from app.modules.talent.ports import CourseDTO

SKILLS_DIR = Path(supply.__file__).parent
FORBIDDEN = ("fastapi", "starlette", "sqlalchemy", "pydantic", "numpy", "scipy", "sklearn")


def _supply(counts: tuple[int, int, int, int, int], headcount: int | None = None) -> SkillSupply:
    return SkillSupply("python", headcount if headcount is not None else sum(counts), counts)


# --- Supply -----------------------------------------------------------------------------------


def test_supply_counts_level_three_or_more() -> None:
    profiles = {
        1: {"python": 1},
        2: {"python": 2},
        3: {"python": 3},
        4: {"python": 4},
        5: {"python": 5},
        6: {"sql": 5},  # no python level: counts in the headcount only
        7: {"python": 9},  # out of range: unassessed
        8: {},
    }
    s = skill_supply("python", range(1, 9), profiles)
    assert s.counts == (1, 1, 1, 1, 1)
    assert s.headcount == 8
    assert s.holders() == 3  # levels 3, 4 and 5
    assert s.share() == 37.5  # 3 of 8, the headcount includes the unassessed
    assert s.holders(4) == 2
    assert s.assessed == 5


def test_supply_mean_level_is_over_assessed_people_only() -> None:
    s = _supply((0, 1, 0, 1, 0), headcount=10)
    assert s.mean_level == 3.0
    assert _supply((0, 0, 0, 0, 0), headcount=4).mean_level is None


def test_supply_of_an_empty_group_is_zero_not_an_error() -> None:
    s = skill_supply("python", [], {})
    assert (s.headcount, s.holders(), s.share(), s.mean_level) == (0, 0, 0.0, None)


def test_supply_ignores_duplicate_member_ids() -> None:
    s = skill_supply("python", [1, 1, 2], {1: {"python": 5}, 2: {"python": 5}})
    assert s.headcount == 2 and s.holders() == 2


def test_supply_by_skill_covers_every_requested_skill() -> None:
    out = supply_by_skill(["python", "sql"], [1], {1: {"python": 4}})
    assert set(out) == {"python", "sql"}
    assert out["python"].holders() == 1 and out["sql"].holders() == 0


# --- Gap ----------------------------------------------------------------------------------------


def test_gap_is_target_share_minus_actual_share() -> None:
    g = skill_gap(SkillTarget("python", 3, Decimal(60)), _supply((0, 0, 3, 1, 0), headcount=10))
    assert g.holders == 4 and g.actual_share == 40.0
    assert g.target_share == 60.0
    assert g.gap_pp == 20.0
    assert g.people_short == 2
    assert g.coverage == pytest.approx(0.667, abs=0.001)


def test_gap_is_negative_when_the_target_is_exceeded_and_people_short_is_zero() -> None:
    g = skill_gap(SkillTarget("python", 3, Decimal(40)), _supply((0, 0, 3, 3, 0), headcount=10))
    assert g.gap_pp == -20.0
    assert g.people_short == 0 and g.coverage == 1.0 and g.critical is False


def test_gap_counts_holders_at_the_target_level_not_at_three() -> None:
    sup = _supply((0, 0, 4, 1, 0), headcount=10)
    assert skill_gap(SkillTarget("python", 3, Decimal(50)), sup).holders == 5
    assert skill_gap(SkillTarget("python", 4, Decimal(50)), sup).holders == 1


@pytest.mark.parametrize(
    ("share", "holders", "headcount", "short"),
    [
        ("60", 4, 10, 2),  # 6 needed, 4 held
        ("33.33", 0, 10, 4),  # 3.333 people, rounded up to 4
        ("50", 3, 7, 1),  # 3.5 needed, rounded up to 4
        ("30", 3, 10, 0),  # 0.3 x 10 = 3.0000000000000004 in floats: exact maths needs 3
        ("70", 0, 10, 7),  # 0.7 x 10 = 7.000000000000001 in floats: exact maths needs 7
        ("100", 9, 10, 1),
        ("0", 0, 10, 0),
    ],
)
def test_people_short_rounds_up(share: str, holders: int, headcount: int, short: int) -> None:
    counts = (0, 0, holders, 0, 0)
    g = skill_gap(SkillTarget("python", 3, Decimal(share)), _supply(counts, headcount))
    assert g.people_short == short


def test_critical_gap_means_less_than_half_of_the_target_is_covered() -> None:
    sup = _supply((0, 0, 2, 0, 0), headcount=10)  # actual 20%
    assert skill_gap(SkillTarget("python", 3, Decimal(50)), sup).critical is True  # 40% covered
    assert skill_gap(SkillTarget("python", 3, Decimal(40)), sup).critical is False  # 50% covered
    assert skill_gap(SkillTarget("python", 3, Decimal(30)), sup).critical is False


def test_zero_target_is_always_covered() -> None:
    g = skill_gap(SkillTarget("python", 3, Decimal(0)), _supply((0, 0, 0, 0, 0), headcount=10))
    assert g.coverage == 1.0 and g.critical is False and g.people_short == 0


def test_shortage_order_puts_most_people_short_first() -> None:
    sup = _supply((0, 0, 1, 0, 0), headcount=10)
    big = skill_gap(SkillTarget("sql", 3, Decimal(80)), sup)
    small = skill_gap(SkillTarget("python", 3, Decimal(30)), sup)
    tie_wide = skill_gap(SkillTarget("a", 3, Decimal(30)), _supply((0, 0, 0, 0, 0), headcount=10))
    ordered = sorted([small, big, tie_wide], key=gaps.shortage_key)
    assert [g.skill_key for g in ordered] == ["sql", "a", "python"]


# --- Role bands and courses ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (100.0, READY),
        (80.0, READY),
        (79.9, DEVELOPMENT),
        (60.0, DEVELOPMENT),
        (59.9, REST),
        (0.0, REST),
    ],
)
def test_role_coverage_bands_use_80_and_60(score: float, expected: str) -> None:
    assert band(score) == expected


def test_count_bands_adds_up_to_the_number_of_people() -> None:
    assert count_bands([95, 80, 79.9, 61, 60, 12]) == {READY: 2, DEVELOPMENT: 3, REST: 1}


def test_course_suggestions_close_missing_levels() -> None:
    role = RoleDTO("r", "Role", (("python", 4, 3), ("sql", 3, 2), ("cloud", 3, 1)))
    match = explain_match(role, {"python": 2, "sql": 3, "cloud": 1})
    assert [s.skill_key for s in match.missing] == ["python", "cloud"]
    courses = [
        CourseDTO("py2", "Python 2", "python", 2, 8),  # does not raise a level 2 person
        CourseDTO("py3", "Python 3", "python", 3, 12),
        CourseDTO("py4-long", "Python 4 long", "python", 4, 30),
        CourseDTO("py4", "Python 4", "python", 4, 20),
        CourseDTO("cl2", "Cloud 2", "cloud", 2, 6),  # raises but does not reach level 3
        CourseDTO("sq4", "SQL 4", "sql", 4, 9),  # sql has no gap
    ]
    hints = {h.skill_key: h for h in suggest_courses(match, courses)}
    assert set(hints) == {"python", "cloud"}
    assert hints["python"].course.key == "py4"  # reaches level 4, the shorter of two
    assert hints["python"].gap == 2
    assert hints["cloud"].course.key == "cl2"  # none reaches 3: the best available one
    assert hints["cloud"].course.target_level > match.skills[2].actual


def test_no_course_hint_when_no_course_raises_the_level() -> None:
    role = RoleDTO("r", "Role", (("python", 4, 1),))
    match = explain_match(role, {"python": 3})
    assert suggest_courses(match, [CourseDTO("py3", "Python 3", "python", 3, 10)]) == []


def test_match_points_add_up_to_the_score_and_maxima_to_one_hundred() -> None:
    role = RoleDTO("r", "Role", (("a", 4, 1), ("b", 3, 1), ("c", 5, 1)))  # 33.4 / 33.3 / 33.3
    m = explain_match(role, {"a": 4, "b": 1, "c": 5})
    assert sum(s.max_points for s in m.skills) == pytest.approx(100.0)
    assert m.score == round(sum(s.points for s in m.skills), 1)
    assert [s.gap for s in m.skills] == [0, 2, 0]


def test_overqualification_earns_no_extra_points() -> None:
    role = RoleDTO("r", "Role", (("a", 2, 1),))
    assert explain_match(role, {"a": 5}).score == explain_match(role, {"a": 2}).score == 100.0


def test_role_without_weight_scores_zero() -> None:
    assert explain_match(RoleDTO("r", "Role", (("a", 3, 0),)), {"a": 5}).score == 0.0
    assert explain_match(RoleDTO("r", "Role", ()), {}).score == 0.0


def test_describe_names_met_and_missing_skills() -> None:
    role = RoleDTO("r", "Role", (("a", 3, 1), ("b", 4, 1)))
    m = explain_match(role, {"a": 3, "b": 1})
    text = matching.describe(m, m.score, {"a": "Skill A", "b": "Skill B"})
    assert "Meets the level for Skill A." in text
    assert "Below the level for Skill B (1 of 4)." in text


# --- Architecture: the pure files stay pure -----------------------------------------------------


@pytest.mark.parametrize("name", ["gaps", "supply", "matching"])
def test_pure_skill_files_import_no_framework_or_compiled_maths(name: str) -> None:
    tree = ast.parse((SKILLS_DIR / f"{name}.py").read_text(encoding="utf-8"))
    imported = {
        n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level == 0
    } | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    bad = {i for i in imported if i.startswith(FORBIDDEN)}
    assert not bad, f"{name}.py is a pure file but imports {bad}"
    assert not any(i.startswith("app.modules.experience.decision") for i in imported)
