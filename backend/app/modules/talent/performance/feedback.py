"""Module 2 performance: 360 degree feedback rules (pure).

Answers are anonymous. This file only ever sees ratings and comments, never who wrote
them. A summary is shown only when at least ``MIN_RESPONSES`` answers exist. Below that
it returns the count and nothing else, so one answer can never be read as a person's.

Two more rules stop a reader from working one answer out by difference:
- The summary is shown only after the feedback phase has closed (``summary_open``). By
  then no answer can be added, so the numbers never move by one answer.
- The person who asks and the subject's managers cannot answer. They read the summary,
  so their own known answer would shrink the group the others hide in.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from app.modules.talent.performance.cycle import COMPETENCIES

MIN_RESPONSES = 5
# Feedback is open in the earlier phases (see ``cycle.PHASES``); the summary waits for these.
SUMMARY_PHASES = frozenset({"calibration", "released"})
MIN_PROVIDERS = 3
MAX_PROVIDERS = 8
MAX_NOTE = 1000


class FeedbackRuleError(Exception):
    """A feedback rule is broken. ``code`` is stable; the API answers 422."""

    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


@dataclass(frozen=True)
class Summary360:
    responses: int
    minimum: int
    suppressed: bool
    averages: dict[str, float] = field(default_factory=dict)
    overall_average: float | None = None
    comments: list[str] = field(default_factory=list)


def summarise(
    answers: Sequence[tuple[Mapping[str, int], str | None]], *, minimum: int = MIN_RESPONSES
) -> Summary360:
    """Average per competency and the comments, or only the count when too few answered.

    Comments are sorted by text, not by arrival, so their order says nothing about who
    answered first.
    """
    count = len(answers)
    if count < minimum:
        return Summary360(responses=count, minimum=minimum, suppressed=True)
    averages: dict[str, float] = {}
    for key in COMPETENCIES:
        values = [r[key] for r, _ in answers if key in r]
        if values:
            averages[key] = round(sum(values) / len(values), 2)
    overall = round(sum(averages.values()) / len(averages), 2) if averages else None
    comments = sorted(c.strip() for _, c in answers if c and c.strip())
    return Summary360(count, minimum, False, averages, overall, comments)


def summary_open(status: str) -> bool:
    """True once the feedback phase of the cycle is over."""
    return status in SUMMARY_PHASES


def check_providers(
    subject_id: int,
    provider_ids: Sequence[int],
    already_asked: int = 0,
    *,
    not_allowed: Collection[int] = (),
) -> None:
    """3 to 8 different people, none of them the subject, 8 in total at most.

    ``not_allowed`` holds the person asking and the subject's managers.
    """
    if len(provider_ids) < MIN_PROVIDERS or len(provider_ids) > MAX_PROVIDERS:
        raise FeedbackRuleError(
            "provider_count",
            f"Ask between {MIN_PROVIDERS} and {MAX_PROVIDERS} people.",
            "provider_employee_ids",
        )
    if len(set(provider_ids)) != len(provider_ids):
        raise FeedbackRuleError(
            "provider_duplicate", "Each person can be asked once.", "provider_employee_ids"
        )
    if subject_id in provider_ids:
        raise FeedbackRuleError(
            "provider_is_subject", "You cannot ask the person themself.", "provider_employee_ids"
        )
    if any(pid in not_allowed for pid in provider_ids):
        raise FeedbackRuleError(
            "respondent_not_allowed",
            "You cannot ask yourself or the person's managers.",
            "provider_employee_ids",
        )
    if already_asked + len(provider_ids) > MAX_PROVIDERS:
        raise FeedbackRuleError(
            "provider_total",
            f"At most {MAX_PROVIDERS} people can be asked per person.",
            "provider_employee_ids",
        )


def check_answer(ratings: Mapping[str, int], comments: str | None) -> None:
    """At least one rating, each 1-5 for a known competency."""
    if not ratings:
        raise FeedbackRuleError("ratings_required", "Rate at least one area.", "ratings")
    for key, value in ratings.items():
        if key not in COMPETENCIES:
            raise FeedbackRuleError("unknown_competency", f"Unknown competency: {key}.", "ratings")
        if isinstance(value, bool) or not 1 <= value <= 5:
            raise FeedbackRuleError("rating_range", "Ratings run from 1 to 5.", "ratings")
    if comments is not None and len(comments) > MAX_NOTE * 4:
        raise FeedbackRuleError("comment_length", "That comment is too long.", "comments")
