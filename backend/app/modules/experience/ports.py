"""Module 4 ports (pure: Protocols and DTOs only).

``LLMProvider`` is the seam between the HR Copilot and any language model (ADR-007).
Providers receive *only* data the application already authorised for the asker:
the question, the asker's own facts and policy excerpts. They never receive database
access, identities of other employees or permission to decide anything (ADR-011).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Fact:
    label: str
    value: str


@dataclass(frozen=True)
class Excerpt:
    ref: int  # citation number shown to the user, 1..k
    chunk_id: int
    document_title: str
    heading: str
    text: str


@dataclass(frozen=True)
class CompositionRequest:
    question: str
    intent: str
    asker_first_name: str
    facts: tuple[Fact, ...]
    excerpts: tuple[Excerpt, ...]


@dataclass(frozen=True)
class Composition:
    text: str
    provider: str
    fallback_reason: str | None = None


class LLMProvider(Protocol):
    name: str

    def compose(self, request: CompositionRequest) -> Composition: ...
