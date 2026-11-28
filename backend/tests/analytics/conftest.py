"""Shared setup for the analytics API tests that run on the port fakes.

The test database is seeded by ``app.seed.seed`` with the real Module 1, 2 and 4 adapters.
Since those adapters are real, the Module 3 seed hooks also write ``pa_`` rows from that
40-person demo company (frozen months, a demo forecast, demo scenarios). The tests in
``test_dashboard_*``, ``test_forecast_*`` and ``test_scenario_*`` swap every Module 3 port for
the fakes in ``tests/analytics/fakes.py`` and assume they start with no ``pa_`` rows of their
own. Rows written from another company would mix two data sets in one answer.

So for those modules every ``pa_`` table is emptied before the test body runs. A test that
wants the seed's rows asks for the ``keep_seeded_analytics`` fixture.
"""

from __future__ import annotations

import pytest

from app.core.db import Base

CLEANED_MODULE_PREFIXES = (
    "tests.analytics.test_dashboard_",
    "tests.analytics.test_forecast_",
    "tests.analytics.test_scenario_",
)


@pytest.fixture
def keep_seeded_analytics() -> None:
    """Marker fixture: the test works on the ``pa_`` rows the app seed wrote."""


@pytest.fixture(autouse=True)
def _empty_pa_tables(request: pytest.FixtureRequest) -> None:
    if "ctx" not in request.fixturenames:
        return  # pure domain tests have no database
    if not request.module.__name__.startswith(CLEANED_MODULE_PREFIXES):
        return
    if "keep_seeded_analytics" in request.fixturenames:
        return
    ctx = request.getfixturevalue("ctx")
    with ctx.db() as db, db.begin():
        for table in reversed(Base.metadata.sorted_tables):
            if table.name.startswith("pa_"):
                db.execute(table.delete())
