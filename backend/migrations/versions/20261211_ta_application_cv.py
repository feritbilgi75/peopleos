"""talent recruiting: CV file per application (FR-ATS-002 file upload)

A .txt or text-based .pdf file, at most 2 MB. Its extracted text goes to
ta_application.cv_text. Candidate erasure deletes the row.

Revision ID: ta_application_cv
Revises: identity_activation
Create Date: 2026-12-11 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ta_application_cv"
down_revision: str | Sequence[str] | None = "identity_activation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ta_application_cv",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=100), nullable=False),
        sa.Column("content_type", sa.String(length=20), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("pages", sa.Integer(), nullable=True),
        sa.Column("text_truncated", sa.Boolean(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Integer(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "content_type IN ('text/plain','application/pdf')",
            name=op.f("ck_ta_application_cv_application_cv_type"),
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 2097152",
            name=op.f("ck_ta_application_cv_application_cv_size"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ta_application.id"],
            name=op.f("fk_ta_application_cv_application_id_ta_application"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ta_application_cv")),
        sa.UniqueConstraint("application_id", name=op.f("uq_ta_application_cv_application_id")),
    )


def downgrade() -> None:
    op.drop_table("ta_application_cv")
