"""identity activation: one-time links for a new or reopened sign-in (FR-LIFE-012)

Only the SHA-256 of each token is stored.

Revision ID: identity_activation
Revises: merge_wave2_heads
Create Date: 2026-12-11 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "identity_activation"
down_revision: str | Sequence[str] | None = "merge_wave2_heads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "identity_activation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["identity_user.id"],
            name=op.f("fk_identity_activation_user_id_identity_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_activation")),
    )
    with op.batch_alter_table("identity_activation", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_identity_activation_token_hash"), ["token_hash"], unique=True
        )
        batch_op.create_index(
            batch_op.f("ix_identity_activation_user_id"), ["user_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("identity_activation", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_identity_activation_user_id"))
        batch_op.drop_index(batch_op.f("ix_identity_activation_token_hash"))
    op.drop_table("identity_activation")
