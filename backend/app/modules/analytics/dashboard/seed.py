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
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.analytics.dashboard.metrics import fte, measure_key
from app.modules.analytics.dashboard.repository import OutputRepository, SnapshotRepository
from app.modules.analytics.dashboard.service import (
    Sources,
    history_start,
    load_facts,
    snapshot_rows,
)
from app.modules.analytics.domain import add_months, month_end, month_start
from app.modules.analytics.models import PaOutputEntry
from app.modules.core_hr.ports import EmploymentSpellDTO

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


# --- Demo work output (PDF 3.2.1: output per FTE) ------------------------------------------------

OUTPUT_MONTHS = 24  # the earliest month a caller may ask for, up to and including this month
COMPANY_REVENUE = ("Revenue", "TRY", 68_000.0)  # per FTE per month; fictional
DEPARTMENT_OUTPUT = {  # department code: (measure, unit, per FTE per month); fictional
    "SUP": ("Tickets resolved", "tickets", 118.0),
    "SAL": ("Deals closed", "deals", 2.6),
    "ENG": ("Story points delivered", "points", 21.0),
}


def seed_output(db: Session, rng: random.Random, ports: Ports, *, today: date | None = None) -> int:
    """Demo output entries: a company revenue series and one measure for three departments.

    The values follow the real FTE history times a fictional rate, a slow upward drift and
    a few percent of noise, so output per FTE moves a little and looks like a real series.
    Nothing is written when entries already exist. Returns the rows written.
    """
    today = today or datetime.now(UTC).date()
    src = Sources.from_ports(ports, db)
    current = month_start(today)
    first = add_months(current, -OUTPUT_MONTHS)
    repo = OutputRepository(db)
    if repo.between(first, current):
        return 0
    try:
        spells = src.history.spells(start=first, end=month_end(current))
        departments = {d.code: d.id for d in src.directory.departments()}
    except NotImplementedError:
        return 0  # a port leaves a read unimplemented: no FTE to base the demo on
    written = 0
    now = datetime.now(UTC)
    for i in range(OUTPUT_MONTHS + 1):
        month = add_months(first, i)
        end = min(month_end(month), today)
        drift = 1 + 0.005 * i
        series: list[tuple[int | None, str, str, float, list[EmploymentSpellDTO]]] = [
            (None, COMPANY_REVENUE[0], COMPANY_REVENUE[1], COMPANY_REVENUE[2], spells)
        ]
        for code, (name, unit, rate) in DEPARTMENT_OUTPUT.items():
            dept = departments.get(code)
            if dept is not None:
                members = [s for s in spells if s.department_id == dept]
                series.append((dept, name, unit, rate, members))
        for department_id, name, unit, rate, people in series:
            size = fte(people, end).value or 0.0
            noise = 1 + rng.uniform(-0.05, 0.05)
            if size <= 0:
                continue
            repo.add(
                PaOutputEntry(
                    month=month,
                    department_id=department_id,
                    measure_key=measure_key(name),
                    measure_name=name,
                    unit=unit,
                    value=Decimal(round(size * rate * drift * noise)),
                    created_at=now,
                    created_by_user_id=None,
                    updated_at=now,
                    updated_by_user_id=None,
                )
            )
            written += 1
    return written
