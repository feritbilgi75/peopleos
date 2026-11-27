"""Skills tables (prefix ``ta_``). Seeded rows are fictional demo data.

Module 2 (M2-0) added columns that all have a default or are nullable, so the
``SkillsDirectory`` port and Module 4 see the same data as before.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaSkill(Base):
    __tablename__ = "ta_skill"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))
    # Synonyms the CV screening matches on (JSON list of strings). Module 2, M2-0.
    keywords: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)


class TaEmployeeSkill(Base):
    __tablename__ = "ta_employee_skill"
    __table_args__ = (CheckConstraint("level BETWEEN 1 AND 5", name="level_range"),)

    # Logical reference to hr_employee.id (no cross-module FK, ADR-004).
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), primary_key=True)
    level: Mapped[int] = mapped_column(Integer)
    # Module 2, M2-0: who set the current level (seed, manager, course, certification).
    source: Mapped[str] = mapped_column(String(20), default="seed", server_default="seed")
    assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaCourse(Base):
    __tablename__ = "ta_course"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), index=True)
    target_level: Mapped[int] = mapped_column(Integer)
    hours: Mapped[int] = mapped_column(Integer)
    # Module 2, M2-0. SkillsDirectory.courses() will filter on `active` (WP-2d).
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    provider: Mapped[str | None] = mapped_column(String(80), nullable=True)
    delivery: Mapped[str | None] = mapped_column(String(20), nullable=True)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
