"""Module 2 career (PDF 2.2.5): pure rules for readiness, high potential and succession.

No database here. Each test feeds plain values to a pure function. The mutation checks
in the work package notes break the thresholds and the readiness sum and need these to fail.
"""

from __future__ import annotations

import dataclasses
import inspect

import pytest

from app.modules.talent.career import policy
from app.modules.talent.career import potential as rules
from app.modules.talent.career.potential import (
    PathSteps,
    PotentialFacts,
    StepSkill,
    assess_potential,
    classify_move,
    readiness,
    succession_warnings,
    suggest_readiness,
)
from app.platform.identity.permissions import Permission, Principal, Role


def facts(
    rating: int | None = 5,
    progress: float | None = 90.0,
    readiness_pct: float | None = None,
    passed: int = 0,
    step: str | None = "Manager",
) -> PotentialFacts:
    return PotentialFacts(rating, progress, readiness_pct, step, passed)


def met(a: rules.PotentialAssessment) -> dict[str, bool]:
    return {c.key: c.met for c in a.criteria}


# --- High potential rule ----------------------------------------------------------------------


def test_suggested_when_two_of_three_met() -> None:
    a = assess_potential(facts(rating=4, progress=85.0, passed=0))
    assert met(a) == {"rating": True, "goals": True, "growth": False}
    assert a.met_count == 2 and a.suggested is True


def test_one_of_three_is_not_suggested() -> None:
    a = assess_potential(facts(rating=5, progress=50.0, passed=1))
    assert a.met_count == 1 and a.suggested is False


def test_all_three_met_is_suggested() -> None:
    a = assess_potential(facts(rating=5, progress=100.0, readiness_pct=90.0))
    assert a.met_count == 3 and a.suggested is True


@pytest.mark.parametrize(
    ("rating", "ok"), [(5, True), (4, True), (3, False), (1, False)], ids=lambda v: str(v)
)
def test_rating_bar_is_four(rating: int, ok: bool) -> None:
    assert met(assess_potential(facts(rating=rating)))["rating"] is ok


@pytest.mark.parametrize(
    ("progress", "ok"), [(100.0, True), (80.0, True), (79.9, False), (0.0, False)], ids=str
)
def test_goal_progress_bar_is_eighty_percent(progress: float, ok: bool) -> None:
    assert met(assess_potential(facts(progress=progress)))["goals"] is ok


@pytest.mark.parametrize(
    ("pct", "courses", "ok"),
    [(70.0, 0, True), (69.9, 0, False), (None, 2, True), (None, 1, False), (20.0, 2, True)],
    ids=str,
)
def test_growth_is_readiness_or_two_passed_courses(
    pct: float | None, courses: int, ok: bool
) -> None:
    c = assess_potential(facts(readiness_pct=pct, passed=courses)).criteria[2]
    assert c.key == "growth" and c.met is ok


def test_missing_data_counts_as_not_met() -> None:
    a = assess_potential(facts(rating=None, progress=None, readiness_pct=None, passed=0))
    assert [c.met for c in a.criteria] == [False, False, False]
    assert [c.has_data for c in a.criteria] == [False, False, False]
    assert {c.value for c in a.criteria} == {"No data"}
    assert a.suggested is False


def test_missing_rating_cannot_be_made_up_by_two_other_criteria() -> None:
    a = assess_potential(facts(rating=None, progress=95.0, readiness_pct=80.0))
    assert a.met_count == 2 and a.suggested is True  # two real criteria still count
    assert a.criteria[0].detail == "No released rating yet."


def test_every_criterion_explains_itself_with_its_value() -> None:
    a = assess_potential(facts(rating=4, progress=72.0, readiness_pct=55.0, passed=1))
    by = {c.key: c for c in a.criteria}
    assert by["rating"].value == "4 of 5" and "meets the bar of 4" in by["rating"].detail
    assert by["goals"].value == "72%" and "below the bar of 80%" in by["goals"].detail
    assert "55%" in by["growth"].detail and "Manager" in by["growth"].detail
    assert all(c.rule for c in a.criteria)


def test_potential_signature_has_no_personal_fields() -> None:
    """R8: the rule reads job facts only. No age, gender, tenure, pay or other personal data."""
    names = {f.name for f in dataclasses.fields(PotentialFacts)}
    assert names == {
        "rating",
        "goal_progress_pct",
        "readiness_pct",
        "target_step",
        "passed_courses_12m",
    }
    assert list(inspect.signature(assess_potential).parameters) == ["facts"]
    banned = (
        "age",
        "birth",
        "gender",
        "sex",
        "nation",
        "health",
        "family",
        "tenure",
        "hire",
        "salary",
        "pay",
    )
    assert not [n for n in names if any(b in n for b in banned)]
    source = inspect.getsource(rules)
    assert "hire_date" not in source and "birth_date" not in source


# --- Readiness --------------------------------------------------------------------------------

STEP = [
    StepSkill("python", "Python", 4, 3),
    StepSkill("sql", "SQL", 3, 2),
    StepSkill("cloud", "Cloud", 3, 1),
]


def test_readiness_is_weighted_share_of_met_skills() -> None:
    r = readiness(STEP, {"python": 4, "sql": 2, "cloud": 5})
    # python (3) and cloud (1) are met, sql (2) is not: 4 of 6 weight.
    assert r.pct == 66.7 and (r.met, r.total) == (2, 3)
    assert [g.skill_key for g in r.missing] == ["sql"]
    assert (r.missing[0].required, r.missing[0].current) == (3, 2)


def test_a_heavy_skill_counts_more_than_a_light_one() -> None:
    heavy = readiness(STEP, {"python": 4})  # python weighs 3 of 6
    light = readiness(STEP, {"cloud": 3})  # cloud weighs 1 of 6
    assert heavy.pct == 50.0 and light.pct == 16.7
    assert heavy.met == light.met == 1  # same count, different weight


def test_readiness_counts_a_level_that_exactly_meets_the_requirement() -> None:
    assert readiness(STEP, {"python": 4, "sql": 3, "cloud": 3}).pct == 100.0


def test_readiness_zero_for_empty_profile() -> None:
    r = readiness(STEP, {})
    assert r.pct == 0.0 and r.met == 0 and len(r.missing) == 3
    assert all(g.current == 0 for g in r.missing)


def test_readiness_of_a_step_without_skills_is_zero() -> None:
    r = readiness([], {"python": 5})
    assert (r.pct, r.met, r.total, r.missing) == (0.0, 0, 0, [])


def test_missing_skills_come_heaviest_first() -> None:
    r = readiness(STEP, {})
    assert [g.skill_key for g in r.missing] == ["python", "sql", "cloud"]


@pytest.mark.parametrize(
    ("pct", "level"),
    [
        (100.0, "ready_now"),
        (80.0, "ready_now"),
        (79.9, "one_to_two_years"),
        (50.0, "one_to_two_years"),
        (49.9, "later"),
        (0.0, "later"),
        (None, "later"),
    ],
    ids=str,
)
def test_succession_readiness_level_follows_the_score(pct: float | None, level: str) -> None:
    assert suggest_readiness(pct) == level


# --- Succession warnings ------------------------------------------------------------------------


def test_no_plan_is_the_only_warning_without_a_plan() -> None:
    w = succession_warnings(has_plan=False, has_incumbent=False, successor_readiness=[])
    assert w == ["no_plan"]


def test_vacant_and_empty_plan_warns_twice() -> None:
    w = succession_warnings(has_plan=True, has_incumbent=False, successor_readiness=[])
    assert w == ["vacant", "no_successor"]


def test_plan_without_a_ready_successor_warns() -> None:
    w = succession_warnings(
        has_plan=True, has_incumbent=True, successor_readiness=["later", "one_to_two_years"]
    )
    assert w == ["no_ready_successor"]


def test_covered_position_has_no_warning() -> None:
    w = succession_warnings(
        has_plan=True, has_incumbent=True, successor_readiness=["later", "ready_now"]
    )
    assert w == []


# --- Internal moves -----------------------------------------------------------------------------

PATHS = [PathSteps("eng", [(1, "Engineer"), (2, "Senior Engineer"), (3, "Staff Engineer")])]


def test_later_step_on_the_same_path_is_a_promotion() -> None:
    assert classify_move("Engineer", "Senior Engineer", PATHS) == "promotion"
    assert classify_move("  engineer ", "STAFF  engineer", PATHS) == "promotion"


def test_same_or_earlier_step_is_lateral() -> None:
    assert classify_move("Senior Engineer", "Engineer", PATHS) == "lateral"
    assert classify_move("Engineer", "Engineer", PATHS) == "lateral"


def test_titles_outside_any_path_are_lateral() -> None:
    assert classify_move("Engineer", "Account Executive", PATHS) == "lateral"
    assert classify_move("", "Senior Engineer", PATHS) == "lateral"
    assert classify_move("Engineer", "Senior Engineer", []) == "lateral"


# --- Resource policy ------------------------------------------------------------------------------


def person(role: Role, employee_id: int | None = 10, user_id: int = 100) -> Principal:
    return Principal(
        user_id=user_id,
        email="x@corvane.example",
        display_name="X",
        role=role,
        employee_id=employee_id,
        session_id=1,
    )


def test_role_permissions_match_the_plan() -> None:
    employee, manager = person(Role.EMPLOYEE), person(Role.MANAGER)
    hr = person(Role.HR_SPECIALIST)
    assert employee.has(Permission.CAREER_USE) and not employee.has(Permission.CAREER_TEAM)
    assert not employee.has(Permission.CAREER_MANAGE)
    assert manager.has(Permission.CAREER_TEAM) and not manager.has(Permission.CAREER_MANAGE)
    assert hr.has(Permission.CAREER_MANAGE) and hr.has(Permission.CAREER_TEAM)
    for role in (Role.SYSTEM_ADMIN, Role.AUDITOR):
        assert not person(role).has(Permission.CAREER_USE)


def test_nominating_yourself_is_always_denied() -> None:
    for role in (Role.MANAGER, Role.HR_SPECIALIST, Role.HR_ADMIN):
        p = person(role, employee_id=7)
        assert policy.nominate_denial(p, 7, frozenset({7})) == "self_nomination"


def test_manager_nominates_reports_only_and_hr_anyone() -> None:
    manager, hr = person(Role.MANAGER), person(Role.HR_SPECIALIST)
    team = frozenset({21, 22})
    assert policy.nominate_denial(manager, 21, team) is None
    assert policy.nominate_denial(manager, 99, team) == "out_of_scope"
    assert policy.nominate_denial(hr, 99, frozenset()) is None


def test_the_nominator_and_the_nominee_cannot_decide() -> None:
    hr = person(Role.HR_SPECIALIST, employee_id=5, user_id=50)
    assert policy.decide_denial(hr, employee_id=8, nominator_user_id=50) == "self_review"
    assert policy.decide_denial(hr, employee_id=5, nominator_user_id=77) == "self_approval"
    assert policy.decide_denial(hr, employee_id=8, nominator_user_id=77) is None


def test_only_the_nominator_or_hr_withdraws() -> None:
    manager = person(Role.MANAGER, user_id=11)
    assert policy.withdraw_denial(manager, 11) is None
    assert policy.withdraw_denial(manager, 12) == "not_nominator"
    assert policy.withdraw_denial(person(Role.HR_ADMIN, user_id=1), 12) is None


def test_the_hiring_manager_cannot_apply_and_neither_can_an_account_without_employee() -> None:
    p = person(Role.MANAGER, employee_id=3)
    assert policy.apply_denial(p, 3) == "hiring_manager"
    assert policy.apply_denial(p, 4) is None
    assert policy.apply_denial(person(Role.EMPLOYEE, employee_id=None), 4) == "no_employee_record"


def test_hr_cannot_name_themselves_as_successor() -> None:
    hr = person(Role.HR_ADMIN, employee_id=9)
    assert policy.successor_denial(hr, 9) == "self_successor"
    assert policy.successor_denial(hr, 10) is None
