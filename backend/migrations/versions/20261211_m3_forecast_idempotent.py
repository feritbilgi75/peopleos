"""m3 forecast run is saved once (FR-FORECAST-009)

Adds a content digest and an optional Idempotency-Key to ``pa_forecast_run``, each under a
unique constraint. Old rows keep NULL in all three columns; NULLs never collide, so the
migration cannot fail on duplicates that were saved before this guard existed.

Revision ID: m3_forecast_idem
Revises: merge_wave_heads
Create Date: 2026-12-11 22:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m3_forecast_idem"
down_revision: str | Sequence[str] | None = "merge_wave_heads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pa_forecast_run", schema=None) as batch_op:
        batch_op.add_column(sa.Column("content_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("request_hash", sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint("uq_pa_forecast_run_content", ["content_hash"])
        batch_op.create_unique_constraint(
            "uq_pa_forecast_run_idem", ["created_by_user_id", "idempotency_key"]
        )


def downgrade() -> None:
    with op.batch_alter_table("pa_forecast_run", schema=None) as batch_op:
        batch_op.drop_constraint("uq_pa_forecast_run_idem", type_="unique")
        batch_op.drop_constraint("uq_pa_forecast_run_content", type_="unique")
        batch_op.drop_column("request_hash")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("content_hash")
