"""ess profile change: name and work e-mail change requests (FR-ESS-009)

Revision ID: ess_profile_change
Revises: m2_career
Create Date: 2026-12-10 10:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'ess_profile_change'
down_revision: str | None = 'm2_career'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('hr_profile_change',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('first_name', sa.String(length=80), nullable=True),
    sa.Column('last_name', sa.String(length=80), nullable=True),
    sa.Column('work_email', sa.String(length=254), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('requested_by_user_id', sa.Integer(), nullable=True),
    sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_by_user_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('note', sa.String(length=200), nullable=True),
    sa.ForeignKeyConstraint(['employee_id'], ['hr_employee.id'], name=op.f('fk_hr_profile_change_employee_id_hr_employee')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_hr_profile_change'))
    )
    with op.batch_alter_table('hr_profile_change', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_hr_profile_change_employee_id'), ['employee_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_hr_profile_change_status'), ['status'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('hr_profile_change', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_hr_profile_change_status'))
        batch_op.drop_index(batch_op.f('ix_hr_profile_change_employee_id'))

    op.drop_table('hr_profile_change')
