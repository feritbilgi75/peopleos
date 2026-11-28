"""Pure 360 feedback rules (Module 2, slice 2.2.3): anonymity threshold and validation."""

from __future__ import annotations

import inspect

import pytest

from app.modules.talent.performance import feedback as f


def answers(n: int) -> list[tuple[dict[str, int], str | None]]:
    return [({"delivery": 3 + (i % 3), "growth": 4}, f"comment {i}") for i in range(n)]


def test_summary_hidden_below_five_answers() -> None:
    for n in (0, 1, 2, 3, 4):
        s = f.summarise(answers(n))
        assert s.suppressed
        assert s.responses == n
        assert s.averages == {} and s.overall_average is None and s.comments == []


def test_summary_shown_from_five_answers() -> None:
    s = f.summarise(answers(6))
    assert not s.suppressed
    assert s.responses == 6
    assert s.averages["delivery"] == 4.0  # (3 + 4 + 5 + 3 + 4 + 5) / 6
    assert s.averages["growth"] == 4.0
    assert s.overall_average == 4.0
    assert len(s.comments) == 6


def test_threshold_is_five_and_can_be_raised_not_bypassed() -> None:
    assert f.MIN_RESPONSES == 5
    assert f.summarise(answers(4)).suppressed
    assert not f.summarise(answers(5)).suppressed
    assert f.summarise(answers(6), minimum=7).suppressed
    assert not f.summarise(answers(7), minimum=7).suppressed


def test_summary_only_after_feedback_closes() -> None:
    for status in ("draft", "goal_setting", "self_review", "manager_review"):
        assert not f.summary_open(status)
    for status in ("calibration", "released"):
        assert f.summary_open(status)


def test_comments_are_sorted_not_in_arrival_order() -> None:
    got = f.summarise(
        [({"delivery": 3}, "zebra"), ({"delivery": 3}, "apple"), ({"delivery": 3}, "mango")],
        minimum=3,
    )
    assert got.comments == ["apple", "mango", "zebra"]


def test_summary_input_has_no_identity() -> None:
    """The function only takes ratings and text: nothing about who wrote them."""
    params = inspect.signature(f.summarise).parameters
    assert list(params) == ["answers", "minimum"]
    assert not hasattr(f.Summary360, "provider_id")


def test_blank_comments_are_skipped() -> None:
    s = f.summarise(
        [({"delivery": 3}, None), ({"delivery": 3}, "  "), ({"delivery": 3}, "ok")], minimum=3
    )
    assert s.comments == ["ok"]


def test_provider_count_between_three_and_eight() -> None:
    f.check_providers(1, [2, 3, 4])
    f.check_providers(1, list(range(2, 10)))
    for bad in ([2, 3], list(range(2, 11))):
        with pytest.raises(f.FeedbackRuleError) as exc:
            f.check_providers(1, bad)
        assert exc.value.code == "provider_count"


def test_subject_cannot_be_a_provider_and_duplicates_are_refused() -> None:
    with pytest.raises(f.FeedbackRuleError) as exc:
        f.check_providers(1, [1, 2, 3])
    assert exc.value.code == "provider_is_subject"
    with pytest.raises(f.FeedbackRuleError) as exc:
        f.check_providers(1, [2, 2, 3])
    assert exc.value.code == "provider_duplicate"


def test_requester_and_the_subjects_managers_cannot_answer() -> None:
    f.check_providers(1, [2, 3, 4], not_allowed={5, 6})
    for blocked in (5, 6):
        with pytest.raises(f.FeedbackRuleError) as exc:
            f.check_providers(1, [2, 3, blocked], not_allowed={5, 6})
        assert exc.value.code == "respondent_not_allowed"


def test_total_providers_capped_across_requests() -> None:
    f.check_providers(1, [2, 3, 4], already_asked=5)
    with pytest.raises(f.FeedbackRuleError) as exc:
        f.check_providers(1, [2, 3, 4], already_asked=6)
    assert exc.value.code == "provider_total"


def test_answer_needs_a_valid_rating() -> None:
    f.check_answer({"delivery": 4}, None)
    for bad, code in (
        ({}, "ratings_required"),
        ({"delivery": 9}, "rating_range"),
        ({"x": 3}, "unknown_competency"),
    ):
        with pytest.raises(f.FeedbackRuleError) as exc:
            f.check_answer(bad, None)
        assert exc.value.code == code
