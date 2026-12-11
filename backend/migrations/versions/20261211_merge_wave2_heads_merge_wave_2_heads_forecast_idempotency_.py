"""merge wave 2 heads (forecast idempotency, payroll overtime paid week)

Revision ID: merge_wave2_heads
Revises: m3_forecast_idem, payroll_overtime_paid_week
Create Date: 2026-12-11 03:11:57.814520
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'merge_wave2_heads'
down_revision: str | None = ('m3_forecast_idem', 'payroll_overtime_paid_week')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
