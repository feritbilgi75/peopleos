"""Module 3 dashboard: demo snapshots in ``pa_metric_snapshot``.

The dashboard computes live, so it needs no seed rows. The forecast slice reads frozen
month-end values when they exist, so the seed freezes the 12 finished months before
today. Rules: own tables only, other modules through ``ports``.

The real Module 1 and 2 adapters do not raise ``NotImplementedError`` any more. The guard
below stays for a port that leaves a read unimplemented: then there is nothing to freeze and
the seed does nothing (``test_dashboard_api.py`` simulates such a source). ``rng`` is unused:
snapshot values come from the other modules' data, not from chance.
"""

from __future__ import annotations

import random
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.analytics.dashboard.repository import SnapshotRepository
from app.modules.analytics.dashboard.service import (
    Sources,
    history_start,
    load_facts,
    snapshot_rows,
)
from app.modules.analytics.domain import add_months, month_end, month_start

if TYPE_CHECKING:
    from app.container import Ports

SEED_MONTHS = 12
MIN_GROUP_SIZE = 5  # same as the default survey_min_group_size


def seed_dashboard(
    db: Session, rng: random.Random, ports: Ports, *, today: date | None = None
) -> int:
    """Freeze the finished months before ``today``. Returns the number of rows written."""
    today = today or datetime.now(UTC).date()
    src = Sources.from_ports(ports, db)
    repo = SnapshotRepository(db)
    try:
        departments = sorted(d.id for d in src.directory.departments())
        months = [add_months(month_start(today), -i) for i in range(SEED_MONTHS, 0, -1)]
        todo = [m for m in months if not repo.count(m)]
        if not todo:
            return 0
        # One bulk read for all months instead of one per month: every formula filters by
        # date, so a wider window gives the same values (tests/integration/test_seed_cli.py).
        ends = [month_end(m) for m in todo]
        facts = load_facts(src, history_start(todo[0], 1), ends[-1], ends, cost=True)
        written = 0
        for month in todo:
            written += repo.add_all(
                month,
                snapshot_rows(facts, departments, month, MIN_GROUP_SIZE),
                created_at=datetime.now(UTC),
                created_by_user_id=None,
            )
        return written
    except NotImplementedError:
        return 0  # a port leaves a read unimplemented: nothing to freeze
