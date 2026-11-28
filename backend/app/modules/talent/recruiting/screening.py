"""Module 2 recruitment and applicant tracking: pure CV screening (explainable, no AI).

``screen`` sees only the CV text and the requisition's terms. Its signature has no name,
e-mail, source, age or any other personal field, so none can reach the score. The score is
the matched share of term weight. It is advice for a person: it never moves a stage and
never rejects anyone, even when a required skill is missing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

RULES_VERSION = "kw-1"
SNIPPET_RADIUS = 40
MAX_SNIPPETS = 2

NO_TEXT_NOTE = "No text to screen."
NO_TERMS_NOTE = "This requisition has no skills or keywords to match."


@dataclass(frozen=True)
class SkillTerm:
    """A requisition skill: its name, known synonyms, weight (1-5) and whether it is required."""

    key: str
    name: str
    synonyms: tuple[str, ...]
    weight: int
    required: bool = False


@dataclass(frozen=True)
class KeywordTerm:
    """An extra free term the hiring manager added."""

    term: str
    weight: int


@dataclass(frozen=True)
class TermResult:
    kind: str  # "skill" | "keyword"
    label: str
    weight: int
    required: bool
    matched: bool
    matched_on: str | None
    snippets: tuple[str, ...]


@dataclass(frozen=True)
class ScreeningResult:
    score: float  # 0-100, one decimal
    rules_version: str
    matched_weight: int
    total_weight: int
    terms: tuple[TermResult, ...]
    missing_required: tuple[str, ...]
    note: str | None


def _pattern(term: str) -> re.Pattern[str]:
    # Whole-word match that also works for terms such as "C++" or "node.js".
    return re.compile(rf"(?<!\w){re.escape(term.strip())}(?!\w)", re.IGNORECASE)


def _snippet(text: str, start: int, end: int) -> str:
    lo = max(0, start - SNIPPET_RADIUS)
    hi = min(len(text), end + SNIPPET_RADIUS)
    body = " ".join(text[lo:hi].split())
    return f"{'…' if lo > 0 else ''}{body}{'…' if hi < len(text) else ''}"


def _find(text: str, forms: Sequence[str]) -> tuple[str | None, tuple[str, ...]]:
    """The first form that matched, and up to two snippets (one per distinct place)."""
    first: str | None = None
    snippets: list[str] = []
    spans: list[tuple[int, int]] = []
    for form in forms:
        if not form.strip():
            continue
        for m in _pattern(form).finditer(text):
            if first is None:
                first = form
            if any(m.start() < e and s < m.end() for s, e in spans):
                continue
            spans.append((m.start(), m.end()))
            if len(snippets) < MAX_SNIPPETS:
                snippets.append(_snippet(text, m.start(), m.end()))
    return first, tuple(snippets)


def _score(matched: int, total: int) -> float:
    if total <= 0:
        return 0.0
    # Integer arithmetic, half up: the same input always gives the same score.
    tenths = (matched * 2000 + total) // (2 * total)
    return tenths / 10


def screen(
    cv_text: str, skills: Sequence[SkillTerm], keywords: Sequence[KeywordTerm]
) -> ScreeningResult:
    text = cv_text or ""
    has_text = bool(text.strip())
    results: list[TermResult] = []
    for s in skills:
        forms = [s.name, *s.synonyms]
        used, snippets = _find(text, forms) if has_text else (None, ())
        results.append(
            TermResult("skill", s.name, s.weight, s.required, used is not None, used, snippets)
        )
    for k in keywords:
        used, snippets = _find(text, [k.term]) if has_text else (None, ())
        results.append(
            TermResult("keyword", k.term, k.weight, False, used is not None, used, snippets)
        )

    total = sum(r.weight for r in results)
    matched = sum(r.weight for r in results if r.matched)
    missing = tuple(r.label for r in results if r.required and not r.matched)
    note = NO_TEXT_NOTE if not has_text else (NO_TERMS_NOTE if total == 0 else None)
    return ScreeningResult(
        score=_score(matched, total),
        rules_version=RULES_VERSION,
        matched_weight=matched,
        total_weight=total,
        terms=tuple(results),
        missing_required=missing,
        note=note,
    )
