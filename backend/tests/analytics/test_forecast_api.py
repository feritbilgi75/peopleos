"""Workforce forecast API (FR-ANALYTICS-302, MODULE3_PLAN.md section 3.2) against the port fakes.

The container's Module 3 ports are swapped for the in-memory fakes in
``tests/analytics/fakes.py``, so the tests run on a known workforce. Logins and audit rows
use the normal seeded database.
"""

from __future__ import annotations

import functools
import itertools
import random
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, select, update

from app.container import Ports
from app.modules.analytics.dashboard.metrics import fte as fte_metric
from app.modules.analytics.domain import month_end
from app.modules.analytics.models import PaForecastRun, PaMetricSnapshot, PaScenario
from app.modules.analytics.planning.seed import seed_planning
from app.platform.audit.models import AuditEventRow
from app.platform.identity.permissions import ROLE_PERMISSIONS, Permission, Role
from tests.analytics.fakes import TODAY, FakePorts, SyntheticWorkforce
from tests.conftest import Ctx

API = "/api/v1/analytics"
PREVIEW = f"{API}/forecasts/preview"
SAVE = f"{API}/forecasts"


@functools.cache
def workforce() -> SyntheticWorkforce:
    return SyntheticWorkforce()


@pytest.fixture
def fp(ctx: Ctx) -> Iterator[FakePorts]:
    fakes = FakePorts(workforce())
    container = ctx.client.app.state.container
    original = container.ports
    container.ports = fakes.ports()
    yield fakes
    container.ports = original


@pytest.fixture
def no_cost_for_specialist(monkeypatch: pytest.MonkeyPatch) -> None:
    """An HR specialist who may read all analytics but not pay-based numbers."""
    perms = ROLE_PERMISSIONS[Role.HR_SPECIALIST] - {Permission.ANALYTICS_COST_READ}
    monkeypatch.setitem(ROLE_PERMISSIONS, Role.HR_SPECIALIST, frozenset(perms))


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def _preview(ctx: Ctx, role: str = "hr_specialist", **body: Any) -> dict[str, Any]:
    r = ctx.post(ctx.as_role(role), PREVIEW, {"target": "headcount", **body})
    assert r.status_code == 200, r.text
    return r.json()


def _half_widths(body: dict[str, Any]) -> list[float]:
    return [(p["upper"] - p["lower"]) / 2 for p in body["forecast"]]


# --- Acceptance -------------------------------------------------------------------------------


def test_history_is_the_month_end_headcount_of_the_company(ctx: Ctx, fp: FakePorts) -> None:
    body = _preview(ctx)
    assert body["as_of"] == "2026-10" and len(body["history"]) == 36
    assert body["history"][0]["month"] == "2023-11" and body["history"][-1]["month"] == "2026-10"
    for point in body["history"]:
        month = date(int(point["month"][:4]), int(point["month"][5:]), 1)
        hand = sum(1 for p in fp.wf.people.values() if p.employed_on(month_end(month)))
        assert point["value"] == hand, point
    assert body["data_label"] == "synthetic" and body["filled_months"] == []


def test_seeded_company_forecast_shows_both_mapes_and_a_widening_band(
    ctx: Ctx, fp: FakePorts
) -> None:
    body = _preview(ctx, horizon=12)
    assert set(body["mape"]) == {"moving_average", "holt"}
    for m in body["mape"].values():
        assert m["value"] is not None and m["value"] >= 0 and m["used"] == 6
    half = _half_widths(body)
    assert len(half) == 12 and all(b > a for a, b in itertools.pairwise(half))
    assert all(p["lower"] <= p["value"] <= p["upper"] for p in body["forecast"])
    assert body["forecast"][0]["month"] == "2026-11"
    assert "approximate 95% range" in body["interval_note"].lower()


def test_auto_picks_lower_holdout_mape(ctx: Ctx, fp: FakePorts) -> None:
    for target in ("headcount", "fte", "labour_cost"):
        body = _preview(ctx, target=target)
        mapes = {k: v["value"] for k, v in body["mape"].items()}
        assert body["method"] == min(mapes, key=lambda k: (mapes[k], k != "moving_average"))
        assert body["requested_method"] == "auto"
    forced = _preview(ctx, method="holt")
    assert forced["method"] == "holt" and forced["fit"]["alpha"] is not None
    assert _preview(ctx, method="moving_average")["fit"]["alpha"] is None


def test_moving_average_forecast_is_flat_and_equals_mean_of_last_three(
    ctx: Ctx, fp: FakePorts
) -> None:
    body = _preview(ctx, method="moving_average")
    last3 = [p["value"] for p in body["history"][-3:]]
    assert {p["value"] for p in body["forecast"]} == {round(sum(last3) / 3, 2)}


def test_staffing_gap_and_capacity_formulas(ctx: Ctx, fp: FakePorts) -> None:
    head = _preview(ctx, method="holt", growth_pct=8)
    fte = _preview(ctx, target="fte", method="holt")
    plan = head["planning"]
    end = head["forecast"][-1]["value"]
    assert plan["forecast_headcount_end"] == pytest.approx(end, abs=0.01)
    assert plan["required_headcount"] == pytest.approx(end * 1.08, abs=0.02)
    assert plan["staffing_gap"] == pytest.approx(end * 0.08, abs=0.02)
    # capacity = FTE forecast * 160 * (1 - absenteeism)
    factor = 160 * (1 - plan["absenteeism_pct"] / 100)
    assert len(plan["capacity_hours"]) == 12
    for hours, f in zip(plan["capacity_hours"], fte["forecast"], strict=True):
        assert hours["hours"] == pytest.approx(f["value"] * factor, rel=2e-4)
    assert 0 < plan["absenteeism_pct"] < 15
    negative = _preview(ctx, growth_pct=-10)["planning"]
    assert negative["staffing_gap"] < 0 < negative["required_headcount"]


def test_personnel_cost_applies_the_raise_from_its_month_on(ctx: Ctx, fp: FakePorts) -> None:
    body = _preview(ctx, method="holt", raise_pct=10, raise_month=4)
    fte = _preview(ctx, target="fte", method="holt")
    cost = body["planning"]["personnel_cost"]
    per_fte = [c["value"] / f["value"] for c, f in zip(cost, fte["forecast"], strict=True)]
    # before month 4 the cost per FTE is the current one; from month 4 on it is 10 % higher
    assert per_fte[0] == pytest.approx(per_fte[2], rel=1e-3)
    assert per_fte[3] == pytest.approx(per_fte[2] * 1.10, rel=1e-3)
    assert per_fte[11] == pytest.approx(per_fte[2] * 1.10, rel=1e-3)
    # the current cost per FTE is Core HR's aggregate for the last finished month
    wf = fp.wf
    last = date(2026, 10, 1)
    monthly = sum(c.monthly_cost for c in wf.cost_cells if c.month == last)
    spells = wf.spells()
    fte_now = fte_metric(spells, month_end(last)).value
    assert per_fte[0] == pytest.approx(float(monthly) / fte_now, rel=1e-3)


def test_department_forecast_uses_only_that_department(ctx: Ctx, fp: FakePorts) -> None:
    body = _preview(ctx, department_id=1)
    assert body["department_id"] == 1
    for point in body["history"]:
        month = date(int(point["month"][:4]), int(point["month"][5:]), 1)
        hand = sum(
            1
            for p in fp.wf.people.values()
            if p.department_id == 1 and p.employed_on(month_end(month))
        )
        assert point["value"] == hand


# --- Edge cases -------------------------------------------------------------------------------


def _company_starting_in(fp: FakePorts, monkeypatch: pytest.MonkeyPatch, first: date) -> None:
    """Nobody is employed before ``first``: the company's history starts there."""
    real = fp.employment_history.spells

    def spells(*, start: date, end: date) -> list[Any]:
        return [replace(s, hire_date=max(s.hire_date, first)) for s in real(start=start, end=end)]

    monkeypatch.setattr(fp.employment_history, "spells", spells)


def test_short_history_returns_422(
    ctx: Ctx, fp: FakePorts, monkeypatch: pytest.MonkeyPatch
) -> None:
    _company_starting_in(fp, monkeypatch, date(2026, 1, 1))  # 10 finished months
    r = ctx.post(ctx.as_role("hr_specialist"), PREVIEW, {"target": "headcount"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_enough_history"


def test_twelve_months_of_history_is_enough(
    ctx: Ctx, fp: FakePorts, monkeypatch: pytest.MonkeyPatch
) -> None:
    _company_starting_in(fp, monkeypatch, date(2025, 11, 1))  # 12 finished months
    r = ctx.post(ctx.as_role("hr_specialist"), PREVIEW, {"target": "headcount"})
    assert r.status_code == 200, r.text
    assert len(r.json()["history"]) == 12
    _company_starting_in(fp, monkeypatch, date(2025, 12, 1))  # 11 months: one too few
    r = ctx.post(ctx.as_role("hr_specialist"), PREVIEW, {"target": "headcount"})
    assert r.status_code == 422


def test_small_department_forecast_is_refused(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    legal = ctx.post(hr, PREVIEW, {"target": "headcount", "department_id": 8})  # 4 people
    assert legal.status_code == 422 and legal.json()["error"]["code"] == "group_too_small"
    # People & Culture has 13 people but is hidden to protect Legal (complementary suppression)
    hidden = ctx.post(hr, PREVIEW, {"target": "fte", "department_id": 5})
    assert hidden.status_code == 422 and hidden.json()["error"]["code"] == "group_too_small"
    assert ctx.post(hr, PREVIEW, {"target": "fte", "department_id": 1}).status_code == 200
    assert ctx.post(hr, PREVIEW, {"target": "fte", "department_id": 99}).status_code == 404


def test_frozen_snapshot_values_are_used_for_frozen_months(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    assert ctx.post(hr, f"{API}/snapshots", {"month": "2026-10"}).status_code == 200
    with ctx.db() as db, db.begin():
        db.execute(
            update(PaMetricSnapshot)
            .where(
                PaMetricSnapshot.department_id.is_(None),
                PaMetricSnapshot.metric_key == "headcount",
            )
            .values(value=Decimal("999"))
        )
    live_calls = fp.employment_history.calls["spells"]
    body = _preview(ctx)
    assert body["history"][-1] == {"month": "2026-10", "value": 999.0, "filled": False}
    assert body["history"][-2]["value"] != 999  # other months are still live
    assert fp.employment_history.calls["spells"] == live_calls + 1


def test_missing_month_is_interpolated_and_flagged(ctx: Ctx, fp: FakePorts) -> None:
    """A frozen row with nobody in scope (n = 0) is a month without data."""
    month = date(2025, 6, 1)
    with ctx.db() as db, db.begin():
        db.add(
            PaMetricSnapshot(
                month=month,
                department_id=None,
                metric_key="headcount",
                value=Decimal("0"),
                n=0,
                suppressed=True,
                created_at=ctx.clock.now(),
                created_by_user_id=None,
            )
        )
    body = _preview(ctx)
    assert body["filled_months"] == ["2025-06"]
    flagged = [p for p in body["history"] if p["filled"]]
    assert [p["month"] for p in flagged] == ["2025-06"]
    before, after = (
        next(p for p in body["history"] if p["month"] == m)["value"] for m in ("2025-05", "2025-07")
    )
    assert flagged[0]["value"] == pytest.approx((before + after) / 2, abs=0.01)


def test_frozen_row_hidden_for_a_department_refuses_the_request(ctx: Ctx, fp: FakePorts) -> None:
    with ctx.db() as db, db.begin():
        db.add(
            PaMetricSnapshot(
                month=date(2026, 9, 1),
                department_id=1,
                metric_key="headcount",
                value=None,
                n=3,
                suppressed=True,
                created_at=ctx.clock.now(),
                created_by_user_id=None,
            )
        )
    r = ctx.post(ctx.as_role("hr_specialist"), PREVIEW, {"target": "headcount", "department_id": 1})
    assert r.status_code == 422 and r.json()["error"]["code"] == "group_too_small"


def test_reads_every_port_in_bulk(ctx: Ctx, fp: FakePorts) -> None:
    _preview(ctx)
    calls = fp.total_calls()
    for method in ("spells", "monthly_absence", "monthly_cost"):
        assert calls[method] == 1, (method, calls)


# --- Permissions and audit ----------------------------------------------------------------------


@pytest.mark.parametrize("role", ["employee", "manager", "system_admin", "auditor"])
def test_roles_without_read_all_cannot_use_forecasts(ctx: Ctx, fp: FakePorts, role: str) -> None:
    c = ctx.as_role(role)
    assert ctx.post(c, PREVIEW, {"target": "headcount"}).status_code == 403
    assert ctx.post(c, SAVE, {"target": "headcount", "name": "x"}).status_code == 403
    assert c.get(SAVE).status_code == 403
    assert c.get(f"{SAVE}/1").status_code == 403
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert len(denied) == 4  # every refusal is audited and survived the rollback
    assert denied[0].target == "permission:analytics:read:all"
    assert _events(ctx, "forecast.saved") == []


def test_cost_forecast_requires_cost_permission(
    ctx: Ctx, fp: FakePorts, no_cost_for_specialist: None
) -> None:
    hr = ctx.as_role("hr_specialist")
    r = ctx.post(hr, PREVIEW, {"target": "labour_cost"})
    assert r.status_code == 403
    (denied,) = [
        e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id("hr_specialist")
    ]
    assert denied.target == "analytics:forecast:labour_cost"
    assert denied.details == {"reason": "missing_cost_permission"}
    assert _events(ctx, "analytics.cost_viewed") == []
    # a headcount forecast still works, and the pay-based planning rows are left out, not zeroed
    ok = ctx.post(hr, PREVIEW, {"target": "headcount", "raise_pct": 5})
    assert ok.status_code == 200 and ok.json()["planning"]["personnel_cost"] is None
    assert ok.json()["planning"]["capacity_hours"]
    assert _events(ctx, "analytics.cost_viewed") == []
    # an HR admin still gets cost
    admin = ctx.post(ctx.as_role("hr_admin"), PREVIEW, {"target": "labour_cost"})
    assert admin.status_code == 200 and admin.json()["forecast"][0]["value"] > 0


def test_cost_view_is_audited_without_values(ctx: Ctx, fp: FakePorts) -> None:
    _preview(ctx, target="labour_cost", department_id=1)
    (event,) = _events(ctx, "analytics.cost_viewed")
    assert event.details == {"scope": "forecast", "target": "labour_cost", "department_id": 1}
    # a headcount forecast with the planning cost rows is a pay-based view too
    _preview(ctx, target="headcount")
    assert len(_events(ctx, "analytics.cost_viewed")) == 2


def test_saved_forecast_round_trips_and_is_audited(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    payload = {"target": "labour_cost", "horizon": 6, "method": "holt", "name": "Cost plan"}
    r = ctx.post(hr, SAVE, payload)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["name"] == "Cost plan" and saved["created_by_user_id"] == ctx.user_id("hr_admin")
    preview = ctx.post(hr, PREVIEW, {k: v for k, v in payload.items() if k != "name"}).json()
    for key in ("history", "forecast", "mape", "fit", "planning", "method", "horizon", "as_of"):
        assert saved[key] == preview[key], key

    one = hr.get(f"{SAVE}/{saved['id']}")
    assert one.status_code == 200 and one.json() == saved
    # the seed may add demo runs: look only at the run this test created
    mine = [i for i in hr.get(SAVE).json() if i["id"] == saved["id"]]
    assert len(mine) == 1
    assert mine[0]["target"] == "labour_cost" and mine[0]["mape"] == saved["mape"]

    (event,) = [e for e in _events(ctx, "forecast.saved") if e.details["id"] == saved["id"]]
    assert event.details == {"id": saved["id"], "target": "labour_cost", "method": "holt"}
    assert event.actor_user_id == ctx.user_id("hr_admin")
    with ctx.db() as db:
        row = db.execute(select(PaForecastRun).where(PaForecastRun.id == saved["id"])).scalar_one()
    assert row.data_label == "synthetic" and row.horizon == 6 and row.name == "Cost plan"
    assert len(row.points) == 36 + 6 and row.mape["holt"]["used"] == 6


def test_saved_forecasts_are_listed_newest_first(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    names = ("first", "second", "third")
    for horizon, name in enumerate(names, start=3):
        # a different horizon each time: the same forecast saved again is not a new run
        body = {"target": "fte", "name": name, "horizon": horizon}
        assert ctx.post(hr, SAVE, body).status_code == 201
        ctx.clock.advance(timedelta(seconds=5))
    # demo runs from the seed may sit in the list too: order is checked among this test's runs
    listed = [i["name"] for i in hr.get(SAVE).json() if i["name"] in names]
    assert listed == ["third", "second", "first"]
    assert len(hr.get(SAVE, params={"limit": 2}).json()) == 2
    assert hr.get(f"{SAVE}/9999").status_code == 404


def test_saved_cost_forecast_is_hidden_without_cost_permission(
    ctx: Ctx, fp: FakePorts, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = ctx.as_role("hr_admin")
    cost_id = ctx.post(admin, SAVE, {"target": "labour_cost", "name": "cost"}).json()["id"]
    head_id = ctx.post(admin, SAVE, {"target": "headcount", "name": "heads"}).json()["id"]
    perms = ROLE_PERMISSIONS[Role.HR_SPECIALIST] - {Permission.ANALYTICS_COST_READ}
    monkeypatch.setitem(ROLE_PERMISSIONS, Role.HR_SPECIALIST, frozenset(perms))
    hr = ctx.as_role("hr_specialist")
    listed = hr.get(SAVE).json()
    assert head_id in {i["id"] for i in listed} and cost_id not in {i["id"] for i in listed}
    assert all(i["target"] != "labour_cost" for i in listed)
    assert hr.get(f"{SAVE}/{cost_id}").status_code == 403
    assert _events(ctx, "access.denied")[-1].details == {"reason": "missing_cost_permission"}
    one = hr.get(f"{SAVE}/{head_id}").json()
    assert one["planning"]["personnel_cost"] is None  # stored cost rows are not leaked


# --- Validation -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"horizon": 0},
        {"horizon": 25},
        {"growth_pct": -50.5},
        {"growth_pct": 100.5},
        {"raise_pct": -1},
        {"raise_pct": 30.5},
        {"raise_month": 0},
        {"horizon": 3, "raise_month": 5},  # raise after the horizon
        {"target": "revenue"},
        {"method": "arima"},
        {"department_id": 0},
        {"unknown_field": 1},
    ],
)
def test_validation_returns_422(ctx: Ctx, fp: FakePorts, body: dict[str, Any]) -> None:
    r = ctx.post(ctx.as_role("hr_specialist"), PREVIEW, {"target": "headcount", **body})
    assert r.status_code == 422, r.text


def test_limits_are_inclusive(ctx: Ctx, fp: FakePorts) -> None:
    body = _preview(ctx, horizon=24, growth_pct=100, raise_pct=30, raise_month=24)
    assert len(body["forecast"]) == 24
    assert _preview(ctx, horizon=1, growth_pct=-50)["planning"]["staffing_gap"] < 0


def test_save_needs_a_name(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert ctx.post(hr, SAVE, {"target": "headcount", "name": ""}).status_code == 422
    assert ctx.post(hr, SAVE, {"target": "headcount", "name": "x" * 121}).status_code == 422
    assert ctx.post(hr, SAVE, {"target": "headcount"}).status_code == 422


def test_writes_need_a_csrf_token(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert hr.post(PREVIEW, json={"target": "headcount"}).status_code == 403
    assert hr.post(SAVE, json={"target": "headcount", "name": "x"}).status_code == 403


# --- Seed ---------------------------------------------------------------------------------------


def _planning_rows(ctx: Ctx) -> tuple[int, int]:
    with ctx.db() as db:
        return (
            len(list(db.execute(select(PaForecastRun.id)).scalars())),
            len(list(db.execute(select(PaScenario.id)).scalars())),
        )


def _clear_planning_rows(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.execute(delete(PaScenario))
        db.execute(delete(PaForecastRun))


def test_seed_creates_demo_records_once(ctx: Ctx, keep_seeded_analytics: None) -> None:
    """The app seed already ran with the real adapters: a second run adds nothing."""
    before = _planning_rows(ctx)
    assert before[0] >= 1 and before[1] >= 1  # the seed made demo records
    with ctx.db() as db, db.begin():
        assert seed_planning(db, random.Random(1), Ports(), today=TODAY) == 0
    assert _planning_rows(ctx) == before


def test_seed_does_nothing_while_an_adapter_is_a_stub(
    ctx: Ctx, fp: FakePorts, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stub(**_: Any) -> list[Any]:
        raise NotImplementedError

    monkeypatch.setattr(fp.employment_history, "spells", stub)
    _clear_planning_rows(ctx)
    with ctx.db() as db, db.begin():
        assert seed_planning(db, random.Random(1), fp.ports(Ports()), today=TODAY) == 0
    assert _planning_rows(ctx) == (0, 0)


def test_seed_writes_three_records_on_an_empty_database_and_not_twice(
    ctx: Ctx, fp: FakePorts
) -> None:
    _clear_planning_rows(ctx)
    with ctx.db() as db, db.begin():
        assert seed_planning(db, random.Random(1), fp.ports(Ports()), today=TODAY) == 3
    with ctx.db() as db, db.begin():
        assert seed_planning(db, random.Random(1), fp.ports(Ports()), today=TODAY) == 0
    assert _planning_rows(ctx) == (1, 2)
    hr = ctx.as_role("hr_admin")
    (run,) = hr.get(SAVE).json()
    assert run["target"] == "headcount" and run["method"] in ("moving_average", "holt")
    scenarios = hr.get(f"{API}/scenarios").json()
    assert len(scenarios) == 2
    assert all(s["as_of"] == "2026-11-24" and s["owner_name"] for s in scenarios)
