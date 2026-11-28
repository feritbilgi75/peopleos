"""Module 2 performance: the PerformanceFacts and PerformanceRecords adapters (for Module 3)."""

from __future__ import annotations

import dataclasses
from datetime import date

from fastapi.testclient import TestClient

from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO
from tests.conftest import Ctx
from tests.talent.test_performance_api import (
    API,
    advance,
    checkin,
    dept_objective,
    goal,
    new_cycle,
    write_review,
)


def facts(ctx: Ctx):  # type: ignore[no-untyped-def]
    db = ctx.db()
    return db, ctx.client.app.state.container.ports.performance_facts(db)


def test_only_released_ratings_leave_module_two(
    ctx: Ctx, hr: TestClient, manager: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    cid = new_cycle(ctx, hr, "manager_review")
    obj = dept_objective(ctx, hr, cid, 1)
    kr = goal(ctx, employee, cid, parent_goal_id=obj["id"], title="Coverage", baseline=0, target=10)
    checkin(ctx, employee, kr["id"], 5)
    write_review(ctx, manager, f"{cid}/employees/{ayla}", overall=4)
    for status in ("calibration",):
        advance(ctx, hr, cid, status)
    db, port = facts(ctx)
    with db:
        assert cid not in [c[0] for c in port.released_cycles()]  # not released yet
        assert port.ratings(cid) == []
        advance(ctx, hr, cid, "released")
    db, port = facts(ctx)
    with db:
        cycles = {c[0]: c for c in port.released_cycles()}
        assert cycles[cid] == (cid, "Test cycle", date(2026, 7, 1), date(2026, 12, 31))
        ratings = port.ratings(cid)
        assert ratings == [RatingDTO(ayla, cid, 4, 50.0)]
        assert port.latest_rating(ayla) == RatingDTO(ayla, cid, 4, 50.0)
        assert port.latest_rating(10**6) is None


def test_ratings_use_the_calibrated_value_and_carry_no_text(
    ctx: Ctx, hr: TestClient, manager: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    cid = new_cycle(ctx, hr, "manager_review")
    write_review(
        ctx, manager, f"{cid}/employees/{ayla}", overall=3, comments="TEXT-NOT-FOR-MODULE-3"
    )
    advance(ctx, hr, cid, "calibration")
    ctx.post(
        hr, f"{API}/reviews/{cid}/employees/{ayla}/calibrate", {"overall": 5, "note": "Because"}
    )
    advance(ctx, hr, cid, "released")
    db, port = facts(ctx)
    with db:
        [rating] = port.ratings(cid)
        assert rating.overall == 5
        assert {f.name for f in dataclasses.fields(rating)} == {
            "employee_id",
            "cycle_id",
            "overall",
            "goal_progress_pct",
        }
        assert "TEXT-NOT-FOR-MODULE-3" not in repr(rating)


def test_ratings_cover_only_submitted_manager_reviews(
    ctx: Ctx, hr: TestClient, manager: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    cid = new_cycle(ctx, hr, "self_review")
    write_review(ctx, employee, f"{cid}/self")  # a self review alone gives no rating
    advance(ctx, hr, cid, "manager_review")
    write_review(ctx, manager, f"{cid}/employees/{ayla}", submit=False)  # a draft gives none either
    advance(ctx, hr, cid, "released")
    db, port = facts(ctx)
    with db:
        assert port.ratings(cid) == []
        assert port.latest_rating(ayla) is None or port.latest_rating(ayla).cycle_id != cid  # type: ignore[union-attr]


def test_goal_outcomes_report_completion_by_due_date(
    ctx: Ctx, hr: TestClient, employee: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    cid = new_cycle(ctx, hr)
    done = goal(
        ctx, employee, cid, kind="kpi", title="Done KPI", baseline=0, target=10, due_on="2027-03-10"
    )
    open_ = goal(
        ctx, employee, cid, kind="kpi", title="Open KPI", baseline=0, target=10, due_on="2027-03-20"
    )
    dropped = goal(
        ctx, employee, cid, kind="kpi", title="Dropped", baseline=0, target=10, due_on="2027-03-15"
    )
    checkin(ctx, employee, done["id"], 10)
    checkin(ctx, employee, open_["id"], 4)
    employee.patch(
        f"{API}/goals/{dropped['id']}", json={"status": "dropped"}, headers=ctx.csrf(employee)
    )
    records = ctx.client.app.state.container.ports
    with ctx.db() as db:
        out = records.performance_records(db).goal_outcomes(
            start=date(2027, 3, 1), end=date(2027, 3, 31)
        )
        assert sorted(out, key=lambda o: o.due_on) == [
            GoalOutcomeDTO(ayla, date(2027, 3, 10), True),
            GoalOutcomeDTO(ayla, date(2027, 3, 20), False),
        ]
        assert (
            records.performance_records(db).goal_outcomes(
                start=date(2027, 4, 1), end=date(2027, 4, 30)
            )
            == []
        )
