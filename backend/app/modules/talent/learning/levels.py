"""Module 2 learning: pure rules for skill levels, skill gaps and certification expiry.

No FastAPI, SQLAlchemy or Pydantic here (MODULE2_PLAN.md section 3.4). Inputs are plain
values, so every rule is unit-tested without a database.

Current-level rules:
- A manager assessment sets the current level, up or down.
- A self assessment is stored but never changes the current level.
- A passed course or a valid certification raises the level to at least its target.
  They never lower it.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

LEVEL_MIN = 1
LEVEL_MAX = 5
SOURCES = ("self", "manager", "course", "certification")
EXPIRY_WARNING_DAYS = 60
REMINDER_THRESHOLDS = (60, 30, 0)  # days before expiry; one reminder each

VALID = "valid"
EXPIRING = "expiring"
EXPIRED = "expired"
REVOKED = "revoked"


@dataclass(frozen=True)
class LevelChange:
    new_level: int | None  # the current level after the assessment (None: no level yet)
    changed: bool


def next_level(current: int | None, source: str, level: int) -> LevelChange:
    """The current level after one assessment. ``current`` is None when no level exists."""
    if not LEVEL_MIN <= level <= LEVEL_MAX:
        raise ValueError(f"level must be {LEVEL_MIN}-{LEVEL_MAX}")
    if source == "self":
        return LevelChange(current, False)
    if source == "manager":
        return LevelChange(level, current != level)
    if source in ("course", "certification"):
        new = max(current or 0, level)
        return LevelChange(new, new != current)
    raise ValueError(f"unknown source: {source}")


# --- Skill gaps -------------------------------------------------------------------------


@dataclass(frozen=True)
class Requirement:
    """One skill a career step asks for."""

    skill_key: str
    skill_name: str
    required_level: int
    weight: int


@dataclass(frozen=True)
class GapItem:
    skill_key: str
    skill_name: str
    required: int
    current: int  # 0 when the person has no level for the skill
    gap: int  # max(0, required - current)
    weight: int


def skill_gaps(requirements: Iterable[Requirement], current: dict[str, int]) -> list[GapItem]:
    """Gap per required skill. A missing skill counts as level 0. Input order is kept."""
    return [
        GapItem(
            r.skill_key,
            r.skill_name,
            r.required_level,
            have := current.get(r.skill_key, 0),
            max(0, r.required_level - have),
            r.weight,
        )
        for r in requirements
    ]


# --- Certifications ---------------------------------------------------------------------


@dataclass(frozen=True)
class CertStatus:
    code: str  # valid | expiring | expired | revoked
    days_left: int | None  # None without an expiry date; negative once expired

    @property
    def text(self) -> str:
        if self.code == REVOKED:
            return "Revoked"
        if self.code == EXPIRED:
            return f"Expired {abs(self.days_left or 0)} days ago"
        if self.code == EXPIRING:
            return f"Expiring in {self.days_left} days"
        return "Valid" if self.days_left is None else f"Valid, {self.days_left} days left"


def certification_status(expires_on: date | None, revoked: bool, today: date) -> CertStatus:
    """Status on the clock's date. The expiry day itself still counts as valid."""
    days_left = None if expires_on is None else (expires_on - today).days
    if revoked:
        return CertStatus(REVOKED, days_left)
    if days_left is None:
        return CertStatus(VALID, None)
    if days_left < 0:
        return CertStatus(EXPIRED, days_left)
    if days_left <= EXPIRY_WARNING_DAYS:
        return CertStatus(EXPIRING, days_left)
    return CertStatus(VALID, days_left)


def grants_level_now(status: CertStatus) -> bool:
    """A certification grants its level only while it is valid."""
    return status.code in (VALID, EXPIRING)


def due_reminders(days_left: int, already_sent: Iterable[int]) -> list[int]:
    """Thresholds reached and not sent yet, widest first (60, 30, 0)."""
    sent = set(already_sent)
    return [t for t in REMINDER_THRESHOLDS if days_left <= t and t not in sent]


def add_months(day: date, months: int) -> date:
    """``day`` plus whole calendar months. The day is clamped to the month's last day."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))
