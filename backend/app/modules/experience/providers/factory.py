"""Selects the LLMProvider from configuration only (FR-AI-005)."""

from __future__ import annotations

from app.core.config import Settings
from app.modules.experience.ports import LLMProvider
from app.modules.experience.providers.deterministic import DeterministicProvider
from app.modules.experience.providers.openai_compatible import OpenAICompatibleProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    deterministic = DeterministicProvider()
    if settings.llm_provider == "openai_compatible":
        assert settings.llm_base_url and settings.llm_model  # enforced by Settings
        return OpenAICompatibleProvider(
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout_seconds,
            fallback=deterministic,
        )
    return deterministic
