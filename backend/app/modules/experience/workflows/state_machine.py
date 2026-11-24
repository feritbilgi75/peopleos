"""Workflow state machine as data (pure domain; FR-WORKFLOW-003).

Every allowed move is a row in ``TRANSITIONS``. Anything else is an invalid transition,
so tests can enumerate the full state × action space, and the workflow builder changes
*steps* (data) without changing this code.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class State(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Action(StrEnum):
    SUBMIT = "submit"  # requester
    ROUTE = "route"  # system: first approval step created
    APPROVE = "approve"  # assignee of the current step
    REJECT = "reject"  # assignee of the current step, reason required
    CANCEL = "cancel"  # requester or HR, before a final decision
    START = "start"  # system: approved request with a fulfilment step
    COMPLETE = "complete"  # fulfilment assignee


class Guard(StrEnum):
    NONE = "none"
    MORE_STEPS = "more_steps"
    LAST_STEP = "last_step"


@dataclass(frozen=True)
class Transition:
    source: State
    action: Action
    guard: Guard
    target: State


TRANSITIONS: tuple[Transition, ...] = (
    Transition(State.DRAFT, Action.SUBMIT, Guard.NONE, State.SUBMITTED),
    Transition(State.SUBMITTED, Action.ROUTE, Guard.NONE, State.PENDING_APPROVAL),
    Transition(State.PENDING_APPROVAL, Action.APPROVE, Guard.MORE_STEPS, State.PENDING_APPROVAL),
    Transition(State.PENDING_APPROVAL, Action.APPROVE, Guard.LAST_STEP, State.APPROVED),
    Transition(State.PENDING_APPROVAL, Action.REJECT, Guard.NONE, State.REJECTED),
    Transition(State.DRAFT, Action.CANCEL, Guard.NONE, State.CANCELLED),
    Transition(State.SUBMITTED, Action.CANCEL, Guard.NONE, State.CANCELLED),
    Transition(State.PENDING_APPROVAL, Action.CANCEL, Guard.NONE, State.CANCELLED),
    Transition(State.APPROVED, Action.START, Guard.NONE, State.IN_PROGRESS),
    Transition(State.IN_PROGRESS, Action.COMPLETE, Guard.NONE, State.COMPLETED),
)

TERMINAL = frozenset({State.REJECTED, State.COMPLETED, State.CANCELLED})
# APPROVED is terminal only for definitions without a fulfilment step.


class InvalidTransition(Exception):
    def __init__(self, state: State, action: Action) -> None:
        super().__init__(f"Cannot {action.value} a request that is {state.value}.")
        self.state = state
        self.action = action


def next_state(state: State, action: Action, *, more_steps: bool = False) -> State:
    for t in TRANSITIONS:
        if t.source is not state or t.action is not action:
            continue
        if t.guard is Guard.MORE_STEPS and not more_steps:
            continue
        if t.guard is Guard.LAST_STEP and more_steps:
            continue
        return t.target
    raise InvalidTransition(state, action)


def allowed_actions(state: State) -> frozenset[Action]:
    return frozenset(t.action for t in TRANSITIONS if t.source is state)
