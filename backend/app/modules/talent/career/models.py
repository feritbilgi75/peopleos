"""Module 2 career and succession: ORM models (infrastructure); own table prefix only.

M2-0 (WP-2.0) owns the four career path tables because learning (gaps) and career
both read them. WP-2e adds nomination and succession tables below this block.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaCareerPath(Base):
    __tablename__ = "ta_career_path"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class TaCareerStep(Base):
    __tablename__ = "ta_career_step"
    __table_args__ = (
        UniqueConstraint("path_key", "position", name="uq_ta_career_step_path_position"),
        CheckConstraint("position >= 1", name="position_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path_key: Mapped[str] = mapped_column(ForeignKey("ta_career_path.key"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")


class TaCareerStepSkill(Base):
    __tablename__ = "ta_career_step_skill"
    __table_args__ = (
        CheckConstraint("required_level BETWEEN 1 AND 5", name="required_level_range"),
        CheckConstraint("weight BETWEEN 1 AND 5", name="weight_range"),
    )

    step_id: Mapped[int] = mapped_column(ForeignKey("ta_career_step.id"), primary_key=True)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"), primary_key=True)
    required_level: Mapped[int] = mapped_column(Integer)
    weight: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class TaCareerTarget(Base):
    __tablename__ = "ta_career_target"

    # Logical reference to hr_employee.id (no cross-module FK, ADR-004). One target each.
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("ta_career_step.id"), index=True)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
