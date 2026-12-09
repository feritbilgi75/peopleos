"""Module 2 recruitment and applicant tracking: pure pipeline state rules.

The state machine is data (``FORWARD``), so a test can read the rules without running a route.
Open stages move forward one step at a time. Any open stage may end as rejected or withdrawn.
``hired`` is reached only through the hire decision, never through a plain stage move.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

STAGES: tuple[str, ...] = (
    "applied",
    "screening",
    "interview",
    "offer",
    "hired",
    "rejected",
    "withdrawn",
)
OPEN_STAGES: tuple[str, ...] = ("applied", "screening", "interview", "offer")
TERMINAL_STAGES: frozenset[str] = frozenset({"hired", "rejected", "withdrawn"})
EXIT_STAGES: tuple[str, ...] = ("rejected", "withdrawn")

# The next stage for each open stage. Everything else is refused.
FORWARD: dict[str, str] = {
    "applied": "screening",
    "screening": "interview",
    "interview": "offer",
    "offer": "hired",
}
# The only step that needs a decision record instead of a stage move.
DECISION_ONLY: frozenset[tuple[str, str]] = frozenset({("offer", "hired")})

REQUISITION_STATUSES: tuple[str, ...] = (
    "draft",
    "pending",
    "open",
    "on_hold",
    "closed",
    "cancelled",
)
# Status changes HR may make with the status route (approval has its own routes).
STATUS_MOVES: dict[str, frozenset[str]] = {
    "open": frozenset({"on_hold", "closed", "cancelled"}),
    "on_hold": frozenset({"open", "closed", "cancelled"}),
    "draft": frozenset({"cancelled"}),
    "pending": frozenset({"cancelled"}),
}

INTERVIEW_KINDS: tuple[str, ...] = ("screening_call", "technical", "panel", "culture")
# Fixed criteria so feedback is structured and comparable. Each is rated 1-5.
FEEDBACK_CRITERIA: tuple[str, ...] = ("technical", "communication", "collaboration", "motivation")
RECOMMENDATIONS: tuple[str, ...] = ("strong_yes", "yes", "no", "strong_no")


class PipelineError(Exception):
    """A pipeline rule was broken. ``code`` is stable for the API and for tests."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_terminal(stage: str) -> bool:
    return stage in TERMINAL_STAGES


def allowed_targets(stage: str, *, via_decision: bool = False) -> tuple[str, ...]:
    """Stages an application may move to from ``stage``. Empty for a terminal stage."""
    if stage not in OPEN_STAGES:
        return ()
    out: list[str] = []
    nxt = FORWARD.get(stage)
    if nxt is not None and (via_decision or (stage, nxt) not in DECISION_ONLY):
        out.append(nxt)
    out.extend(EXIT_STAGES)
    return tuple(out)


def check_transition(src: str, dst: str, *, via_decision: bool = False) -> None:
    """Raise ``PipelineError`` unless ``src -> dst`` is allowed."""
    if src not in STAGES or dst not in STAGES:
        raise PipelineError("invalid_stage", f"Unknown stage: {src} or {dst}.")
    if is_terminal(src):
        raise PipelineError("invalid_transition", f"An application that is {src} cannot move.")
    if (src, dst) in DECISION_ONLY and not via_decision:
        raise PipelineError(
            "decision_required",
            "An offer ends with a hire decision. Record the decision instead of moving the stage.",
        )
    if dst not in allowed_targets(src, via_decision=via_decision):
        raise PipelineError(
            "invalid_transition", f"An application cannot move from {src} to {dst}."
        )


def requires_reason(dst: str) -> bool:
    """Ending an application is a decision about a person, so it carries a reason."""
    return dst in EXIT_STAGES


@dataclass(frozen=True)
class StageCount:
    stage: str
    count: int


def stage_counts(stages: Iterable[str]) -> list[StageCount]:
    """Count per stage in pipeline order, with zeros, so a board always shows every column."""
    seen: dict[str, int] = dict.fromkeys(STAGES, 0)
    for s in stages:
        if s in seen:
            seen[s] += 1
    return [StageCount(s, n) for s, n in seen.items()]


def requisition_move_allowed(src: str, dst: str) -> bool:
    return dst in STATUS_MOVES.get(src, frozenset())


def accepts_moves(requisition_status: str) -> bool:
    """A requisition takes applications and stage moves only while it is open."""
    return requisition_status == "open"


# Candidate erasure (FR-ATS-009). A hired person's data now lives in the employee record,
# and an application still in progress needs the person, so both block the erasure.
ERASE_BLOCKED_HIRED = "candidate_hired"
ERASE_BLOCKED_IN_PROGRESS = "candidate_in_progress"


def erase_blocker(stages: Iterable[str], *, hire_decided: bool) -> str | None:
    """None when the candidate's data may be erased, else a stable reason code."""
    seen = set(stages)
    if hire_decided or "hired" in seen:
        return ERASE_BLOCKED_HIRED
    if seen & set(OPEN_STAGES):
        return ERASE_BLOCKED_IN_PROGRESS
    return None
