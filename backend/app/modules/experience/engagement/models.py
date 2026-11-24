"""Engagement persistence (prefix ``xp_``).

Anonymity by design (FR-ENGAGE-002): *who took part* (``xp_survey_participation``) and
*what was answered* (``xp_survey_response``) are stored in separate tables with no key
between them. Responses get random UUIDs and only a calendar date, so neither ids nor
timestamps line up with participation rows. For anonymous surveys
``respondent_user_id`` is always NULL.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class XpSurvey(Base):
    __tablename__ = "xp_survey"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500))
    anonymous: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(16), index=True)  # draft | open | closed
    audience_department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class XpSurveyQuestion(Base):
    __tablename__ = "xp_survey_question"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("xp_survey.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(8))  # scale | text
    prompt: Mapped[str] = mapped_column(String(300))


class XpSurveyParticipation(Base):
    """One row per (survey, user): enforces one response per person. No timestamp."""

    __tablename__ = "xp_survey_participation"

    survey_id: Mapped[int] = mapped_column(ForeignKey("xp_survey.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)


class XpSurveyResponse(Base):
    __tablename__ = "xp_survey_response"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid4
    survey_id: Mapped[int] = mapped_column(ForeignKey("xp_survey.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    respondent_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    submitted_on: Mapped[date] = mapped_column(Date)


class XpSurveyAnswer(Base):
    __tablename__ = "xp_survey_answer"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid4
    response_id: Mapped[str] = mapped_column(ForeignKey("xp_survey_response.id"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("xp_survey_question.id"), index=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    sentiment_label: Mapped[str | None] = mapped_column(String(8), nullable=True)
    sentiment_score: Mapped[float | None] = mapped_column(Float, nullable=True)


class XpRecognition(Base):
    __tablename__ = "xp_recognition"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_user_id: Mapped[int] = mapped_column(Integer, index=True)
    to_employee_id: Mapped[int] = mapped_column(Integer, index=True)
    value: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
