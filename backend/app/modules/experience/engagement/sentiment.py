"""Lexicon-based sentiment estimate for free-text feedback (pure; FR-ENGAGE-005).

Deliberately simple and explainable: counts positive and negative words, flipping a
word's polarity after a negation within three words. It is shown in the UI as an
automated estimate and only ever reported in aggregate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

POSITIVE = frozenset(
    [
        "good",
        "great",
        "excellent",
        "helpful",
        "supportive",
        "clear",
        "happy",
        "enjoy",
        "enjoyed",
        "love",
        "like",
        "appreciate",
        "appreciated",
        "valued",
        "fair",
        "flexible",
        "friendly",
        "motivated",
        "motivating",
        "productive",
        "smooth",
        "easy",
        "improved",
        "better",
        "best",
        "proud",
        "trust",
        "trusted",
        "respected",
        "collaborative",
        "kind",
        "recognised",
        "recognized",
        "useful",
        "effective",
        "welcoming",
        "calm",
        "balanced",
        "thanks",
        "thank",
    ]
)
NEGATIVE = frozenset(
    [
        "bad",
        "poor",
        "slow",
        "unclear",
        "stressful",
        "stressed",
        "stress",
        "unhappy",
        "hate",
        "dislike",
        "unfair",
        "overworked",
        "overwhelmed",
        "burnout",
        "burned",
        "tired",
        "confusing",
        "confused",
        "difficult",
        "hard",
        "broken",
        "frustrating",
        "frustrated",
        "annoying",
        "ignored",
        "late",
        "delayed",
        "worse",
        "worst",
        "toxic",
        "rude",
        "noisy",
        "understaffed",
        "chaotic",
        "lacking",
        "missing",
        "unpaid",
        "unsafe",
        "worried",
        "anxious",
    ]
)
NEGATIONS = frozenset(
    {
        "not",
        "no",
        "never",
        "hardly",
        "isn't",
        "aren't",
        "wasn't",
        "don't",
        "doesn't",
        "didn't",
        "can't",
        "cannot",
        "won't",
        "nothing",
        "without",
    }
)
_WORD = re.compile(r"[a-z']+")


@dataclass(frozen=True)
class Sentiment:
    label: str  # positive | neutral | negative
    score: float  # -1 … 1
    matched: int


def analyse(text: str) -> Sentiment:
    words = _WORD.findall(text.lower())
    pos = neg = 0
    for i, w in enumerate(words):
        polarity = 1 if w in POSITIVE else -1 if w in NEGATIVE else 0
        if not polarity:
            continue
        if any(x in NEGATIONS for x in words[max(0, i - 3) : i]):
            polarity = -polarity
        if polarity > 0:
            pos += 1
        else:
            neg += 1
    matched = pos + neg
    score = round((pos - neg) / matched, 2) if matched else 0.0
    label = "positive" if score > 0.2 else "negative" if score < -0.2 else "neutral"
    return Sentiment(label, score, matched)
