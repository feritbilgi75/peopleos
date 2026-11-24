"""Text utilities for the Copilot: tokenising, chunking, lexical ranking (pure domain).

Retrieval is lexical (BM25 over policy chunks) so it runs identically on PostgreSQL and
SQLite, needs no external model, and its ranking can be explained and unit-tested. The
policy corpus is small (tens of chunks); a pgvector or full-text index is the planned
upgrade if it grows (see MODULE4_IMPLEMENTATION_PLAN.md).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "at",
        "by",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "can",
        "could",
        "should",
        "would",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "i",
        "me",
        "my",
        "mine",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "it",
        "they",
        "them",
        "their",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "who",
        "whom",
        "how",
        "when",
        "where",
        "why",
        "there",
        "here",
        "have",
        "has",
        "had",
        "not",
        "no",
        "so",
        "than",
        "too",
        "very",
        "just",
        "about",
        "into",
        "over",
        "under",
        "again",
        "any",
        "all",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "only",
        "own",
        "same",
        "up",
        "down",
        "out",
        "off",
        "get",
        "got",
        "please",
        "tell",
        "know",
        "want",
        "need",
        "like",
        "also",
        "am",
    ]
)
_WORD = re.compile(r"[a-zçğıöşü0-9]+", re.IGNORECASE)


def stem(word: str) -> str:
    """Tiny suffix stripper so 'holidays'/'holiday' and 'approved'/'approval' meet."""
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ed", "al", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


# Small query expansion so everyday words reach the policy vocabulary.
_COUNTRIES = [
    "spain",
    "germany",
    "france",
    "italy",
    "portugal",
    "greece",
    "netherlands",
    "poland",
    "uk",
    "england",
    "usa",
    "america",
    "canada",
    "cyprus",
    "georgia",
    "azerbaijan",
    "bulgaria",
    "romania",
    "austria",
    "switzerland",
    "sweden",
    "norway",
    "denmark",
    "ireland",
    "belgium",
    "japan",
    "dubai",
]
SYNONYMS: dict[str, tuple[str, ...]] = {
    **{c: ("abroad", "country") for c in _COUNTRIES},
    "wfh": ("remote", "home"),
    "vacation": ("annual", "leave"),
    "holiday": ("annual", "leave"),
    "pto": ("annual", "leave"),
    "doctor": ("medical", "sick"),
    "ill": ("sick",),
    "baby": ("parental",),
    "maternity": ("parental",),
    "paternity": ("parental",),
    "salary": ("pay",),
    "paycheck": ("pay", "payslip"),
    "gym": ("wellbeing",),
    "laptop": ("equipment",),
}


def tokens(text: str) -> list[str]:
    return [stem(w) for w in (m.lower() for m in _WORD.findall(text)) if w not in STOPWORDS]


def query_tokens(text: str) -> list[str]:
    """Tokens of a user question plus synonym expansion (documents are not expanded)."""
    out: list[str] = []
    for m in _WORD.findall(text):
        w = m.lower()
        if w in STOPWORDS:
            continue
        out.append(stem(w))
        out.extend(stem(x) for x in SYNONYMS.get(w, ()))
    return out


def chunk_markdown(body: str, *, max_chars: int = 900) -> list[tuple[str, str]]:
    """Split a policy body into (heading, text) chunks at ``## `` headings."""
    chunks: list[tuple[str, str]] = []
    heading = "Overview"
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        while text:
            piece, text = text[:max_chars], text[max_chars:]
            if text:  # break on a sentence boundary where possible
                cut = piece.rfind(". ")
                if cut > max_chars // 2:
                    text = piece[cut + 2 :] + text
                    piece = piece[: cut + 1]
            chunks.append((heading, piece.strip()))
            text = text.strip()

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            heading, buf = line[3:].strip(), []
        elif not line.startswith("# "):
            buf.append(line)
    flush()
    return chunks


@dataclass(frozen=True)
class Scored:
    index: int
    score: float


def bm25(
    query: list[str], docs: list[list[str]], *, k1: float = 1.4, b: float = 0.75
) -> list[Scored]:
    """Rank ``docs`` (token lists) for ``query``; returns positive scores, best first."""
    if not docs or not query:
        return []
    n = len(docs)
    avg = sum(len(d) for d in docs) / n or 1.0
    df: Counter[str] = Counter()
    for d in docs:
        df.update(set(d))
    q = set(query)
    out = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        score = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            f = tf[term]
            score += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        if score > 0:
            out.append(Scored(i, score))
    out.sort(key=lambda s: (-s.score, s.index))
    return out


def best_sentences(text: str, query: list[str], limit: int = 2) -> str:
    """The ``limit`` sentences of ``text`` that share most terms with the query, in order."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    sentences = [s.lstrip("-• ").strip() for s in sentences]
    q = set(query)
    ranked = sorted(range(len(sentences)), key=lambda i: (-len(q & set(tokens(sentences[i]))), i))[
        :limit
    ]
    return " ".join(sentences[i] for i in sorted(ranked))


_CITATION = re.compile(r"\[(\d{1,2})\]")


def enforce_citations(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """Remove citation markers that do not refer to a retrieved excerpt (output guard)."""
    used: list[int] = []

    def repl(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if n in allowed:
            if n not in used:
                used.append(n)
            return m.group(0)
        return ""

    return _CITATION.sub(repl, text).strip(), used
