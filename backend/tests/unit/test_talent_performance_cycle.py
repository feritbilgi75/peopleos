"""Pure review cycle rules (Module 2, slice 2.2.3): state machine, ratings, dates."""

from __future__ import annotations

import itertools
from datetime import date

import pytest

from app.modules.talent.performance import cycle as c


def test_cycle_moves_one_step_forward_only() -> None:
    order = list(c.STATUSES)
    for current, target in itertools.pairwise(order):
        c.check_transition(current, target)  # each next step is allowed
    for i, current in enumerate(order):
        for j, target in enumerate(order):
            if j != i + 1:
                with pytest.raises(c.CycleRuleError) as exc:
                    c.check_transition(current, target)
                assert exc.value.code == "invalid_transition"


def test_state_machine_is_data() -> None:
    assert c.TRANSITIONS == {
        "draft": "goal_setting",
        "goal_setting": "self_review",
        "self_review": "manager_review",
        "manager_review": "calibration",
        "calibration": "released",
        "released": None,
    }
    assert c.next_status("released") is None


def test_unknown_status_is_refused() -> None:
    with pytest.raises(c.CycleRuleError) as exc:
        c.check_transition("draft", "archived")
    assert exc.value.code == "unknown_status"


def test_each_phase_opens_its_own_actions() -> None:
    assert c.allows("self_review", "self_review") and not c.allows("manager_review", "self_review")
    assert c.allows("manager_review", "manager_review") and not c.allows(
        "self_review", "manager_review"
    )
    assert c.allows("calibration", "calibrate") and not c.allows("released", "calibrate")
    # goals lock once calibration starts; nothing opens in draft or after release
    for status in ("goal_setting", "self_review", "manager_review"):
        assert c.allows(status, "goals")
    for status in ("draft", "calibration", "released"):
        assert not c.allows(status, "goals")
    assert not c.PHASES["released"] and not c.PHASES["draft"]


def test_ratings_are_one_to_five_for_known_competencies() -> None:
    c.check_ratings({"delivery": 3, "growth": 5}, 4, final=True)
    for bad in ({"delivery": 0}, {"delivery": 6}, {"delivery": True}):
        with pytest.raises(c.CycleRuleError) as exc:
            c.check_ratings(bad, None, final=False)  # type: ignore[arg-type]
        assert exc.value.code == "rating_range"
    with pytest.raises(c.CycleRuleError) as exc:
        c.check_ratings({"charisma": 3}, None, final=False)
    assert exc.value.code == "unknown_competency"
    with pytest.raises(c.CycleRuleError):
        c.check_ratings({}, 6, final=False)


def test_a_submitted_review_needs_an_overall_rating() -> None:
    c.check_ratings({}, None, final=False)  # a draft may be empty
    with pytest.raises(c.CycleRuleError) as exc:
        c.check_ratings({"delivery": 3}, None, final=True)
    assert exc.value.code == "overall_required"


def test_calibrated_rating_wins_but_is_never_automatic() -> None:
    assert c.final_rating(3, None) == 3
    assert c.final_rating(3, 4) == 4
    assert c.final_rating(5, 2) == 2
    assert c.rating_label(1) == "Needs improvement"
    assert len(c.RATING_LABELS) == 5  # a fixed scale, no forced distribution


def test_dates_must_make_sense() -> None:
    c.check_dates(date(2026, 7, 1), date(2026, 12, 31), date(2026, 12, 15), date(2026, 12, 31))
    with pytest.raises(c.CycleRuleError) as exc:
        c.check_dates(date(2026, 7, 1), date(2026, 7, 1), date(2026, 7, 1), date(2026, 7, 2))
    assert exc.value.code == "period_dates"
    with pytest.raises(c.CycleRuleError):
        c.check_dates(date(2026, 7, 1), date(2026, 12, 31), date(2026, 6, 1), date(2026, 12, 31))
    with pytest.raises(c.CycleRuleError):
        c.check_dates(date(2026, 7, 1), date(2026, 12, 31), date(2026, 12, 20), date(2026, 12, 10))
