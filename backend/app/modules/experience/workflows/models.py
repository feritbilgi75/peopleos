"""Workflow engine persistence (tables prefixed ``xp_workflow_``)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class XpWorkflowDefinition(Base):
    """A versioned request type. Editing in the builder creates a new version; running
    instances keep pointing at the version they were started with."""

    __tablename__ = "xp_workflow_definition"
    __table_args__ = (UniqueConstraint("key", "version", name="uq_xp_workflow_definition_kv"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(40), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(24))  # leave | document | onboarding | general
    fields: Mapped[list] = mapped_column(JSON)
    fulfilment_group: Mapped[str | None] = mapped_column(String(24), nullable=True)
    fulfilment_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class XpWorkflowStep(Base):
    __tablename__ = "xp_workflow_step"
    __table_args__ = (UniqueConstraint("definition_id", "position", name="uq_xp_workflow_step"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("xp_workflow_definition.id"))
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    assignee: Mapped[str] = mapped_column(String(24))  # manager | hr | hr_admin


class XpWorkflowInstance(Base):
    __tablename__ = "xp_workflow_instance"
    __table_args__ = (
        UniqueConstraint(
            "requester_user_id", "idempotency_key", name="uq_xp_workflow_instance_idem"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("xp_workflow_definition.id"))
    requester_user_id: Mapped[int] = mapped_column(Integer, index=True)
    requester_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(160))
    state: Mapped[str] = mapped_column(String(24), index=True)
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # SHA-256 of the submitted body: a reused key with different content is refused.
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class XpWorkflowTask(Base):
    __tablename__ = "xp_workflow_task"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("xp_workflow_instance.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # approval | fulfilment
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    assignee_employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    assignee_group: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class XpWorkflowHistory(Base):
    __tablename__ = "xp_workflow_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("xp_workflow_instance.id"), index=True)
    from_state: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_state: Mapped[str] = mapped_column(String(24))
    action: Mapped[str] = mapped_column(String(16))
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_label: Mapped[str] = mapped_column(String(120))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class XpWorkflowDocument(Base):
    """A file attached to a request, with the rule-based reading of it (FR-WORKFLOW-012).

    ``suggested_*`` is what the rules read; ``confirmed_*`` is what an approver accepted or
    corrected. Until then the reading is shown as "suggested, not verified".
    """

    __tablename__ = "xp_workflow_document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("xp_workflow_instance.id"), index=True)
    uploaded_by_user_id: Mapped[int] = mapped_column(Integer, index=True)
    filename: Mapped[str] = mapped_column(String(120))
    content_type: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    suggested_kind: Mapped[str] = mapped_column(String(24))
    matched_keywords: Mapped[list] = mapped_column(JSON)
    suggested_fields: Mapped[list] = mapped_column(JSON)
    review_status: Mapped[str] = mapped_column(String(16))  # suggested | confirmed | corrected
    confirmed_kind: Mapped[str | None] = mapped_column(String(24), nullable=True)
    confirmed_fields: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
