"""The LLM adapter is not called when there is nothing to ground the answer on."""

from __future__ import annotations

from typing import Any

from app.modules.experience.ports import CompositionRequest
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
