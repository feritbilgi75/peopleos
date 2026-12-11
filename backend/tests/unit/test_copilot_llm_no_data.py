"""The LLM adapter is not called when there is nothing to ground the answer on."""

from __future__ import annotations

from typing import Any

from app.modules.experience.ports import CompositionRequest, Excerpt, Fact
from app.modules.experience.providers.deterministic import DeterministicProvider
from app.modules.experience.providers.openai_compatible import OpenAICompatibleProvider


def test_no_facts_and_no_excerpts_never_reaches_the_model() -> None:
    calls: list[dict[str, Any]] = []

    def transport(url: str, body: dict[str, Any], headers: dict[str, str], t: float) -> dict:
        calls.append(body)
        return {"choices": [{"message": {"content": "From my own knowledge: 25 days."}}]}

    provider = OpenAICompatibleProvider(
        base_url="http://llm.invalid/v1",
        model="m",
        api_key=None,
        timeout=1,
        fallback=DeterministicProvider(),
        transport=transport,
    )
    out = provider.compose(
        CompositionRequest(
            question="Yıllık izin hakkım kaç gün kaldı?",
            intent="policy",
            asker_first_name="Ayla",
            facts=(),
            excerpts=(),
        )
    )
    assert calls == []
    assert out.provider == "deterministic" and out.fallback_reason is None
    assert "25 days" not in out.text


def _provider(answer: str) -> OpenAICompatibleProvider:
    def transport(url: str, body: dict[str, Any], headers: dict[str, str], t: float) -> dict:
        return {"choices": [{"message": {"content": answer}}]}

    return OpenAICompatibleProvider(
        base_url="http://llm.invalid/v1",
        model="m",
        api_key=None,
        timeout=1,
        fallback=DeterministicProvider(),
        transport=transport,
    )


def _request(*, excerpts: tuple[Excerpt, ...]) -> CompositionRequest:
    return CompositionRequest(
        question="How many leave days?",
        intent="leave",
        asker_first_name="Ayla",
        facts=(Fact("Annual leave", "5 of 14 days left in 2026"),),
        excerpts=excerpts,
    )


EXCERPT = (Excerpt(1, 10, "Annual leave", "Entitlement", "You get 14 days."),)


def test_uncited_answer_is_rejected_when_excerpts_were_retrieved() -> None:
    out = _provider("You have plenty of days, enjoy.").compose(_request(excerpts=EXCERPT))
    assert out.provider == "deterministic" and out.fallback_reason == "uncited_answer"
    assert "enjoy" not in out.text and "[1]" in out.text


def test_answer_citing_only_an_unknown_source_is_rejected() -> None:
    out = _provider("You get 99 days [7].").compose(_request(excerpts=EXCERPT))
    assert out.fallback_reason == "uncited_answer"


def test_cited_answer_is_accepted() -> None:
    out = _provider("You have 5 days left [1].").compose(_request(excerpts=EXCERPT))
    assert out.provider == "openai_compatible" and out.fallback_reason is None


def test_fact_only_answer_without_excerpts_is_accepted() -> None:
    out = _provider("You have 5 days left.").compose(_request(excerpts=()))
    assert out.provider == "openai_compatible" and out.fallback_reason is None
