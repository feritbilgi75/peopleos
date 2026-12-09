"""m4 staffing recommendation (FR-DECISION-007/008)

Revision ID: m4_staffing_rec
Revises: m2_career
Create Date: 2026-12-10 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m4_staffing_rec"
down_revision: str | None = "m2_career"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "xp_staffing_recommendation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("subject_ref", sa.String(length=80), nullable=False),
        sa.Column("subject_label", sa.String(length=200), nullable=False),
        sa.Column("owner_employee_id", sa.Integer(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_xp_staffing_recommendation")),
    )
    with op.batch_alter_table("xp_staffing_recommendation", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_xp_staffing_recommendation_kind"), ["kind"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_xp_staffing_recommendation_owner_employee_id"),
            ["owner_employee_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_xp_staffing_recommendation_status"), ["status"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("xp_staffing_recommendation", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_xp_staffing_recommendation_status"))
        batch_op.drop_index(batch_op.f("ix_xp_staffing_recommendation_owner_employee_id"))
        batch_op.drop_index(batch_op.f("ix_xp_staffing_recommendation_kind"))
    op.drop_table("xp_staffing_recommendation")
