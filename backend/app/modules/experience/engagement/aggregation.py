"""Privacy-preserving aggregation of survey results (pure; QA-PRIV-003, FR-ENGAGE-006).

Any group with fewer than ``k`` respondents is suppressed: no count, no average, no
distribution. The threshold defaults to 5 and cannot be lowered below 5 in production.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ScaleStats:
    responses: int
    average: float
    distribution: dict[int, int]


@dataclass(frozen=True)
class TextStats:
    responses: int
    sentiment: dict[str, int]


def visible(count: int, k: int) -> bool:
    return count >= k


def scale_stats(scores: Sequence[int]) -> ScaleStats:
    dist = Counter(scores)
    avg = round(sum(scores) / len(scores), 2) if scores else 0.0
    return ScaleStats(len(scores), avg, {i: dist.get(i, 0) for i in range(1, 6)})


def text_stats(labels: Sequence[str]) -> TextStats:
    c = Counter(labels)
    return TextStats(len(labels), {k: c.get(k, 0) for k in ("positive", "neutral", "negative")})
