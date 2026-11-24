"""Workflow domain: state machine (exhaustive), form validation, assignment policy."""

from __future__ import annotations

from datetime import date
from itertools import product

import pytest

from app.modules.experience.workflows import policy
from app.modules.experience.workflows.forms import (
    FieldSpec,
    FormError,
    check_schema,
    validate_payload,
    working_days,
)
from app.modules.experience.workflows.state_machine import (
    TERMINAL,
    TRANSITIONS,
    Action,
    InvalidTransition,
    State,
    next_state,
)
from app.platform.identity.permissions import Principal, Role

EXPECTED = {
    (State.DRAFT, Action.SUBMIT, False): State.SUBMITTED,
    (State.SUBMITTED, Action.ROUTE, False): State.PENDING_APPROVAL,
    (State.PENDING_APPROVAL, Action.APPROVE, True): State.PENDING_APPROVAL,
    (State.PENDING_APPROVAL, Action.APPROVE, False): State.APPROVED,
    (State.PENDING_APPROVAL, Action.REJECT, False): State.REJECTED,
    (State.PENDING_APPROVAL, Action.REJECT, True): State.REJECTED,
    (State.DRAFT, Action.CANCEL, False): State.CANCELLED,
    (State.SUBMITTED, Action.CANCEL, False): State.CANCELLED,
    (State.PENDING_APPROVAL, Action.CANCEL, False): State.CANCELLED,
    (State.PENDING_APPROVAL, Action.CANCEL, True): State.CANCELLED,
    (State.APPROVED, Action.START, False): State.IN_PROGRESS,
    (State.IN_PROGRESS, Action.COMPLETE, False): State.COMPLETED,
}


@pytest.mark.parametrize("state,action,more", list(product(State, Action, [False, True])))
def test_every_state_action_pair(state: State, action: Action, more: bool) -> None:
    """All 8 × 7 × 2 combinations: either the documented target or InvalidTransition."""
    key = (state, action, more)
    expected = EXPECTED.get(key) or (
        EXPECTED.get((state, action, False)) if action is not Action.APPROVE else None
    )
    if expected is None:
        with pytest.raises(InvalidTransition):
            next_state(state, action, more_steps=more)
    else:
        assert next_state(state, action, more_steps=more) is expected


def test_terminal_states_have_no_exits() -> None:
    for t in TRANSITIONS:
        assert t.source not in TERMINAL


SPECS = [
    FieldSpec("kind", "Kind", "select", options=("a", "b")),
    FieldSpec("when", "When", "date"),
    FieldSpec("amount", "Amount", "number", required=False),
    FieldSpec("note", "Note", "textarea", required=False),
]


def test_payload_is_cleaned_and_unknown_fields_dropped() -> None:
    out = validate_payload(SPECS, {"kind": "a", "when": "2026-12-01", "amount": "12.5", "x": 1})
    assert out == {"kind": "a", "when": "2026-12-01", "amount": "12.5"}


@pytest.mark.parametrize(
    "payload,field",
    [
        ({"when": "2026-12-01"}, "kind"),
        ({"kind": "c", "when": "2026-12-01"}, "kind"),
        ({"kind": "a", "when": "1 Dec"}, "when"),
        ({"kind": "a", "when": "2026-12-01", "amount": "NaN"}, "amount"),
        ({"kind": "a", "when": "2026-12-01", "amount": "abc"}, "amount"),
        ({"kind": "a", "when": "2026-12-01", "note": "x" * 2001}, "note"),
    ],
)
def test_payload_errors_name_the_field(payload: dict, field: str) -> None:
    with pytest.raises(FormError) as e:
        validate_payload(SPECS, payload)
    assert e.value.field == field


def test_schema_checks() -> None:
    check_schema(SPECS)
    with pytest.raises(FormError):
        check_schema([FieldSpec("bad name", "X", "text")])
    with pytest.raises(FormError):
        check_schema([FieldSpec("a", "A", "colour")])
    with pytest.raises(FormError):
        check_schema([FieldSpec("a", " ", "text")])


@pytest.mark.parametrize(
    "start,end,days",
    [
        (date(2026, 11, 30), date(2026, 12, 4), 5),  # Mon–Fri
        (date(2026, 11, 28), date(2026, 11, 29), 0),  # weekend
        (date(2026, 11, 27), date(2026, 11, 30), 2),  # Fri–Mon
        (date(2026, 11, 2), date(2026, 11, 29), 20),  # four weeks
        (date(2026, 12, 2), date(2026, 12, 1), 0),  # reversed
    ],
)
def test_working_days(start: date, end: date, days: int) -> None:
    assert working_days(start, end) == days


def _p(role: Role, uid: int = 1, emp: int | None = 10) -> Principal:
    return Principal(uid, f"u{uid}@x.example", "U", role, emp, 1)


@pytest.mark.parametrize(
    "role,task,requester,allowed,reason",
    [
        (Role.MANAGER, policy.TaskRef("pending", 10, None), 2, True, "ok"),
        (Role.MANAGER, policy.TaskRef("pending", 11, None), 2, False, "not_assignee"),
        (Role.MANAGER, policy.TaskRef("pending", 10, None), 1, False, "own_request"),
        (Role.EMPLOYEE, policy.TaskRef("pending", 10, None), 2, False, "missing_permission"),
        (Role.HR_SPECIALIST, policy.TaskRef("pending", None, "hr"), 2, True, "ok"),
        (Role.HR_SPECIALIST, policy.TaskRef("pending", None, "hr_admin"), 2, False, "not_assignee"),
        (Role.HR_ADMIN, policy.TaskRef("pending", None, "hr_admin"), 2, True, "ok"),
        (Role.MANAGER, policy.TaskRef("pending", None, "hr"), 2, False, "not_assignee"),
        (Role.SYSTEM_ADMIN, policy.TaskRef("pending", None, "hr"), 2, False, "missing_permission"),
    ],
)
def test_can_act(
    role: Role, task: policy.TaskRef, requester: int, allowed: bool, reason: str
) -> None:
    assert policy.can_act(_p(role), task, requester) == (allowed, reason)


def test_can_view() -> None:
    task = [policy.TaskRef("pending", 99, None)]
    kw = {"requester_employee_id": 50, "tasks": task, "team_ids": frozenset()}
    assert policy.can_view(_p(Role.EMPLOYEE), requester_user_id=1, **kw)  # own
    assert not policy.can_view(_p(Role.EMPLOYEE), requester_user_id=2, **kw)
    assert policy.can_view(_p(Role.HR_SPECIALIST), requester_user_id=2, **kw)
    assert policy.can_view(_p(Role.MANAGER, emp=99), requester_user_id=2, **kw)  # assignee
    assert policy.can_view(
        _p(Role.MANAGER),
        requester_user_id=2,
        requester_employee_id=50,
        tasks=[],
        team_ids=frozenset({50}),
    )
