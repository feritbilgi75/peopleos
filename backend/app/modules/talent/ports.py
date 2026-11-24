"""Skills port consumed by Module 4 decision support (Ports & Adapters).

Deliberately contains *only* job-related data (skills, levels, courses): no age,
gender, nationality, health or family data can reach the scoring code (FR-DECISION-003).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SkillDTO:
    key: str
    name: str
    category: str


@dataclass(frozen=True)
class CourseDTO:
    key: str
    title: str
    skill_key: str
    target_level: int
    hours: int


class SkillsDirectory(Protocol):
    def skills(self) -> list[SkillDTO]: ...

    def profile(self, employee_id: int) -> dict[str, int]:
        """Skill key → assessed level (1–5) for one employee."""
        ...

    def profiles(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]: ...

    def courses(self) -> list[CourseDTO]: ...
