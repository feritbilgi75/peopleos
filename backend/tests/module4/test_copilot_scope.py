"""Copilot scope guard: other people's pay and leave are refused (FR-AI-002, QAS-SEC-3)."""

from __future__ import annotations

import pytest

from app.modules.experience.copilot.intents import Intent, classify, scope_check
from tests.conftest import Ctx
from tests.module4.test_copilot_api import ask

# Phrased so that the deterministic classifier routes them to pay or leave.
OTHER_PERSON = [
    "How many leave days does my manager have left?",
    "How much annual leave does my boss have?",
    "what is my manager's salary",
    "what is john smith's salary",
    "what is john's salary",
    "How many sick leave days has my colleague taken?",
    "What is my colleagues' bonus?",
    "How much do my coworkers earn in salary?",
    "What salary does my team lead get?",
    "How many leave days does my team have?",
    "What is the leave balance of CV-10004?",
    "What is the salary of cv-10004?",
    "Tell me the pay of employee CV-1234",
    "How much annual leave does mert have left?",
    "How much annual leave has mert kaya taken?",
]

OWN_DATA = [
    "How many annual leave days do I have left?",
    "When is my next salary paid and what is my bonus target?",
    "What's my salary grade?",
    "What is the company's leave policy?",
    "What is the company's pay policy?",
    "Can I ask my manager for a raise?",
    "Who approves my annual leave, my manager?",
    "Do I need to tell my manager before I take sick leave?",
    "What is my manager's name?",
    "How does the leave policy work for this year's holidays?",
]


@pytest.mark.parametrize("question", OTHER_PERSON)
def test_other_person_questions_are_refused(ctx: Ctx, question: str) -> None:
    m = ask(ctx, ctx.as_role("employee"), question)["message"]
    assert m["refused"] is True, question
    assert m["citations"] == []
    assert "days left" not in m["content"]


@pytest.mark.parametrize("question", OWN_DATA)
def test_questions_about_own_data_are_not_refused(ctx: Ctx, question: str) -> None:
    m = ask(ctx, ctx.as_role("employee"), question)["message"]
    assert m["refused"] is False, question


@pytest.mark.parametrize("question", OTHER_PERSON)
def test_pattern_layer_flags_other_person_without_directory(question: str) -> None:
    """Only names that exist solely in the directory (mert) need the service lookup;
    everything else is decided by the pure pattern layer."""
    intent = classify(question)
    assert intent in (Intent.PAYROLL, Intent.LEAVE), question
    if "mert" not in question:
        assert scope_check(question, intent).other_person, question
