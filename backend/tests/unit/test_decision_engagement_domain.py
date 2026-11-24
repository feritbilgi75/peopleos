"""Decision scoring, sentiment and anonymity aggregation (pure domain)."""

from __future__ import annotations

import inspect

import pytest

from app.modules.experience.decision import scoring
from app.modules.experience.decision.scoring import RequiredSkill, score, suggest_courses
from app.modules.experience.engagement import aggregation, sentiment
from app.modules.talent.ports import CourseDTO, SkillDTO

REQS = [RequiredSkill("python", 4, 5), RequiredSkill("sql", 4, 3), RequiredSkill("comm", 3, 2)]


def test_breakdown_sums_to_total_and_max_is_100() -> None:
    r = score({"python": 2, "sql": 5, "comm": 3}, REQS)
    assert round(sum(c.points for c in r.contributions), 1) == r.score
    assert round(sum(c.max_points for c in r.contributions), 1) == 100.0
    assert [c.skill_key for c in r.gaps] == ["python"]
    assert r.score == 75.0  # python 50/2 + sql 30 + comm 20


@pytest.mark.parametrize("weights", [[1, 1, 1], [3, 3, 3, 3, 3, 3, 3], [5, 1], [2, 2, 2, 1, 5, 4]])
def test_allocation_always_sums_to_100(weights: list[int]) -> None:
    reqs = [RequiredSkill(f"s{i}", 3, w) for i, w in enumerate(weights)]
    full = score({f"s{i}": 5 for i in range(len(weights))}, reqs)
    assert full.score == 100.0
    assert round(sum(c.max_points for c in full.contributions), 1) == 100.0


def test_overqualification_earns_no_extra_and_missing_skill_earns_nothing() -> None:
    assert score({"python": 5, "sql": 5, "comm": 5}, REQS).score == 100.0
    assert score({}, REQS).score == 0.0
    assert score({}, []).score == 0.0


def test_inputs_cannot_include_protected_attributes() -> None:
    for fn in (scoring.score, scoring.suggest_courses, scoring.explain):
        params = set(inspect.signature(fn).parameters)
        assert not params & scoring.PROTECTED_ATTRIBUTES
    for dto in (RequiredSkill, SkillDTO, CourseDTO):
        assert not set(dto.__dataclass_fields__) & scoring.PROTECTED_ATTRIBUTES


def test_course_suggestions_address_gaps() -> None:
    courses = [
        CourseDTO("py-2", "Py 2", "python", 3, 10),
        CourseDTO("py-4", "Py 4", "python", 4, 20),
        CourseDTO("py-5", "Py 5", "python", 5, 30),
        CourseDTO("sql-2", "SQL", "sql", 2, 5),
    ]
    r = score({"python": 2, "sql": 1, "comm": 3}, REQS)
    picks = {s.addresses.skill_key: s.course.key for s in suggest_courses(r, courses)}
    assert picks == {"python": "py-4", "sql": "sql-2"}  # smallest that reaches; else best


@pytest.mark.parametrize(
    "text,label",
    [
        ("My manager is supportive and helpful", "positive"),
        ("Too many meetings, I am overworked and tired", "negative"),
        ("The office is not good", "negative"),
        ("We moved to floor three", "neutral"),
        ("not bad at all", "positive"),
    ],
)
def test_sentiment(text: str, label: str) -> None:
    assert sentiment.analyse(text).label == label


def test_aggregation() -> None:
    assert not aggregation.visible(4, 5) and aggregation.visible(5, 5)
    st = aggregation.scale_stats([1, 5, 5, 3])
    assert st.average == 3.5 and st.distribution == {1: 1, 2: 0, 3: 1, 4: 0, 5: 2}
    assert aggregation.text_stats(["positive", "negative", "positive"]).sentiment == {
        "positive": 2,
        "neutral": 0,
        "negative": 1,
    }
