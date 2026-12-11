"""merge wave3 heads

Revision ID: merge_wave3_heads
Revises: lifecycle_access_files, pa_output_entry, ta_application_cv
Create Date: 2026-12-11 17:46:11.899078
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'merge_wave3_heads'
down_revision: str | None = ('lifecycle_access_files', 'pa_output_entry', 'ta_application_cv')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
