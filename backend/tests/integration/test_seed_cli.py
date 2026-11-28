"""The seed command: running it twice, ``--reset`` and ``--history``."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.analytics.models import PaModelRun
from app.modules.core_hr.hris.models import HrJobHistory
from app.modules.core_hr.hris.seed import HISTORY_ENV
from app.modules.core_hr.models import HrEmployee
from app.seed import _reset, seed_database


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine: Engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    yield build_session_factory(engine)
    engine.dispose()


def _counts(factory: sessionmaker[Session]) -> dict[str, int]:
    with factory() as db:
        return {
            t.name: int(db.scalar(select(func.count()).select_from(t)) or 0)
            for t in metadata.sorted_tables
        }


def test_second_run_leaves_the_database_alone(factory: sessionmaker[Session]) -> None:
    first = seed_database(factory, employees=40)
    assert "employees" in first
    before = _counts(factory)
    assert before["hr_employee"] == 40
    again = seed_database(factory, employees=40)
    assert again == "Database already seeded; use --reset to recreate."
    assert _counts(factory) == before


def test_reset_recreates_the_same_data_without_leftovers(
    factory: sessionmaker[Session],
) -> None:
    seed_database(factory, employees=40)
    before = _counts(factory)
    result = seed_database(factory, employees=40, reset=True)
    assert "employees" in result
    assert _counts(factory) == before  # same rows: nothing left behind, nothing missing


def test_reset_empties_every_table(factory: sessionmaker[Session]) -> None:
    seed_database(factory, employees=40)
    with factory() as db, db.begin():
        _reset(db)
    leftovers = {k: v for k, v in _counts(factory).items() if v}
    assert not leftovers, f"reset left rows behind: {leftovers}"


def test_reset_with_a_different_size_replaces_the_data(factory: sessionmaker[Session]) -> None:
    seed_database(factory, employees=40)
    seed_database(factory, employees=60, reset=True)
    assert _counts(factory)["hr_employee"] == 60


def _terminated(factory: sessionmaker[Session]) -> int:
    with factory() as db:
        return int(
            db.scalar(
                select(func.count())
                .select_from(HrEmployee)
                .where(HrEmployee.status == "terminated")
            )
            or 0
        )


def test_default_seed_has_no_leavers_and_history_flag_adds_them(
    factory: sessionmaker[Session],
) -> None:
    assert HISTORY_ENV not in os.environ
    seed_database(factory, employees=240)
    assert _terminated(factory) == 0  # the default seed (tests) stays small and static
    seed_database(factory, employees=240, reset=True, history=True)
    assert _terminated(factory) > 50, "24 months of leavers"
    assert HISTORY_ENV not in os.environ, "the flag must not leak into the process"
    with factory() as db:
        exits = db.scalar(
            select(func.count())
            .select_from(HrJobHistory)
            .where(HrJobHistory.change_type == "termination")
        )
        assert exits == _terminated(factory)
        # Module 3 trains its model on that history while seeding.
        assert db.scalar(select(func.count()).select_from(PaModelRun)) >= 1


def test_dashboard_seed_equals_the_month_by_month_computation(
    factory: sessionmaker[Session],
) -> None:
    """The seed reads all twelve months in one pass (speed). The values must be the ones a
    month-by-month computation gives, for every indicator, department and month."""
    from datetime import UTC, datetime

    from app.container import Ports
    from app.modules.analytics.dashboard.service import (
        Sources,
        history_start,
        load_facts,
        snapshot_rows,
    )
    from app.modules.analytics.domain import add_months, month_end, month_start
    from app.modules.analytics.models import PaMetricSnapshot

    seed_database(factory, employees=240, history=True)
    today = datetime.now(UTC).date()
    with factory() as db:
        stored = {
            (r.month, r.department_id, r.metric_key): (r.value, r.n, r.suppressed)
            for r in db.execute(select(PaMetricSnapshot)).scalars()
        }
        src = Sources.from_ports(Ports(), db)
        departments = sorted(d.id for d in src.directory.departments())
        checked = 0
        for i in range(12, 0, -1):
            month = add_months(month_start(today), -i)
            end = month_end(month)
            facts = load_facts(src, history_start(month, 1), end, [end], cost=True)
            for dept, key, value, n, suppressed in snapshot_rows(facts, departments, month, 5):
                got = stored[(month, dept, key)]
                assert (got[0] is None) == (value is None), (month, dept, key)
                if value is not None:
                    assert abs(float(got[0]) - value) < 1e-3, (month, dept, key)
                assert (got[1], got[2]) == (n, suppressed), (month, dept, key)
                checked += 1
    assert checked == len(stored) > 1000


def test_history_seed_keeps_positions_consistent(factory: sessionmaker[Session]) -> None:
    """Leavers and replacements must not break the position budget."""
    from decimal import Decimal

    from app.modules.core_hr.org import domain
    from app.modules.core_hr.org.models import HrPosition

    seed_database(factory, employees=240, history=True)
    with factory() as db:
        positions = {p.id: p for p in db.execute(select(HrPosition)).scalars()}
        filled: dict[int, Decimal] = {}
        for e in db.execute(select(HrEmployee)).scalars():
            if e.status == "terminated":
                continue
            assert e.position_id is not None
            assert positions[e.position_id].department_id == e.department_id
            filled[e.position_id] = filled.get(e.position_id, Decimal(0)) + domain.fte_of(
                e.employment_type
            )
        assert all(filled[i] <= positions[i].budgeted_fte for i in filled)
