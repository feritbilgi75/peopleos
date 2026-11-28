"""Module 2 performance: review cycle state machine and rating rules (pure).

The state machine is data: ``TRANSITIONS`` maps a status to the only status that may
follow it. Which action is open in which phase is data too (``PHASES``). There is no
forced rating distribution and no automatic rating: people write ratings, HR may
calibrate them, and a released rating never changes.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

STATUSES = ("draft", "goal_setting", "self_review", "manager_review", "calibration", "released")
TRANSITIONS: dict[str, str | None] = {
    "draft": "goal_setting",
    "goal_setting": "self_review",
    "self_review": "manager_review",
    "manager_review": "calibration",
    "calibration": "released",
    "released": None,
}

# Which actions each phase allows.
PHASES: dict[str, frozenset[str]] = {
    "draft": frozenset(),
    "goal_setting": frozenset({"goals", "feedback"}),
    "self_review": frozenset({"goals", "feedback", "self_review"}),
    "manager_review": frozenset({"goals", "feedback", "manager_review"}),
    "calibration": frozenset({"calibrate"}),
    "released": frozenset(),
}

COMPETENCIES = ("delivery", "collaboration", "ownership", "communication", "growth")
COMPETENCY_LABELS = {
    "delivery": "Delivery",
    "collaboration": "Collaboration",
    "ownership": "Ownership",
    "communication": "Communication",
    "growth": "Growth",
}
RATING_LABELS = {
    1: "Needs improvement",
    2: "Partly meets expectations",
    3: "Meets expectations",
    4: "Exceeds expectations",
    5: "Outstanding",
}
MAX_COMMENT = 4000


class CycleRuleError(Exception):
    """A cycle or rating rule is broken. ``code`` is stable; the API answers 409 or 422."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def next_status(current: str) -> str | None:
    return TRANSITIONS.get(current)


def check_transition(current: str, target: str) -> None:
    """Forward only, one step at a time."""
    if target not in TRANSITIONS:
        raise CycleRuleError("unknown_status", "Unknown cycle status.", "status")
    if TRANSITIONS.get(current) != target:
        raise CycleRuleError("invalid_transition", f"A {current} cycle cannot move to {target}.")


def allows(status: str, action: str) -> bool:
    return action in PHASES.get(status, frozenset())


def check_ratings(ratings: Mapping[str, int], overall: int | None, *, final: bool) -> None:
    """Every rating is 1-5 for a known competency. A submitted review needs an overall rating."""
    for key, value in ratings.items():
        if key not in COMPETENCIES:
            raise CycleRuleError("unknown_competency", f"Unknown competency: {key}.", "ratings")
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5:
            raise CycleRuleError("rating_range", "Ratings run from 1 to 5.", "ratings")
    if overall is not None and not 1 <= overall <= 5:
        raise CycleRuleError("rating_range", "The overall rating runs from 1 to 5.", "overall")
    if final and overall is None:
        raise CycleRuleError(
            "overall_required", "Give an overall rating before you submit.", "overall"
        )


def final_rating(overall: int, calibrated: int | None) -> int:
    """The rating that is released: HR's calibrated value when there is one."""
    return calibrated if calibrated is not None else overall


def rating_label(value: int) -> str:
    return RATING_LABELS[value]


def check_dates(period_start: date, period_end: date, self_due: date, manager_due: date) -> None:
    if period_end <= period_start:
        raise CycleRuleError("period_dates", "The period must end after it starts.", "period_end")
    if self_due < period_start:
        raise CycleRuleError(
            "due_dates", "The self review cannot be due before the period starts.", "self_due"
        )
    if manager_due < self_due:
        raise CycleRuleError(
            "due_dates", "Manager reviews cannot be due before self reviews.", "manager_due"
        )
