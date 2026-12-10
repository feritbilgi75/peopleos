"""The payroll seed must survive the ``--history`` seed (hires on the 30th, exits on the 1st).

Since the run cuts the base pay of a part month (FR-PAY-009), a fixed 5,000 advance taken
from a one-day month gave a negative net and the whole seed stopped. The advance now covers
only months the person works in full.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.payroll import domain
from app.modules.core_hr.payroll.models import HrDeduction
from app.modules.core_hr.payroll.seed import _advance_window
from app.seed import seed_database


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine: Engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    yield build_session_factory(engine)
    engine.dispose()


def _emp(hired: date, left: date | None = None) -> HrEmployee:
    e = HrEmployee()
    e.hire_date = hired
    e.termination_date = left
    return e


def test_advance_window_skips_a_part_month_of_hire() -> None:
    assert _advance_window(_emp(date(2026, 6, 30)), "2026-06") == ("2026-07", "2026-08")
    assert _advance_window(_emp(date(2026, 6, 1)), "2026-06") == ("2026-06", "2026-08")


def test_advance_window_stops_before_the_month_of_exit() -> None:
    assert _advance_window(_emp(date(2025, 1, 1), date(2026, 7, 1)), "2026-05") == (
        "2026-05",
        "2026-06",
    )
    assert _advance_window(_emp(date(2025, 1, 1), date(2026, 5, 20)), "2026-05") is None
    assert _advance_window(_emp(date(2026, 8, 5)), "2026-05") is None  # hired after the window


def test_history_seed_builds_all_runs_and_no_advance_hits_a_part_month(
    factory: sessionmaker[Session],
) -> None:
    seed_database(factory, employees=240, history=True)  # raised "negative net" before the fix
    with factory() as db:
        employees = {e.id: e for e in db.execute(select(HrEmployee)).scalars()}
        advances = list(
            db.execute(select(HrDeduction).where(HrDeduction.kind == "advance")).scalars()
        )
    assert advances, "the seed still creates salary advances"
    for d in advances:
        e = employees[d.employee_id]
        assert d.end_period is not None
        period = d.start_period
        while period <= d.end_period:
            span = domain.employed_span(e.hire_date, e.termination_date, period)
            assert span == (domain.period_start(period), domain.period_end(period)), (
                f"advance of {e.employee_number} covers part month {period}"
            )
            period = domain.add_months(period, 1)
