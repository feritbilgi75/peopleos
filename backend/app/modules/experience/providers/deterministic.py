"""Deterministic answer composer: the default LLMProvider (no network, no cost).

It fills fixed templates with the authorised facts and quotes the best-matching
sentences of the retrieved policy excerpts with their citation numbers. Output is
reproducible, which keeps tests and demos stable (QA-TEST-002).
"""

from __future__ import annotations

from app.modules.experience.copilot.text import best_sentences, query_tokens
from app.modules.experience.ports import Composition, CompositionRequest

_INTROS = {
    "leave": "Here is your leave position from your HR record:",
    "payroll": "Here is what your own pay record shows:",
    "requests": "Here are your most recent requests:",
    "onboarding": "Here is what I found about your onboarding requests:",
}


class DeterministicProvider:
    name = "deterministic"

    def compose(self, request: CompositionRequest) -> Composition:
        if request.intent == "small_talk":
            return Composition(
                f"Hi {request.asker_first_name}. Ask me about leave, pay dates, benefits, "
                "your requests or any company policy, and I will answer from your HR record "
                "and the policy handbook.",
                self.name,
            )
        q = query_tokens(request.question)
        parts: list[str] = []
        if request.facts:
            parts.append(_INTROS.get(request.intent, "From your HR record:"))
            parts.extend(f"- {f.label}: {f.value}" for f in request.facts)
        if request.excerpts:
            if parts:
                parts.append("")
            parts.append("What the policy says:")
            for ex in request.excerpts[:2]:
                parts.append(f"- {best_sentences(ex.text, q)} [{ex.ref}]")
        if not request.facts and not request.excerpts:
            return Composition(
                "I could not find this in the policies available to you. Try other words, "
                "or ask the People team through a General HR request.",
                self.name,
            )
        return Composition("\n".join(parts).strip(), self.name)
