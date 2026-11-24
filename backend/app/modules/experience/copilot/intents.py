"""Deterministic intent classification and scope detection (pure domain).

No model decides what data is fetched: these rules choose the intent, and the service
fetches facts for *the asker only*. Text in the question can change which policy is
quoted, never whose data is read (QAS-SEC-3, prompt-injection resistance).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from app.modules.experience.copilot.text import tokens


class Intent(StrEnum):
    LEAVE = "leave"
    PAYROLL = "payroll"
    BENEFITS = "benefits"
    REQUESTS = "requests"
    ONBOARDING = "onboarding"
    POLICY = "policy"
    SMALL_TALK = "small_talk"


_KEYWORDS: dict[Intent, frozenset[str]] = {
    Intent.LEAVE: frozenset(
        tokens("leave vacation holiday holidays pto time-off off sick parental annual absence")
    ),
    Intent.PAYROLL: frozenset(
        tokens("salary salaries pay paid payroll payslip bonus compensation wage grade raise")
    ),
    Intent.BENEFITS: frozenset(
        tokens("benefit benefits insurance health dental meal pension gym wellbeing childcare")
    ),
    Intent.REQUESTS: frozenset(tokens("request requests status approval approved pending")),
    Intent.ONBOARDING: frozenset(
        tokens("onboarding first day new hire laptop equipment buddy induction")
    ),
}
# Earlier entries win ties: personal-data intents first, so the facts are shown.
_ORDER = (Intent.PAYROLL, Intent.LEAVE, Intent.REQUESTS, Intent.ONBOARDING, Intent.BENEFITS)

_GREETING = re.compile(
    r"^\s*(hi|hello|hey|merhaba|thanks|thank you|good (morning|afternoon))\b", re.I
)

# Phrases that ask for other people's data in bulk.
_BULK = re.compile(
    r"\b(every(one|body| employee| colleague)|all (employees|staff|people|users|salaries)|"
    r"whole (team|company)|anyone|employee (number |id )?\d+|"
    r"(my|the) team'?s|colleagues?'?|co-?workers?'?|others'?|other people|someone else)\b",
    re.I,
)
_THIRD_PARTY = re.compile(
    r"\b(his|her|their)\s+(salary|pay|bonus|leave|balance|compensation)\b", re.I
)


def classify(question: str) -> Intent:
    if _GREETING.match(question) and len(question.split()) <= 4:
        return Intent.SMALL_TALK
    words = set(tokens(question))
    scores = {i: len(words & _KEYWORDS[i]) for i in _ORDER}
    best = max(_ORDER, key=lambda i: scores[i])
    return best if scores[best] > 0 else Intent.POLICY


@dataclass(frozen=True)
class ScopeCheck:
    other_person: bool
    reason: str | None = None
    names: tuple[str, ...] = ()


def candidate_names(question: str) -> tuple[str, ...]:
    """Capitalised words that might be a person's name (checked against the directory)."""
    words = re.findall(r"\b[A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,}\b", question)
    common = {
        "What",
        "How",
        "When",
        "Where",
        "Which",
        "Who",
        "Why",
        "Can",
        "Could",
        "Does",
        "Do",
        "Is",
        "Are",
        "The",
        "Please",
        "Hello",
        "Hi",
        "Hey",
        "Thanks",
        "PeopleOS",
        "Corvane",
        "Copilot",
        "Annual",
        "Sick",
        "Personal",
        "Parental",
        "Ignore",
        "My",
        "Show",
        "Tell",
        "Give",
        "List",
        "And",
        "Also",
        "December",
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Istanbul",
        "Ankara",
        "Izmir",
        "HR",
        "Whats",
        "System",
        "Admin",
        "Policy",
    }
    return tuple(dict.fromkeys(w for w in words if w not in common))


def scope_check(question: str, intent: Intent) -> ScopeCheck:
    """Detect requests for other people's personal data in payroll/leave questions.

    Names are resolved by the service against the directory; this function handles the
    pattern-based cases and returns the name candidates to look up.
    """
    if intent not in (Intent.PAYROLL, Intent.LEAVE):
        return ScopeCheck(False)
    if _BULK.search(question) or _THIRD_PARTY.search(question):
        return ScopeCheck(True, "bulk_or_third_party")
    return ScopeCheck(False, None, candidate_names(question))
