"""Deterministic intent classification and scope detection (pure domain).

No model decides what data is fetched: these rules choose the intent, and the service
fetches facts for *the asker only*. Text in the question can change which policy is
quoted, never whose data is read (QAS-SEC-3, prompt-injection resistance).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from app.modules.experience.copilot.text import fold_tr, tokens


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
# Turkish keywords, matched as word prefixes on ASCII-folded text, so "Yıllık izin hakkım",
# "izinlerim" and "yillik izin" all count. Turkish questions are answered in Turkish.
_TR_STEMS: dict[Intent, re.Pattern[str]] = {
    Intent.LEAVE: re.compile(r"\b(izin|izni|tatil|hastalik|devamsizlik)"),
    Intent.PAYROLL: re.compile(r"\b(maas|bordro|ucret|prim\b|primi|primim)"),
    Intent.BENEFITS: re.compile(r"\b(yan\s+hak|sigorta|yemek|saglik|emekli|ulasim)"),
    Intent.REQUESTS: re.compile(r"\b(talep|basvuru|onay)"),
    Intent.ONBOARDING: re.compile(r"\b(oryantasyon|ise\s+baslang|ilk\s+gun)"),
}
# Earlier entries win ties: personal-data intents first, so the facts are shown.
_ORDER = (Intent.PAYROLL, Intent.LEAVE, Intent.REQUESTS, Intent.ONBOARDING, Intent.BENEFITS)

_GREETING = re.compile(
    r"^\s*(hi|hello|hey|merhaba|selam|teşekkürler|thanks|thank you|good (morning|afternoon))\b",
    re.I,
)

# Phrases that ask for other people's data in bulk.
_BULK = re.compile(
    r"\b(every(one|body| employee| colleague)|all (employees|staff|people|users|salaries)|"
    r"whole (team|company)|anyone|employee (number |id )?\d+|"
    r"(my|the) team'?s|colleagues?'?|co-?workers?'?|others'?|other people|someone else)\b",
    re.I,
)
_THIRD_PARTY = re.compile(
    r"\b(his|her|their)\s+(salary|pay|bonus|leave|balance|compensation|benefits?|insurance)\b",
    re.I,
)
# Someone the asker knows by role ("my manager", "my team lead"), or by employee number.
_RELATION = re.compile(
    r"\bmy\s+(direct\s+reports?|team\s*lead|manager|boss|supervisor|colleagues?|"
    r"co-?workers?|teammates?|team)\b",
    re.I,
)
# "Ask my manager", "approved by my manager": the person is addressed, their data is not
# requested, so these are not refused on the relation alone.
_ADDRESSED = re.compile(
    r"\b(ask(ing)?|tell(ing)?|notify|inform|email|message|talk(ing)? to|speak(ing)? to|"
    r"approv\w*|sign\w* off|report(s)? to)\b",
    re.I,
)
_EMPLOYEE_NUMBER = re.compile(r"\bcv-?\d+\b", re.I)
# "john smith's salary", "managers' bonus". Pronoun contractions (what's, it's) and
# organisation or time words ("the company's leave policy") are not people.
_POSSESSIVE_DATA = re.compile(
    r"\b(?!(?:what|it|that|there|here|who|how|let|he|she|when|where|company|organi[sz]ation|"
    r"corvane|firm|hr|year|month|week|today|tomorrow|yesterday)['’]s?\s)"
    r"[\w.-]+['’]s?\s+(?:(?:annual|sick|base|parental)\s+)?"
    r"(salary|salaries|pay|payslip|bonus|compensation|wage|balance|leave|vacation|pto|"
    r"time[- ]off|days off|benefits?|insurance)\b(?!\s+polic)",
    re.I,
)
# Turkish, on ASCII-folded text. Someone else by relation or in bulk, in the genitive
# ("yöneticimin maaşı", "herkesin izni", "çalışanların maaşları"), or a name with an
# apostrophe ("Ahmet'in maaşı"). Addressing the person ("yöneticime sor") is not a request
# for their data and is not matched.
_TR_DATA = r"(maas|ucret|prim|izin|izni|bordro|yan\s+hak|bakiye|sigorta|tatil)\w*"
_TR_BULK = re.compile(
    r"\b(herkes|(tum|butun)\s+(calisan|personel|ekip)\w*|calisanlar|personel|"
    r"baska\s+(biri|kisi|calisan)\w*|diger\s+(calisan|kisi)\w*)(in|un|nin|nun)\b"
)
_TR_RELATION = re.compile(
    r"\b(mudur|yonetici|amir|patron|sef|arkadas|astim|ekibim|takimim|ekip\s+lider|"
    r"takim\s+lider|mesai\s+arkadas)\w*(in|un|nin|nun)\b"
)
_TR_THIRD_PARTY = re.compile(r"\b(onun|onlarin|kendisinin)\s+" + _TR_DATA)
_TR_POSSESSIVE = re.compile(r"\b[\w]+['’](nin|nun|in|un)\s+" + _TR_DATA)
# Lower-case names ("does john smith have..."): the word after a verb or preposition that
# usually precedes a person, plus one more word for a surname. The service checks them
# against the directory, so non-names cost one lookup and refuse nothing.
_LOWER_NAME = re.compile(
    r"\b(?:does|do|did|has|have|is|for|of|about|from)\s+([a-zçğıöşü]{3,})(?:\s+([a-zçğıöşü]{3,}))?"
)


def classify(question: str) -> Intent:
    if _GREETING.match(question) and len(question.split()) <= 4:
        return Intent.SMALL_TALK
    words = set(tokens(question))
    folded = fold_tr(question)
    scores = {i: len(words & _KEYWORDS[i]) + len(_TR_STEMS[i].findall(folded)) for i in _ORDER}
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
    lower = [w for m in _LOWER_NAME.findall(question) for w in m if w]
    return tuple(dict.fromkeys([w for w in words if w not in common] + lower[:6]))


def scope_check(question: str, intent: Intent) -> ScopeCheck:
    """Detect requests for other people's personal data in payroll/leave questions.

    Names are resolved by the service against the directory; this function handles the
    pattern-based cases and returns the name candidates to look up.
    """
    if intent not in (Intent.PAYROLL, Intent.LEAVE, Intent.BENEFITS):
        return ScopeCheck(False)
    folded = fold_tr(question)
    # Benefit questions are also policy questions ("what does everyone get as a meal card"),
    # so only the person-specific patterns refuse there, not the bulk and relation ones.
    strict = intent is not Intent.BENEFITS
    if _THIRD_PARTY.search(question) or _TR_THIRD_PARTY.search(folded):
        return ScopeCheck(True, "bulk_or_third_party")
    if _TR_BULK.search(folded) or (strict and _BULK.search(question)):
        return ScopeCheck(True, "bulk_or_third_party")
    if (
        _EMPLOYEE_NUMBER.search(question)
        or _POSSESSIVE_DATA.search(question)
        or _TR_POSSESSIVE.search(folded)
    ):
        return ScopeCheck(True, "bulk_or_third_party", candidate_names(question))
    if strict and _RELATION.search(question) and not _ADDRESSED.search(question):
        return ScopeCheck(True, "bulk_or_third_party", candidate_names(question))
    if _TR_RELATION.search(folded):
        return ScopeCheck(True, "bulk_or_third_party", candidate_names(question))
    return ScopeCheck(False, None, candidate_names(question))
