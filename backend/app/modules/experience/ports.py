"""Module 4 ports (pure: Protocols and DTOs only).

``LLMProvider`` is the seam between the HR Copilot and any language model (ADR-007).
Providers receive *only* data the application already authorised for the asker:
the question, the asker's own facts and policy excerpts. They never receive database
access, identities of other employees or permission to decide anything (ADR-011).
"""

from __future__ import annotations

from collections.abc import Iterable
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


# --- Port offered to Module 3 (MODULE3_PLAN.md section 8.4) ---
# Contract only. WP-3d writes the adapter around decision.scoring.make_scorer.


@dataclass(frozen=True)
class RoleDTO:
    key: str
    title: str
    skills: tuple[tuple[str, int, int], ...]  # (skill_key, required_level, weight)


class RoleMatcher(Protocol):
    def roles(self) -> list[RoleDTO]:
        """Active role requirements."""
        ...

    def scores(self, role_key: str, employee_ids: Iterable[int]) -> dict[int, float]:
        """Match score 0-100, the same number Module 4 shows on /talent."""
        ...
