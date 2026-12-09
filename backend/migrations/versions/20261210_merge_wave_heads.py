"""merge wave heads

Joins the four parallel Alembic heads of the 2026-12-10 work wave (profile change requests,
candidate erasure and internal moves, staffing recommendation, workflow documents) into one.
No schema change: every table was created by the revision it belongs to.

Revision ID: merge_wave_heads
Revises: ess_profile_change, m2_erasure_moves, m4_staffing_rec, m4_workflow_documents
Create Date: 2026-12-10
"""
from collections.abc import Sequence

revision: str = "merge_wave_heads"
down_revision: str | Sequence[str] | None = (
    "ess_profile_change",
    "m2_erasure_moves",
    "m4_staffing_rec",
    "m4_workflow_documents",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to do: this revision only merges heads."""


def downgrade() -> None:
    """Nothing to undo."""
