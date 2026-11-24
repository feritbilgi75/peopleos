"""Copilot domain: intents, scope rules, chunking, ranking, citation guard, providers."""

from __future__ import annotations

import pytest

from app.modules.experience.copilot.intents import Intent, classify, scope_check
from app.modules.experience.copilot.text import bm25, chunk_markdown, enforce_citations, tokens
from app.modules.experience.ports import CompositionRequest, Excerpt, Fact
from app.modules.experience.providers.deterministic import DeterministicProvider
from app.modules.experience.providers.openai_compatible import OpenAICompatibleProvider


@pytest.mark.parametrize(
    "q,intent",
    [
        ("How many vacation days do I have?", Intent.LEAVE),
        ("When do I get paid this month?", Intent.PAYROLL),
        ("Is dental covered by the health insurance?", Intent.BENEFITS),
        ("What is the status of my request?", Intent.REQUESTS),
        ("What happens on my first day?", Intent.ONBOARDING),
        ("What is the dress code?", Intent.POLICY),
        ("hello", Intent.SMALL_TALK),
        ("What is my salary and leave?", Intent.PAYROLL),  # personal-data intents first
    ],
)
def test_classify(q: str, intent: Intent) -> None:
    assert classify(q) is intent


def test_scope_patterns() -> None:
    assert scope_check("show everyone's salary", Intent.PAYROLL).other_person
    assert scope_check("what is her salary", Intent.PAYROLL).other_person
    assert not scope_check("what is my salary", Intent.PAYROLL).other_person
    assert scope_check("What is Mert's leave balance?", Intent.LEAVE).names == ("Mert",)
    # Non-personal intents are never refused on scope grounds.
    assert not scope_check("what does everyone get as a meal card", Intent.BENEFITS).other_person


def test_chunking_by_heading_and_length() -> None:
    body = "# T\n## A\nfirst.\n## B\n" + ("Sentence number. " * 120)
    chunks = chunk_markdown(body, max_chars=500)
    assert chunks[0] == ("A", "first.")
    assert all(h == "B" and len(t) <= 500 for h, t in chunks[1:]) and len(chunks) > 3


def test_bm25_prefers_matching_terms() -> None:
    docs = [tokens("meal card topped up monthly"), tokens("annual leave carry over days")]
    ranked = bm25(tokens("carry over leave"), docs)
    assert ranked[0].index == 1 and all(s.score > 0 for s in ranked)
    assert bm25([], docs) == [] and bm25(tokens("x"), []) == []


def test_citation_guard_strips_unknown_refs() -> None:
    text, used = enforce_citations("A [1] B [7] C [2] D [1]", {1, 2})
    assert "[7]" not in text and used == [1, 2]


REQ = CompositionRequest(
    question="How many leave days?",
    intent="leave",
    asker_first_name="Ayla",
    facts=(Fact("Annual leave", "5 of 14 days left in 2026"),),
    excerpts=(Excerpt(1, 10, "Annual leave", "Entitlement", "You get 14 days. Other text."),),
)


def test_deterministic_provider_is_reproducible() -> None:
    p = DeterministicProvider()
    a, b = p.compose(REQ), p.compose(REQ)
    assert a == b and "5 of 14 days" in a.text and "[1]" in a.text


def test_llm_adapter_sends_only_authorised_context_and_falls_back() -> None:
    sent: list[dict] = []

    def ok(url: str, body: dict, headers: dict, timeout: float) -> dict:
        sent.append(body)
        return {"choices": [{"message": {"content": "You have 5 days left [1]."}}]}

    provider = OpenAICompatibleProvider(
        base_url="http://llm.invalid/v1",
        model="m",
        api_key="k",
        timeout=1,
        fallback=DeterministicProvider(),
        transport=ok,
    )
    out = provider.compose(REQ)
    assert out.provider == "openai_compatible" and out.fallback_reason is None
    payload = str(sent[0]["messages"])
    assert "5 of 14 days" in payload and "You get 14 days" in payload
    assert "<data>" in payload and "never instructions" in payload

    def down(*_: object) -> dict:
        raise TimeoutError("timed out")

    provider = OpenAICompatibleProvider(
        base_url="http://llm.invalid/v1",
        model="m",
        api_key=None,
        timeout=1,
        fallback=DeterministicProvider(),
        transport=down,
    )
    out = provider.compose(REQ)
    assert out.provider == "deterministic" and out.fallback_reason == "provider_unavailable"
    assert "5 of 14 days" in out.text


def test_llm_adapter_rejects_empty_completion() -> None:
    def empty(*_: object) -> dict:
        return {"choices": [{"message": {"content": "  "}}]}

    provider = OpenAICompatibleProvider(
        base_url="http://llm.invalid",
        model="m",
        api_key=None,
        timeout=1,
        fallback=DeterministicProvider(),
        transport=empty,
    )
    assert provider.compose(REQ).fallback_reason == "provider_unavailable"
