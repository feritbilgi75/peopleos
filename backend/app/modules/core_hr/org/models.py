"""Module 1 organisation and positions: ORM models (infrastructure); own table prefix only.

``hr_department`` and ``hr_employee`` live in ``core_hr/models.py``. This file adds the
position table. ``hr_employee.position_id`` points here (migration ``m1_org``).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class HrPosition(Base):
    __tablename__ = "hr_position"
    __table_args__ = (
        CheckConstraint("budgeted_fte > 0 AND budgeted_fte <= 50", name="budget_in_range"),
        CheckConstraint("status IN ('active', 'frozen', 'closed')", name="status_known"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("hr_department.id"), index=True)
    pay_grade: Mapped[str] = mapped_column(String(8))
    budgeted_fte: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    reports_to_position_id: Mapped[int | None] = mapped_column(
        ForeignKey("hr_position.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), server_default="active", default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
