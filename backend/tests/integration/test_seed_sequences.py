"""PostgreSQL id sequences after seeding.

Seed generators insert rows with explicit ids. PostgreSQL then still hands out id 1, 2, ... for
the next insert, which collides (``duplicate key ... pk_ta_goal``). ``sync_id_sequences`` moves
every sequence up to its table's largest id. SQLite has no sequences, so the real behaviour
tests only run when ``PEOPLEOS_TEST_DATABASE_URL`` points at PostgreSQL.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.dialects import postgresql

from app.models_registry import metadata
from app.seed import id_sequence_statements, sync_id_sequences
from tests.conftest import Ctx
from tests.talent.test_performance_api import goal, new_cycle

PREPARER = postgresql.dialect().identifier_preparer
ON_POSTGRES = os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql")


def test_statements_cover_every_auto_increment_table_and_only_those() -> None:
    statements = id_sequence_statements(metadata, PREPARER)
    expected = {t.name for t in metadata.sorted_tables if t.autoincrement_column is not None}
    assert len(statements) == len(expected) > 20
    assert "ta_goal" in expected and "hr_employee" in expected
    for table in expected:
        assert any(s.endswith(f"FROM {PREPARER.quote(table)}") for s in statements)


def test_statement_sets_the_sequence_to_the_largest_id() -> None:
    statement = next(
        s for s in id_sequence_statements(metadata, PREPARER) if s.endswith("FROM ta_goal")
    )
    assert statement == (
        "SELECT setval(pg_get_serial_sequence('ta_goal', 'id'), "
        "COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM ta_goal"
    )


@pytest.mark.skipif(ON_POSTGRES, reason="SQLite no-op check")
def test_sqlite_is_a_no_op(ctx: Ctx) -> None:
    with ctx.db() as db:
        assert sync_id_sequences(db) == 0


@pytest.mark.skipif(not ON_POSTGRES, reason="needs PEOPLEOS_TEST_DATABASE_URL (PostgreSQL)")
def test_postgres_sequences_are_at_or_above_max_id_after_seed(ctx: Ctx) -> None:
    behind: list[str] = []
    checked = 0
    with ctx.db() as db:
        for table in metadata.sorted_tables:
            column = table.autoincrement_column
            if column is None:
                continue
            seq = db.scalar(
                text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": table.name, "c": column.name}
            )
            assert seq, f"{table.name} has no sequence"
            largest = db.scalar(text(f'SELECT MAX("{column.name}") FROM "{table.name}"')) or 0  # noqa: S608
            last, called = db.execute(text(f"SELECT last_value, is_called FROM {seq}")).one()  # noqa: S608
            next_value = last + 1 if called else last
            checked += 1
            if next_value <= largest:
                behind.append(f"{table.name}: next {next_value} <= max {largest}")
    assert checked > 20
    assert behind == []


@pytest.mark.skipif(not ON_POSTGRES, reason="needs PEOPLEOS_TEST_DATABASE_URL (PostgreSQL)")
def test_postgres_inserts_through_the_api_do_not_collide_with_seeded_ids(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    cid = new_cycle(ctx, hr)
    # ta_goal is seeded with explicit ids up to ~2000; these two inserts must get fresh ids.
    objective = goal(ctx, hr, cid, kind="objective", baseline=None, target=None, unit=None)
    assert goal(ctx, hr, cid, parent_goal_id=objective["id"])["id"] != objective["id"]
    r = ctx.post(
        hr,
        "/api/v1/talent/recruiting/candidates",
        {"display_name": "Nora Brandt", "email": "nora.brandt@mail.example", "source": "referral"},
    )
    assert r.status_code == 201, r.text
