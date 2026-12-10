"""payroll overtime paid week: which run paid each overtime week (FR-PAY-009)

Late approved overtime is now brought forward to the next open run. To know what is still
unpaid, every run records the weeks it paid. Existing calculated and approved runs get
their rows here: each approved timesheet week with overtime whose Thursday lies in the run's
period is recorded as paid by that run (a calculated run replaces its rows when it is
calculated again, so an approval without a new calculation is still covered). The old code cannot tell a week approved before the lock
from one approved after it, so the backfill assumes paid; this can leave a real late week
of an old run unpaid, but it never pays a week twice.

Revision ID: payroll_overtime_paid_week
Revises: merge_wave_heads
Create Date: 2026-12-11
"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op

revision: str = "payroll_overtime_paid_week"
down_revision: str | Sequence[str] | None = "merge_wave_heads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    paid = op.create_table(
        "hr_overtime_paid_week",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("iso_year", sa.Integer(), nullable=False),
        sa.Column("iso_week", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False),
        sa.Column("brought_forward", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "overtime_minutes > 0", name=op.f("ck_hr_overtime_paid_week_positive_minutes")
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["hr_employee.id"],
            name=op.f("fk_hr_overtime_paid_week_employee_id_hr_employee"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["hr_payroll_run.id"],
            name=op.f("fk_hr_overtime_paid_week_run_id_hr_payroll_run"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hr_overtime_paid_week")),
        sa.UniqueConstraint("employee_id", "week_start", name="uq_hr_overtime_paid_week"),
    )
    with op.batch_alter_table("hr_overtime_paid_week", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_hr_overtime_paid_week_run_id"), ["run_id"], unique=False
        )

    # Backfill: calculated and approved runs paid the approved weeks of their period.
    bind = op.get_bind()
    runs = dict(
        bind.execute(
            sa.text(
                "SELECT period, id FROM hr_payroll_run WHERE status IN ('calculated', 'approved')"
            )
        ).all()
    )
    if not runs:
        return
    rows = []
    for employee_id, iso_year, iso_week, minutes in bind.execute(
        sa.text(
            "SELECT employee_id, iso_year, iso_week, overtime_minutes FROM hr_timesheet "
            "WHERE status = 'approved' AND overtime_minutes > 0"
        )
    ).all():
        thursday = date.fromisocalendar(iso_year, iso_week, 4)
        run_id = runs.get(f"{thursday.year:04d}-{thursday.month:02d}")
        if run_id is None:
            continue
        rows.append(
            {
                "employee_id": employee_id,
                "week_start": date.fromisocalendar(iso_year, iso_week, 1),
                "iso_year": iso_year,
                "iso_week": iso_week,
                "run_id": run_id,
                "overtime_minutes": minutes,
                "brought_forward": False,
            }
        )
    if rows:
        op.bulk_insert(paid, rows)


def downgrade() -> None:
    with op.batch_alter_table("hr_overtime_paid_week", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_hr_overtime_paid_week_run_id"))
    op.drop_table("hr_overtime_paid_week")
