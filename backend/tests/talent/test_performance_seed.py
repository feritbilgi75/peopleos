"""Module 2 performance: demo data (seed) is complete, deterministic and leaves old values alone."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.models_registry import metadata
from app.modules.talent.performance.models import (
    TaGoal,
    TaReview,
    TaReviewCycle,
)
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import Ctx

API = "/api/v1/talent/performance"
PERFORMANCE_TABLES = (
    "ta_review_cycle",
    "ta_goal",
    "ta_goal_checkin",
    "ta_review",
    "ta_feedback_request",
    "ta_feedback_response",
    "ta_feedback_note",
)


def test_six_cycles_five_released_one_current(ctx: Ctx) -> None:
    with ctx.db() as db:
        cycles = list(
            db.execute(select(TaReviewCycle).order_by(TaReviewCycle.period_start)).scalars()
        )
    assert [c.name for c in cycles] == [
        "2024 H1 review",
        "2024 H2 review",
        "2025 H1 review",
        "2025 H2 review",
        "2026 H1 review",
        "2026 H2 review",
    ]
    assert [c.status for c in cycles] == ["released"] * 5 + ["self_review"]


def test_released_cycles_have_final_ratings_and_the_current_cycle_has_none(ctx: Ctx) -> None:
    with ctx.db() as db:
        released = {
            c.id
            for c in db.execute(
                select(TaReviewCycle).where(TaReviewCycle.status == "released")
            ).scalars()
        }
        current = db.execute(
            select(TaReviewCycle.id).where(TaReviewCycle.status != "released")
        ).scalar_one()
        manager = list(db.execute(select(TaReview).where(TaReview.kind == "manager")).scalars())
        assert manager and all(r.cycle_id in released for r in manager)
        for r in manager:
            assert r.status == "submitted" and r.final_overall is not None
            assert 1 <= r.final_overall <= 5
            assert r.final_overall == (r.calibrated_overall or r.overall)
        assert (
            db.execute(
                select(func.count())
                .select_from(TaReview)
                .where(TaReview.cycle_id == current, TaReview.final_overall.is_not(None))
            ).scalar_one()
            == 0
        )


def test_goals_are_measured_and_inside_their_range(ctx: Ctx) -> None:
    with ctx.db() as db:
        goals = list(db.execute(select(TaGoal)).scalars())
    assert {g.kind for g in goals} == {"objective", "key_result", "kpi"}
    assert {g.owner_kind for g in goals} == {"company", "department", "person"}
    for g in goals:
        if g.kind != "objective":
            assert g.baseline is not None and g.target is not None and g.baseline != g.target
            low, high = sorted((g.baseline, g.target))
            assert low <= g.current <= high  # type: ignore[operator]


def test_demo_users_find_something_on_every_screen(
    ctx: Ctx, employee: TestClient, manager: TestClient, hr: TestClient
) -> None:
    ayla = ctx.employee_id("employee")
    cycles = employee.get(f"{API}/cycles").json()
    current = next(c for c in cycles if c["status"] == "self_review")
    last_released = next(c for c in cycles if c["status"] == "released")
    # a released result for the employee, and an empty self review form in the current cycle
    mine = employee.get(f"{API}/reviews/{last_released['id']}/self").json()
    assert mine["result"] is not None and mine["manager_review"]["comments"]
    assert employee.get(f"{API}/reviews/{current['id']}/self").json()["self_review"] is None
    # goals for the current cycle, including a check-in history
    tree = employee.get(f"{API}/goals/tree", params={"cycle_id": current["id"]}).json()["nodes"]
    mine_goals = [n for n in tree if n["owner_employee_id"] == ayla]
    assert any(n["kind"] == "key_result" and n["progress_pct"] is not None for n in mine_goals)
    # a team to review, a released 360 with five answers, the current one still hidden
    # while feedback is open, a request waiting for Ayla, and notes
    team = manager.get(f"{API}/reviews/{current['id']}/team").json()["rows"]
    assert ayla in [r["employee_id"] for r in team]
    r = manager.get(f"{API}/feedback/360/{current['id']}/{ayla}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "summary_hidden_until_closed"
    s = employee.get(f"{API}/feedback/360/{last_released['id']}/{ayla}").json()
    assert s["suppressed"] is False and s["responses"] == 5
    assert len(employee.get(f"{API}/feedback/requests/mine").json()) == 1
    assert employee.get(f"{API}/feedback/notes", params={"box": "received"}).json()["total"] >= 1
    assert hr.get(f"{API}/reviews/{current['id']}/all").json()["total"] > 0


def _digest(patch_out: bool, monkeypatch: pytest.MonkeyPatch) -> dict[str, list[tuple]]:
    if patch_out:
        monkeypatch.setattr("app.modules.talent.seed_m2.seed_performance", lambda *a, **k: None)
    engine = create_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed(db, employees=40, password="x" * 12, hasher=PasswordHasher(n=2**10), year=2026)
    out: dict[str, list[tuple]] = {}
    with engine.connect() as c:
        for table in (
            "hr_employee",
            "hr_compensation",
            "hr_leave_balance",
            "ta_employee_skill",
            "ta_course",
            "xp_recognition",
        ):
            rows = c.execute(text(f"select * from {table} order by 1, 2"))  # noqa: S608
            out[table] = [tuple(r) for r in rows]
        for table in PERFORMANCE_TABLES:
            rows = c.execute(text(f"select * from {table} order by 1"))  # noqa: S608
            out[table] = [tuple(r) for r in rows]
    engine.dispose()
    return out


def test_seed_is_deterministic_and_leaves_existing_values_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _digest(False, monkeypatch)
    second = _digest(False, monkeypatch)
    assert (
        first == second
    )  # same size, same data (random UUIDs are drawn from the seeded generator)
    assert first["ta_goal"] and first["ta_review"]
    without = _digest(True, monkeypatch)
    assert without["ta_goal"] == []
    for table, rows in without.items():
        if table not in PERFORMANCE_TABLES:
            assert rows == first[table], f"{table} changed when performance data was seeded"
