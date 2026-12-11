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
    "benefits": "Here are the benefits on your own HR record:",
    "requests": "Here are your most recent requests:",
    "onboarding": "Here is what I found about your onboarding requests:",
}
_INTROS_TR = {
    "leave": "İK kaydınıza göre izin durumunuz:",
    "payroll": "Kendi maaş kaydınızda görünenler:",
    "benefits": "İK kaydınızdaki yan haklarınız:",
    "requests": "En son taleplerinizin durumu:",
    "onboarding": "İşe başlangıç taleplerinizle ilgili bulduklarım:",
}


class DeterministicProvider:
    name = "deterministic"

    def compose(self, request: CompositionRequest) -> Composition:
        tr = request.language == "tr"
        if request.intent == "small_talk" and tr:
            return Composition(
                f"Merhaba {request.asker_first_name}. Bana izin, maaş günü, yan haklar, "
                "taleplerin ya da şirket politikaları hakkında soru sorabilirsin; "
                "İK kaydından ve politika el kitabından cevap veririm.",
                self.name,
            )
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
            intros, default = (
                (_INTROS_TR, "İK kaydınızdan:") if tr else (_INTROS, "From your HR record:")
            )
            parts.append(intros.get(request.intent, default))
            parts.extend(f"- {f.label}: {f.value}" for f in request.facts)
        if request.excerpts:
            if parts:
                parts.append("")
            # The handbook is written in English: its sentences are quoted as they are.
            parts.append(
                "Politika şöyle diyor (metin İngilizce):" if tr else "What the policy says:"
            )
            for ex in request.excerpts[:2]:
                parts.append(f"- {best_sentences(ex.text, q)} [{ex.ref}]")
        if not request.facts and not request.excerpts:
            if tr:
                return Composition(
                    "Bunu size açık politikalarda bulamadım. Başka sözcüklerle deneyin ya da "
                    "Genel İK talebiyle İnsan Kaynakları ekibine sorun.",
                    self.name,
                )
            return Composition(
                "I could not find this in the policies available to you. Try other words, "
                "or ask the People team through a General HR request.",
                self.name,
            )
        return Composition("\n".join(parts).strip(), self.name)
