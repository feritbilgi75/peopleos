"""Module 2 hiring pipeline: pure state rules (MODULE2_PLAN.md section 3.1)."""

from __future__ import annotations

import pytest

from app.modules.talent.recruiting import pipeline as pl
from app.modules.talent.recruiting.pipeline import PipelineError, check_transition

FORWARD_PAIRS = [("applied", "screening"), ("screening", "interview"), ("interview", "offer")]


@pytest.mark.parametrize(("src", "dst"), FORWARD_PAIRS)
def test_forward_transitions_allowed(src: str, dst: str) -> None:
    check_transition(src, dst)


@pytest.mark.parametrize("src", pl.OPEN_STAGES)
@pytest.mark.parametrize("dst", pl.EXIT_STAGES)
def test_any_open_stage_can_end(src: str, dst: str) -> None:
    check_transition(src, dst)


@pytest.mark.parametrize(
    ("src", "dst"),
    [
        ("screening", "applied"),
        ("interview", "screening"),
        ("offer", "interview"),
        ("offer", "applied"),
    ],
)
def test_backward_transition_refused(src: str, dst: str) -> None:
    with pytest.raises(PipelineError) as e:
        check_transition(src, dst)
    assert e.value.code == "invalid_transition"


def test_stage_cannot_be_skipped() -> None:
    with pytest.raises(PipelineError) as e:
        check_transition("applied", "offer")
    assert e.value.code == "invalid_transition"


@pytest.mark.parametrize("src", sorted(pl.TERMINAL_STAGES))
@pytest.mark.parametrize("dst", pl.STAGES)
def test_terminal_stages_are_final(src: str, dst: str) -> None:
    with pytest.raises(PipelineError) as e:
        check_transition(src, dst, via_decision=True)
    assert e.value.code == "invalid_transition"
    assert pl.allowed_targets(src) == ()


def test_offer_to_hired_only_via_decision() -> None:
    with pytest.raises(PipelineError) as e:
        check_transition("offer", "hired")
    assert e.value.code == "decision_required"
    check_transition("offer", "hired", via_decision=True)
    assert "hired" not in pl.allowed_targets("offer")
    assert "hired" in pl.allowed_targets("offer", via_decision=True)


def test_only_offer_can_reach_hired() -> None:
    for src in ("applied", "screening", "interview"):
        with pytest.raises(PipelineError):
            check_transition(src, "hired", via_decision=True)


def test_unknown_stage_is_refused() -> None:
    with pytest.raises(PipelineError) as e:
        check_transition("applied", "teleported")
    assert e.value.code == "invalid_stage"


def test_ending_an_application_needs_a_reason() -> None:
    assert pl.requires_reason("rejected") and pl.requires_reason("withdrawn")
    assert not pl.requires_reason("screening")


def test_stage_counts_show_every_column_in_order() -> None:
    counts = pl.stage_counts(["applied", "applied", "offer", "hired"])
    assert [c.stage for c in counts] == list(pl.STAGES)
    assert {c.stage: c.count for c in counts} == {
        "applied": 2,
        "screening": 0,
        "interview": 0,
        "offer": 1,
        "hired": 1,
        "rejected": 0,
        "withdrawn": 0,
    }


def test_requisition_takes_moves_only_while_open() -> None:
    assert pl.accepts_moves("open")
    for s in ("draft", "pending", "on_hold", "closed", "cancelled"):
        assert not pl.accepts_moves(s)


def test_requisition_status_moves() -> None:
    assert pl.requisition_move_allowed("open", "on_hold")
    assert pl.requisition_move_allowed("on_hold", "open")
    assert not pl.requisition_move_allowed("closed", "open")
    assert not pl.requisition_move_allowed("cancelled", "open")
    assert not pl.requisition_move_allowed("draft", "open")  # opening needs approval
