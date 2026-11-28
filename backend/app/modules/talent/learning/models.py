"""Module 2 learning and development: ORM models (infrastructure); own table prefix only.

Seven tables (MODULE2_PLAN.md section 3.4, migration ``m2_learning``). The older tables
``ta_skill``, ``ta_course`` and ``ta_employee_skill`` live in ``talent/models.py``.
Employee and user ids are plain integers (no cross-module foreign key, ADR-004).
All rows are fictional demo data.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TaTrainingProgram(Base):
    __tablename__ = "ta_training_program"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class TaProgramCourse(Base):
    __tablename__ = "ta_program_course"
    __table_args__ = (
        UniqueConstraint("program_key", "position", name="uq_ta_program_course_position"),
        CheckConstraint("position >= 1", name="position_positive"),
    )

    program_key: Mapped[str] = mapped_column(ForeignKey("ta_training_program.key"), primary_key=True)
    course_key: Mapped[str] = mapped_column(ForeignKey("ta_course.key"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)


class TaEnrolment(Base):
    __tablename__ = "ta_enrolment"
    __table_args__ = (
        CheckConstraint("status IN ('enrolled','completed','withdrawn')", name="enrolment_status"),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('pass','fail')", name="enrolment_outcome"
        ),
        # One open enrolment per person and course, enforced by the database too.
        Index(
            "uq_ta_enrolment_open",
            "employee_id",
            "course_key",
            unique=True,
            sqlite_where=text("status = 'enrolled'"),
            postgresql_where=text("status = 'enrolled'"),
        ),
        Index("ix_ta_enrolment_employee", "employee_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer)
    course_key: Mapped[str] = mapped_column(ForeignKey("ta_course.key"), index=True)
    program_key: Mapped[str | None] = mapped_column(
        ForeignKey("ta_training_program.key"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(12), default="enrolled")
    enrolled_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(4), nullable=True)


class TaCompetencyAssessment(Base):
    """Append-only history. The current level lives in ``ta_employee_skill``."""

    __tablename__ = "ta_competency_assessment"
    __table_args__ = (
        CheckConstraint("level BETWEEN 1 AND 5", name="level_range"),
        CheckConstraint(
            "source IN ('self','manager','course','certification')", name="assessment_source"
        ),
        Index("ix_ta_competency_assessment_employee", "employee_id", "skill_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer)
    skill_key: Mapped[str] = mapped_column(ForeignKey("ta_skill.key"))
    level: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(14))
    assessor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaCertificationType(Base):
    __tablename__ = "ta_certification_type"
    __table_args__ = (
        CheckConstraint(
            "grants_level IS NULL OR grants_level BETWEEN 1 AND 5", name="grants_level_range"
        ),
        CheckConstraint(
            "validity_months IS NULL OR validity_months BETWEEN 1 AND 120", name="validity_range"
        ),
    )

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    skill_key: Mapped[str | None] = mapped_column(ForeignKey("ta_skill.key"), nullable=True)
    grants_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validity_months: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TaEmployeeCertification(Base):
    __tablename__ = "ta_employee_certification"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "type_key", "issued_on", name="uq_ta_employee_certification_issue"
        ),
        CheckConstraint(
            "expires_on IS NULL OR expires_on >= issued_on", name="certification_dates"
        ),
        Index("ix_ta_employee_certification_expiry", "expires_on"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer, index=True)
    type_key: Mapped[str] = mapped_column(ForeignKey("ta_certification_type.key"))
    issued_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verified_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaCertificationReminder(Base):
    """One row per (certification, threshold): makes each reminder exactly-once."""

    __tablename__ = "ta_certification_reminder"

    certification_id: Mapped[int] = mapped_column(
        ForeignKey("ta_employee_certification.id"), primary_key=True
    )
    threshold_days: Mapped[int] = mapped_column(Integer, primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
