"""HRIS tables (prefix ``hr_``): contracts, job history, qualifications, documents.

All rows in the demo are fictional. Same-module foreign keys only; user ids are plain
integers because ``identity_`` tables belong to another package (ADR-004).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class HrContract(Base):
    __tablename__ = "hr_contract"
    __table_args__ = (
        CheckConstraint(
            "contract_type IN ('permanent', 'fixed_term', 'internship')", name="type_valid"
        ),
        CheckConstraint("status IN ('active', 'ended')", name="status_valid"),
        CheckConstraint("weekly_hours > 0 AND weekly_hours <= 60", name="weekly_hours_range"),
        # At most one active contract per employee, enforced by the database.
        Index(
            "uq_hr_contract_one_active",
            "employee_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    contract_type: Mapped[str] = mapped_column(String(16))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    weekly_hours: Mapped[Decimal] = mapped_column(Numeric(4, 1))
    probation_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(12))
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrJobHistory(Base):
    """Append-only: the service has no update or delete path for this table."""

    __tablename__ = "hr_job_history"
    __table_args__ = (
        CheckConstraint(
            "change_type IN ('hire', 'promotion', 'transfer', 'title_change', "
            "'manager_change', 'termination')",
            name="change_type_valid",
        ),
        Index("ix_hr_job_history_employee_date", "employee_id", "effective_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"))
    effective_date: Mapped[date] = mapped_column(Date)
    change_type: Mapped[str] = mapped_column(String(16))
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("hr_department.id"))
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("hr_employee.id"), nullable=True)
    # Same convention as hr_employee.position_id: the FK arrives with the m1_org migration.
    position_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Set on `termination` rows only: voluntary | involuntary (Module 3 label).
    termination_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # user = written through the API or the lifecycle port; synthetic_seed = demo generator.
    source: Mapped[str] = mapped_column(String(16), server_default="user", default="user")
    recorded_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HrQualification(Base):
    __tablename__ = "hr_qualification"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('degree', 'certificate', 'language', 'licence')", name="kind_valid"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(160))
    issuer: Mapped[str] = mapped_column(String(160))
    awarded_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class HrDocument(Base):
    """Personnel file document. Soft delete only: ``deleted_at`` hides it, bytes stay."""

    __tablename__ = "hr_document"
    __table_args__ = (
        CheckConstraint(
            "category IN ('contract', 'id_copy', 'certificate', 'payslip', 'other')",
            name="category_valid",
        ),
        CheckConstraint("visibility IN ('employee', 'hr_only')", name="visibility_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("hr_employee.id"), index=True)
    category: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(160))
    filename: Mapped[str] = mapped_column(String(160))
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    visibility: Mapped[str] = mapped_column(String(16))
    uploaded_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
