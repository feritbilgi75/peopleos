"""m2 candidate erasure and internal move ledger

Revision ID: m2_erasure_moves
Revises: m2_career
Create Date: 2026-12-10 10:00:00.000000

``ta_candidate.erased_at`` marks a candidate whose personal data HR erased (FR-ATS-009).
``ta_internal_move`` records each internal hire HR applied to the Module 1 employee record,
once per application (FR-TALENT-205).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m2_erasure_moves"
down_revision: str | None = "m2_career"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("ta_candidate", schema=None) as batch_op:
        batch_op.add_column(sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "ta_internal_move",
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("change_types", sa.String(length=80), nullable=False),
        sa.Column("applied_by_user_id", sa.Integer(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ta_application.id"],
            name=op.f("fk_ta_internal_move_application_id_ta_application"),
        ),
        sa.PrimaryKeyConstraint("application_id", name=op.f("pk_ta_internal_move")),
    )
    with op.batch_alter_table("ta_internal_move", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_ta_internal_move_employee_id"), ["employee_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("ta_internal_move", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_ta_internal_move_employee_id"))
    op.drop_table("ta_internal_move")
    with op.batch_alter_table("ta_candidate", schema=None) as batch_op:
        batch_op.drop_column("erased_at")
