"""m3 output entries: work output that HR enters (PDF 3.2.1, output per FTE)

Adds ``pa_output_entry``: one measure, one month, one department (NULL means the company).
Nothing existing is changed or backfilled. The revision also joins the two heads that
main had (lifecycle_access_files and ta_application_cv), so the history has one head again.

Revision ID: pa_output_entry
Revises: lifecycle_access_files, ta_application_cv
Create Date: 2026-12-11 23:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "pa_output_entry"
down_revision: str | Sequence[str] | None = ("lifecycle_access_files", "ta_application_cv")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pa_output_entry",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("measure_key", sa.String(length=60), nullable=False),
        sa.Column("measure_name", sa.String(length=60), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("month", "department_id", "measure_key", name="uq_pa_output_entry"),
    )
    with op.batch_alter_table("pa_output_entry", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pa_output_entry_month"), ["month"], unique=False)
        batch_op.create_index(
            "uq_pa_output_entry_company",
            ["month", "measure_key"],
            unique=True,
            sqlite_where=sa.text("department_id IS NULL"),
            postgresql_where=sa.text("department_id IS NULL"),
        )


def downgrade() -> None:
    with op.batch_alter_table("pa_output_entry", schema=None) as batch_op:
        batch_op.drop_index("uq_pa_output_entry_company")
        batch_op.drop_index(batch_op.f("ix_pa_output_entry_month"))
    op.drop_table("pa_output_entry")
