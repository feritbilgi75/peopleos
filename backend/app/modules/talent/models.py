"""SYNTHETIC skills tables (prefix ``ta_``). Every row is fictional demo data."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaSkill(Base):
    __tablename__ = "ta_skill"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))


class TaEmployeeSkill(Base):
    __tablename__ = "ta_employee_skill"
    __table_args__ = (CheckConstraint("level BETWEEN 1 AND 5", name="level_range"),)

    # Logical reference to hr_employee.id (no cross-module FK, ADR-004).
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), primary_key=True)
    level: Mapped[int] = mapped_column(Integer)


class TaCourse(Base):
    __tablename__ = "ta_course"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), index=True)
    target_level: Mapped[int] = mapped_column(Integer)
    hours: Mapped[int] = mapped_column(Integer)
