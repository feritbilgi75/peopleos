"""Unit tests for the pure learning rules (levels, gaps, suggestions, certification expiry)."""

from __future__ import annotations

import inspect
from datetime import date

import pytest

from app.modules.talent.learning import levels, recommend
from app.modules.talent.learning.levels import GapItem, Requirement
from app.modules.talent.learning.recommend import (
    CertificationFact,
    CourseOption,
    EnrolmentFact,
)

TODAY = date(2026, 11, 24)


def gap(skill: str, required: int, current: int, weight: int = 1) -> GapItem:
    return GapItem(skill, skill.title(), required, current, max(0, required - current), weight)


def course(key: str, skill: str, target: int, hours: int = 10) -> CourseOption:
    return CourseOption(key, f"Course {key}", skill, target, hours)


def suggest(gaps, courses, enrolments=(), certs=(), limit=5):  # type: ignore[no-untyped-def]
    return recommend.recommend(
        gaps=gaps,
        courses=courses,
        enrolments=enrolments,
        certifications=certs,
        step_title="Senior analyst",
        today=TODAY,
        limit=limit,
    )


# --- levels ---------------------------------------------------------------------------


def test_manager_assessment_sets_level() -> None:
    assert levels.next_level(3, "manager", 5) == levels.LevelChange(5, True)
    assert levels.next_level(4, "manager", 2) == levels.LevelChange(2, True)  # down is allowed
    assert levels.next_level(None, "manager", 3) == levels.LevelChange(3, True)
    assert levels.next_level(3, "manager", 3).changed is False


@pytest.mark.parametrize("current", [None, 1, 3, 5])
def test_self_assessment_does_not_change_level(current: int | None) -> None:
    for level in range(1, 6):
        result = levels.next_level(current, "self", level)
        assert result.new_level == current
        assert result.changed is False


@pytest.mark.parametrize("source", ["course", "certification"])
def test_passed_course_raises_level_never_lowers(source: str) -> None:
    assert levels.next_level(2, source, 4) == levels.LevelChange(4, True)
    assert levels.next_level(None, source, 3) == levels.LevelChange(3, True)
    assert levels.next_level(5, source, 3) == levels.LevelChange(5, False)  # never lowers


def test_level_outside_range_is_rejected() -> None:
    for bad in (0, 6, -1):
        with pytest.raises(ValueError):
            levels.next_level(3, "manager", bad)


def test_unknown_source_is_rejected() -> None:
    with pytest.raises(ValueError):
        levels.next_level(3, "wizard", 3)


def test_expired_certification_does_not_grant_level() -> None:
    expired = levels.certification_status(date(2026, 11, 1), False, TODAY)
    revoked = levels.certification_status(date(2027, 6, 1), True, TODAY)
    valid = levels.certification_status(date(2027, 6, 1), False, TODAY)
    expiring = levels.certification_status(date(2026, 12, 20), False, TODAY)
    open_ended = levels.certification_status(None, False, TODAY)
    assert not levels.grants_level_now(expired)
    assert not levels.grants_level_now(revoked)
    assert levels.grants_level_now(valid)
    assert levels.grants_level_now(expiring)
    assert levels.grants_level_now(open_ended)


def test_certification_status_boundaries_on_the_clock_date() -> None:
    assert levels.certification_status(TODAY, False, TODAY).code == levels.EXPIRING  # last day
    assert levels.certification_status(date(2026, 11, 23), False, TODAY).code == levels.EXPIRED
    sixty = date(2027, 1, 23)  # exactly 60 days
    assert (sixty - TODAY).days == 60
    assert levels.certification_status(sixty, False, TODAY).code == levels.EXPIRING
    assert levels.certification_status(date(2027, 1, 24), False, TODAY).code == levels.VALID
    assert (
        levels.certification_status(date(2026, 12, 4), False, TODAY).text == "Expiring in 10 days"
    )
    assert (
        levels.certification_status(date(2026, 11, 20), False, TODAY).text == "Expired 4 days ago"
    )


def test_reminder_thresholds_are_due_once() -> None:
    assert levels.due_reminders(70, []) == []
    assert levels.due_reminders(60, []) == [60]
    assert levels.due_reminders(45, []) == [60]
    assert levels.due_reminders(20, []) == [60, 30]
    assert levels.due_reminders(0, []) == [60, 30, 0]
    assert levels.due_reminders(-5, [60]) == [30, 0]
    assert levels.due_reminders(20, [60, 30]) == []


# --- gaps -----------------------------------------------------------------------------


def test_gap_counts_missing_skill_as_zero() -> None:
    reqs = [Requirement("sql", "SQL", 4, 3), Requirement("python", "Python", 3, 1)]
    items = levels.skill_gaps(reqs, {"python": 5})
    assert [(i.skill_key, i.current, i.gap) for i in items] == [("sql", 0, 4), ("python", 5, 0)]
    assert items[0].weight == 3 and items[0].required == 4


def test_gap_never_negative() -> None:
    items = levels.skill_gaps([Requirement("sql", "SQL", 2, 1)], {"sql": 5})
    assert items[0].gap == 0


# --- suggestions ----------------------------------------------------------------------


def test_recommend_ranks_by_weighted_gap_then_hours() -> None:
    gaps = [gap("sql", 4, 2, weight=1), gap("python", 5, 2, weight=2), gap("cloud", 4, 2, weight=1)]
    courses = [
        course("sql-1", "sql", 4, hours=14),
        course("py-1", "python", 5, hours=24),
        course("cloud-b", "cloud", 4, hours=12),
        course("cloud-a", "cloud", 4, hours=12),
        course("sql-short", "sql", 4, hours=6),
    ]
    items = suggest(gaps, courses)
    # python: 3 x 2 = 6 first. sql and cloud: 2 x 1 = 2 each; shorter first, then key.
    assert [i.course_key for i in items] == ["py-1", "sql-short", "cloud-a", "cloud-b", "sql-1"]
    assert items[0].priority == 6


def test_recommend_skips_completed_and_enrolled() -> None:
    gaps = [gap("sql", 4, 1), gap("python", 4, 1), gap("cloud", 4, 1), gap("ux", 4, 1)]
    courses = [
        course("sql-1", "sql", 4),
        course("py-1", "python", 4),
        course("cloud-1", "cloud", 4),
        course("ux-1", "ux", 4),
    ]
    enrolments = [
        EnrolmentFact("sql-1", "completed", "pass"),
        EnrolmentFact("py-1", "enrolled", None),
        EnrolmentFact("cloud-1", "completed", "fail"),  # failed: may try again
        EnrolmentFact("ux-1", "withdrawn", None),  # withdrawn: may try again
    ]
    items = suggest(gaps, courses, enrolments)
    assert {i.course_key for i in items} == {"cloud-1", "ux-1"}


def test_recommend_ignores_courses_that_do_not_aim_higher() -> None:
    items = suggest([gap("sql", 4, 3)], [course("sql-low", "sql", 3), course("sql-4", "sql", 4)])
    assert [i.course_key for i in items] == ["sql-4"]


def test_recommend_ignores_skills_without_a_gap() -> None:
    assert suggest([gap("sql", 3, 4)], [course("sql-1", "sql", 5)]) == []


def test_recommend_adds_renewal_for_expiring_certification() -> None:
    certs = [
        CertificationFact(1, "Cloud practitioner", date(2026, 12, 10), False),  # 16 days
        CertificationFact(2, "First aid", date(2027, 1, 23), False),  # exactly 60 days
        CertificationFact(3, "Security basics", date(2027, 1, 24), False),  # 61 days: no
        CertificationFact(4, "Forklift", date(2026, 12, 1), True),  # revoked: no
        CertificationFact(5, "Open ended", None, False),  # no expiry: no
        CertificationFact(6, "Old licence", date(2026, 11, 14), False),  # expired 10 days ago
    ]
    items = suggest([], [], certs=certs)
    assert [i.certification_id for i in items] == [1, 2, 6]
    assert all(i.kind == "renewal" for i in items)
    assert "expires in 16 days" in items[0].reason
    assert "expired 10 days ago" in items[2].reason


def test_recommend_puts_renewals_first_and_caps_at_five() -> None:
    gaps = [gap(f"s{i}", 5, 1) for i in range(6)]
    courses = [course(f"c{i}", f"s{i}", 5) for i in range(6)]
    certs = [CertificationFact(9, "Cloud practitioner", date(2026, 12, 1), False)]
    items = suggest(gaps, courses, certs=certs)
    assert len(items) == 5
    assert items[0].kind == "renewal"
    assert [i.kind for i in items[1:]] == ["course"] * 4


def test_recommend_reason_names_skill_levels_and_course() -> None:
    items = suggest([gap("data analysis", 4, 2)], [course("data-201", "data analysis", 4, 12)])
    assert items[0].reason == (
        "Data Analysis: you are at level 2, Senior analyst needs 4. "
        "This course targets level 4 (12 h)."
    )
    part = suggest([gap("sql", 5, 2)], [course("sql-1", "sql", 4, 14)])
    assert "needs 5" in part[0].reason and "closes part of the gap" in part[0].reason


def test_recommend_signature_has_no_personal_fields() -> None:
    params = set(inspect.signature(recommend.recommend).parameters)
    assert params == {
        "gaps",
        "courses",
        "enrolments",
        "certifications",
        "step_title",
        "today",
        "limit",
    }
    for forbidden in (
        "name",
        "age",
        "gender",
        "birth",
        "email",
        "employee",
        "nationality",
        "health",
    ):
        assert not any(forbidden in p for p in params)
    for cls in (CourseOption, EnrolmentFact, CertificationFact, GapItem):
        for field in inspect.signature(cls).parameters:
            assert field not in {"employee_id", "age", "gender", "birth_date", "email", "name"} or (
                cls is CertificationFact and field == "name"  # the certification's own title
            )


def test_recommend_is_deterministic() -> None:
    gaps = [gap("sql", 4, 1, 2), gap("python", 4, 1, 2), gap("cloud", 5, 1, 1)]
    courses = [course("a", "sql", 4), course("b", "python", 4), course("c", "cloud", 5)]
    first = suggest(gaps, courses)
    for _ in range(3):
        assert suggest(list(reversed(gaps)), list(reversed(courses))) == first
