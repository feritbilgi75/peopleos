"""m4 workflow documents (FR-WORKFLOW-012)

Revision ID: m4_workflow_documents
Revises: m2_career
Create Date: 2026-12-10 10:00:00.000000

Department steps (FR-WORKFLOW-013) need no schema change: a step's assignee is stored as
``dept:<code>`` in the existing ``xp_workflow_step.assignee`` column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m4_workflow_documents"
down_revision: str | None = "m2_career"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "xp_workflow_document",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("instance_id", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=120), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("suggested_kind", sa.String(length=24), nullable=False),
        sa.Column("matched_keywords", sa.JSON(), nullable=False),
        sa.Column("suggested_fields", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(length=16), nullable=False),
        sa.Column("confirmed_kind", sa.String(length=24), nullable=True),
        sa.Column("confirmed_fields", sa.JSON(), nullable=True),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["instance_id"],
            ["xp_workflow_instance.id"],
            name=op.f("fk_xp_workflow_document_instance_id_xp_workflow_instance"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_xp_workflow_document")),
    )
    with op.batch_alter_table("xp_workflow_document", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_xp_workflow_document_instance_id"), ["instance_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_xp_workflow_document_uploaded_by_user_id"),
            ["uploaded_by_user_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("xp_workflow_document", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_xp_workflow_document_uploaded_by_user_id"))
        batch_op.drop_index(batch_op.f("ix_xp_workflow_document_instance_id"))
    op.drop_table("xp_workflow_document")
