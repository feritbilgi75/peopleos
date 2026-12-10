"""Module 3 workforce planning and scenarios: fictional demo data.

Seeds one saved company headcount forecast and two saved scenarios, so the planning pages
are not empty after ``seed.py``. Everything is computed from the other modules' data through
``ports`` by the same engine the API uses; no number is typed in.

A company with less than a year of history cannot be forecast (``NotEnoughHistory``); then
the seed does nothing. It also does nothing when a port leaves a read unimplemented
(``NotImplementedError``): the real adapters do not raise it any more, the guard stays and
``test_forecast_api.py`` simulates such a source.
The owner is the first HR admin account. ``rng`` only picks the size of the demo hiring plan.
"""

from __future__ import annotations

import random
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.modules.analytics.domain import SYNTHETIC
from app.modules.analytics.planning import scenario as sc
from app.modules.analytics.planning.repository import (
    ForecastRepository,
    FrozenRepository,
    ScenarioRepository,
)
from app.modules.analytics.planning.service import (
    ForecastParams,
    NotEnoughHistory,
    PlanningEngine,
    PlanningSources,
    forecast_digest,
    levers_json,
    outcome_parts,
)
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role

if TYPE_CHECKING:
    from app.container import Ports

MIN_GROUP_SIZE = 5  # same as the default survey_min_group_size


def seed_planning(
    db: Session, rng: random.Random, ports: Ports, *, today: date | None = None
) -> int:
    """Create the demo records once. Returns how many rows were written."""
    today = today or datetime.now(UTC).date()
    forecasts, scenarios = ForecastRepository(db), ScenarioRepository(db)
    owners = AccountDirectory(db).with_roles([Role.HR_ADMIN])
    if not owners or forecasts.count() or scenarios.count():
        return 0
    owner = owners[0].user_id
    try:
        engine = PlanningEngine(
            PlanningSources.from_ports(ports, db), FrozenRepository(db), MIN_GROUP_SIZE, today
        )
        outcome = engine.forecast(
            ForecastParams("headcount", None, 12, "auto", 5.0, 0.0, 1), cost_allowed=True
        )
        start, _grades = engine.scenario_inputs()
        biggest = max(start, key=lambda d: d.heads)
        cost_per_head = biggest.monthly_cost / biggest.heads if biggest.heads else 0.0
        plans = {
            f"Hire {biggest.name} team": sc.Levers(
                hiring=(
                    sc.HirePlan(biggest.department_id, 2, rng.randint(4, 8), cost_per_head * 12),
                )
            ),
            "Pay raise 4% for everyone": sc.Levers(raises=(sc.Raise(4.0, "all", None, 4),)),
        }
        results = {name: engine.scenario(levers) for name, levers in plans.items()}
    except (NotImplementedError, NotEnoughHistory):
        return 0

    now = datetime.now(UTC)
    params, mape, points = outcome_parts(outcome)
    forecasts.add(
        name="Company headcount, +5% objective",
        target="headcount",
        department_id=None,
        method=outcome.result.method,
        params=params,
        horizon=12,
        mape=mape,
        points=points,
        data_label=SYNTHETIC,
        created_at=now,
        created_by_user_id=owner,
        content_hash=forecast_digest(
            "headcount", None, outcome.result.method, 12, params, mape, points
        ),
    )
    for name, levers in plans.items():
        scenarios.add(
            name=name,
            levers=levers_json(levers),
            result=results[name],
            as_of=today,
            owner_user_id=owner,
            now=now,
        )
    return 3
