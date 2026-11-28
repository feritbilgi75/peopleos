"""Module 2 onboarding and offboarding: ORM models (infrastructure); own table prefix only.

Seven tables (MODULE2_PLAN.md section 3.2). Foreign keys stay inside ``ta_``. Employees,
departments, positions and users are plain integers. No file content is stored: a document
row holds a status only. Access rows track a task and its proof, not a real system account.

Template versions are immutable rows. A change inserts a new row with the next version in the
same ``family_id`` and switches the old row off, so an open case keeps the list it started with.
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

_OPEN = "status IN ('draft','pending_approval','active')"


class TaChecklistTemplate(Base):
    __tablename__ = "ta_checklist_template"
    __table_args__ = (
        CheckConstraint("kind IN ('onboarding','offboarding')", name="template_kind"),
        UniqueConstraint("family_id", "version", name="uq_ta_template_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    family_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(80))
    department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TaChecklistTemplateItem(Base):
    __tablename__ = "ta_checklist_template_item"
    __table_args__ = (
        CheckConstraint(
            "category IN ('task','document','access_grant','access_revoke')",
            name="template_item_category",
        ),
        CheckConstraint(
            "owner_kind IN ('hr','manager','self','department')", name="template_item_owner"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("ta_checklist_template.id"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(14))
    owner_kind: Mapped[str] = mapped_column(String(10))
    owner_department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    offset_days: Mapped[int] = mapped_column(Integer, default=0)
    system_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    document_type: Mapped[str | None] = mapped_column(String(40), nullable=True)


class TaAccessSystem(Base):
    """A system a person may need access to. Demo systems only: nothing connects to them."""

    __tablename__ = "ta_access_system"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    owner_department_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TaLifecycleCase(Base):
    __tablename__ = "ta_lifecycle_case"
    __table_args__ = (
        CheckConstraint("kind IN ('onboarding','offboarding')", name="case_kind"),
        CheckConstraint(
            "status IN ('draft','pending_approval','active','completed','cancelled','rejected')",
            name="case_status",
        ),
        # One process per hire: a second trigger for the same application changes nothing.
        UniqueConstraint("application_id", name="uq_ta_lifecycle_case_application"),
        UniqueConstraint("created_by_user_id", "idempotency_key", name="uq_ta_lifecycle_case_idem"),
        # One open case per person and kind.
        Index(
            "uq_ta_lifecycle_open_case",
            "employee_id",
            "kind",
            unique=True,
            sqlite_where=text(_OPEN),
            postgresql_where=text(_OPEN),
        ),
        Index("ix_ta_lifecycle_case_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    # Empty for a joiner until the approval creates the employee record.
    employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    application_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Name and job of a joiner without an employee record yet. Cleared of use once one exists.
    person_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    position_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    department_id: Mapped[int] = mapped_column(Integer, index=True)
    manager_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    effective_date: Mapped[date] = mapped_column(Date)
    exit_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_checklist_template.id"), nullable=True
    )
    template_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    created_by_user_id: Mapped[int] = mapped_column(Integer)
    submitted_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    termination_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaLifecycleTask(Base):
    __tablename__ = "ta_lifecycle_task"
    __table_args__ = (
        CheckConstraint(
            "category IN ('task','access_grant','access_revoke')", name="task_category"
        ),
        CheckConstraint("status IN ('open','done','blocked','skipped')", name="task_status"),
        CheckConstraint(
            "(assignee_employee_id IS NULL) <> (assignee_role IS NULL)", name="task_assignee"
        ),
        Index("ix_ta_lifecycle_task_due", "status", "due_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("ta_lifecycle_case.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(14), default="task")
    assignee_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    assignee_role: Mapped[str | None] = mapped_column(String(8), nullable=True)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(8), default="open")
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    system_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    done_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    overdue_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TaLifecycleDocument(Base):
    """Document tracking. The file itself stays in Module 1; this row holds the status only."""

    __tablename__ = "ta_lifecycle_document"
    __table_args__ = (
        CheckConstraint(
            "status IN ('missing','received','verified','waived')", name="document_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("ta_lifecycle_case.id"), index=True)
    document_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), default="missing")
    due_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    checked_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TaAccessGrant(Base):
    __tablename__ = "ta_access_grant"
    __table_args__ = (
        CheckConstraint("status IN ('requested','active','revoked')", name="grant_status"),
        Index("ix_ta_access_grant_employee_status", "employee_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(Integer)
    system_key: Mapped[str] = mapped_column(ForeignKey("ta_access_system.key"))
    case_id: Mapped[int | None] = mapped_column(ForeignKey("ta_lifecycle_case.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="requested")
    granted_task_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_lifecycle_task.id"), nullable=True
    )
    revoked_task_id: Mapped[int | None] = mapped_column(
        ForeignKey("ta_lifecycle_task.id"), nullable=True
    )
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
