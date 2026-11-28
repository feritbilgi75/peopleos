"""Dashboard API (FR-ANALYTICS-301, MODULE3_PLAN.md section 3.1) against the port fakes.

The container's Module 3 ports are swapped for the in-memory fakes in
``tests/analytics/fakes.py``, so the tests run on a known workforce. Logins and audit rows
use the normal seeded database.
"""

from __future__ import annotations

import functools
import statistics
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.analytics.dashboard.seed import seed_dashboard
from app.modules.analytics.domain import add_months, month_end
from app.modules.analytics.models import PaMetricSnapshot
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from tests.analytics.fakes import TINY_DEPARTMENT, TODAY, FakePorts, SyntheticWorkforce
from tests.conftest import EMAILS, Ctx

API = "/api/v1/analytics"
K = 5
COST_KEYS = {"labour_cost_month", "labour_cost_per_fte"}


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


def _as_manager_of(ctx: Ctx, fake_employee_id: int) -> Any:
    """Point the demo manager account at a manager in the synthetic company."""
    with ctx.db() as db, db.begin():
        db.execute(
            update(UserAccount)
            .where(UserAccount.email == EMAILS["manager"])
            .values(employee_id=fake_employee_id)
        )
    return ctx.as_role("manager")


def _by_key(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["key"]: i for i in body["indicators"]}


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == event_type)
            ).scalars()
        )


def _hand_headcount(wf: SyntheticWorkforce, d: date, people: frozenset[int] | None = None) -> int:
    return sum(
        1 for p in wf.people.values() if p.employed_on(d) and (people is None or p.id in people)
    )


# --- Acceptance ---------------------------------------------------------------------------


def test_headcount_equals_count_of_active_rows(ctx: Ctx, fp: FakePorts) -> None:
    r = ctx.as_role("hr_specialist").get(f"{API}/indicators")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["month"] == "2026-11" and body["scope"] == {
        "kind": "company",
        "department_id": None,
    }
    hc = _by_key(body)["headcount"]
    assert hc["value"] == _hand_headcount(fp.wf, TODAY) == 243
    assert hc["n"] == 243 and hc["suppressed"] is False


def test_turnover_equals_hand_count_from_synthetic_leavers(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    month = date(2026, 11, 1)
    ends = [month_end(add_months(month, -i)) for i in range(12, 0, -1)] + [TODAY]
    average = statistics.fmean(_hand_headcount(wf, d) for d in ends)
    left = wf.leavers_between(date(2025, 12, 1), TODAY)
    voluntary = wf.leavers_between(date(2025, 12, 1), TODAY, voluntary_only=True)
    assert left and all(p.termination_type in ("voluntary", "involuntary") for p in left)

    body = ctx.as_role("hr_specialist").get(f"{API}/indicators").json()
    ind = _by_key(body)
    assert ind["turnover_rate"]["value"] == round(len(left) / average * 100, 2)
    assert ind["voluntary_turnover_rate"]["value"] == round(len(voluntary) / average * 100, 2)


def test_every_indicator_has_trend_and_previous_year(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    ind = _by_key(hr.get(f"{API}/indicators").json())
    assert set(ind) == {
        "headcount",
        "fte",
        "turnover_rate",
        "voluntary_turnover_rate",
        "absenteeism_rate",
        "time_to_fill_days",
        "offer_acceptance_rate",
        "requisitions_open",
        "labour_cost_month",
        "labour_cost_per_fte",
        "goal_attainment_rate",
        "average_rating",
    }
    hc = ind["headcount"]
    assert hc["trend"][0]["month"] == "2025-12" and len(hc["trend"]) == 12
    assert hc["trend"][-1]["value"] == hc["value"]
    assert hc["previous_year"]["month"] == "2025-11"
    assert hc["change"] == round(hc["value"] - hc["previous_year"]["value"], 2)
    assert ind["goal_attainment_rate"]["proxy"] is True and ind["goal_attainment_rate"]["formula"]
    long = hr.get(f"{API}/indicators", params={"trend_months": 24}).json()
    assert len(long["indicators"][0]["trend"]) == 24


def test_reads_every_port_in_bulk(ctx: Ctx, fp: FakePorts) -> None:
    assert ctx.as_role("hr_specialist").get(f"{API}/indicators").status_code == 200
    calls = fp.total_calls()
    for method in ("spells", "monthly_absence", "monthly_cost", "requisitions", "goal_outcomes"):
        assert calls[method] == 1, (method, calls)
    assert calls["ratings"] <= 3  # one per needed review cycle, never per employee


# --- Scope and permissions ------------------------------------------------------------------


@pytest.mark.parametrize("role", ["employee", "system_admin", "auditor"])
def test_employee_cannot_read_indicators(ctx: Ctx, fp: FakePorts, role: str) -> None:
    c = ctx.as_role(role)
    assert c.get(f"{API}/indicators").status_code == 403
    assert c.get(f"{API}/indicators/headcount/breakdown").status_code == 403
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert len(denied) == 2
    assert denied[0].target == "permission:analytics:read:team|analytics:read:all"


def test_manager_sees_only_own_reporting_tree(ctx: Ctx, fp: FakePorts) -> None:
    lead = fp.wf.leads[1][0]  # an Engineering team lead
    tree = fp.wf.tree_of(lead)
    manager = _as_manager_of(ctx, lead)
    body = manager.get(f"{API}/indicators").json()
    assert body["scope"] == {"kind": "team", "department_id": None}
    hc = _by_key(body)["headcount"]
    expected = _hand_headcount(fp.wf, TODAY, tree)
    assert expected >= K and hc["value"] == expected
    assert expected < _hand_headcount(fp.wf, TODAY, None)


def test_manager_asking_for_other_department_gets_403_and_audit(ctx: Ctx, fp: FakePorts) -> None:
    manager = _as_manager_of(ctx, fp.wf.leads[1][0])
    r = manager.get(f"{API}/indicators", params={"department_id": 2})
    assert r.status_code == 403
    denied = _events(ctx, "access.denied")
    assert len(denied) == 1  # committed before the 403, so it survived the rollback
    assert denied[0].target == "analytics:indicators"
    assert denied[0].details == {"reason": "department_outside_team_scope"}
    assert denied[0].actor_user_id == ctx.user_id("manager")


def test_manager_with_three_reports_sees_only_suppressed_cells(ctx: Ctx, fp: FakePorts) -> None:
    head = fp.wf.heads[TINY_DEPARTMENT]
    assert len(fp.wf.tree_of(head)) == 3
    body = _as_manager_of(ctx, head).get(f"{API}/indicators").json()
    assert body["indicators"]
    for ind in body["indicators"]:
        assert ind["suppressed"] is True and ind["value"] is None and ind["n"] is None
        assert ind["change"] is None and ind["previous_year"]["value"] is None
        assert all(p["suppressed"] and p["value"] is None for p in ind["trend"])


def test_cost_indicators_hidden_without_cost_permission(ctx: Ctx, fp: FakePorts) -> None:
    manager = _as_manager_of(ctx, fp.wf.leads[1][0])
    keys = set(_by_key(manager.get(f"{API}/indicators").json()))
    assert keys and not keys & COST_KEYS
    r = manager.get(f"{API}/indicators/labour_cost_month/breakdown")
    assert r.status_code == 403
    assert _events(ctx, "access.denied")[-1].details == {"reason": "missing_cost_permission"}
    assert _events(ctx, "analytics.cost_viewed") == []

    hr_keys = set(_by_key(ctx.as_role("hr_specialist").get(f"{API}/indicators").json()))
    assert hr_keys >= COST_KEYS


def test_cost_view_is_audited_without_values(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    body = hr.get(f"{API}/indicators", params={"department_id": 1, "month": "2026-10"}).json()
    cost = _by_key(body)["labour_cost_month"]["value"]
    assert cost is not None and cost > 0
    (event,) = _events(ctx, "analytics.cost_viewed")
    assert event.actor_user_id == ctx.user_id("hr_admin")
    assert event.details == {"scope": "department", "department_id": 1, "month": "2026-10"}


def test_labour_cost_is_the_core_hr_aggregate(ctx: Ctx, fp: FakePorts) -> None:
    month = date(2026, 10, 1)
    expected = sum(c.monthly_cost for c in fp.wf.cost_cells if c.month == month)
    body = ctx.as_role("hr_specialist").get(f"{API}/indicators", params={"month": "2026-10"}).json()
    assert _by_key(body)["labour_cost_month"]["value"] == round(float(expected), 2)


# --- Validation -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"month": "2026-12"}, 422),  # future
        ({"month": "2024-10"}, 422),  # before the first data month
        ({"month": "2026-13"}, 422),
        ({"month": "Nov"}, 422),
        ({"month": "2024-11"}, 200),
        ({"department_id": 99}, 404),
        ({"trend_months": 25}, 422),
    ],
)
def test_validation(ctx: Ctx, fp: FakePorts, params: dict[str, Any], status: int) -> None:
    assert (
        ctx.as_role("hr_specialist").get(f"{API}/indicators", params=params).status_code == status
    )


def test_unknown_indicator_is_404(ctx: Ctx, fp: FakePorts) -> None:
    r = ctx.as_role("hr_specialist").get(f"{API}/indicators/revenue_per_employee/breakdown")
    assert r.status_code == 404


# --- Small groups and differencing ------------------------------------------------------------


def test_breakdown_applies_complementary_suppression(ctx: Ctx, fp: FakePorts) -> None:
    r = ctx.as_role("hr_specialist").get(f"{API}/indicators/headcount/breakdown")
    assert r.status_code == 200, r.text
    body = r.json()
    cells = {c["department_id"]: c for c in body["cells"]}
    assert body["total"]["value"] == 243 and body["total"]["suppressed"] is False
    assert cells[TINY_DEPARTMENT]["suppressed"] is True  # 4 people
    assert cells[TINY_DEPARTMENT]["value"] is None and cells[TINY_DEPARTMENT]["n"] is None
    assert cells[5]["suppressed"] is True  # People & Culture: 13, the next smallest
    visible = sum(c["value"] for c in body["cells"] if not c["suppressed"])
    assert body["total"]["value"] - visible >= K


def test_difference_attack_across_department_requests_reveals_no_small_group(
    ctx: Ctx, fp: FakePorts
) -> None:
    """HR asks for the company, then for each department on its own, and subtracts."""
    hr = ctx.as_role("hr_specialist")
    company = _by_key(hr.get(f"{API}/indicators").json())
    seen: dict[str, float] = {}
    for dept in range(1, 9):
        ind = _by_key(hr.get(f"{API}/indicators", params={"department_id": dept}).json())
        for key in ("headcount", "fte", "labour_cost_month"):
            if not ind[key]["suppressed"]:
                seen[key] = seen.get(key, 0) + ind[key]["value"]
    rest_people = company["headcount"]["value"] - seen["headcount"]
    assert rest_people >= K  # not 4 (Legal alone)
    single = _by_key(hr.get(f"{API}/indicators", params={"department_id": 5}).json())
    assert single["headcount"]["suppressed"] is True  # same answer as in the breakdown


def test_manager_breakdown_stays_inside_the_tree(ctx: Ctx, fp: FakePorts) -> None:
    lead = fp.wf.leads[1][0]
    body = _as_manager_of(ctx, lead).get(f"{API}/indicators/headcount/breakdown").json()
    assert body["total"]["label"] == "Your reporting tree"
    assert body["total"]["value"] == _hand_headcount(fp.wf, TODAY, fp.wf.tree_of(lead))
    assert {c["department_id"] for c in body["cells"]} == {1}


# --- Snapshots --------------------------------------------------------------------------------


def _snapshot_count(ctx: Ctx) -> int:
    with ctx.db() as db:
        return len(list(db.execute(select(PaMetricSnapshot.id)).scalars()))


def test_snapshot_is_idempotent_per_month(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    first = ctx.post(hr, f"{API}/snapshots", {"month": "2026-10"})
    assert first.status_code == 200, first.text
    assert first.json() == {"month": "2026-10", "rows": 12 * 9, "created": True}
    again = ctx.post(hr, f"{API}/snapshots", {"month": "2026-10"})
    assert again.json() == {"month": "2026-10", "rows": 108, "created": False}
    assert _snapshot_count(ctx) == 108
    (event,) = _events(ctx, "analytics.snapshot_created")
    assert event.details == {"month": "2026-10", "rows": 108}
    with ctx.db() as db:
        legal = db.execute(
            select(PaMetricSnapshot).where(
                PaMetricSnapshot.department_id == TINY_DEPARTMENT,
                PaMetricSnapshot.metric_key == "headcount",
            )
        ).scalar_one()
    assert legal.suppressed is True and legal.value is None


def test_snapshot_needs_plan_permission_and_a_finished_month(ctx: Ctx, fp: FakePorts) -> None:
    manager = ctx.as_role("manager")
    assert ctx.post(manager, f"{API}/snapshots", {"month": "2026-10"}).status_code == 403
    hr = ctx.as_role("hr_specialist")
    assert ctx.post(hr, f"{API}/snapshots", {"month": "2026-11"}).status_code == 422
    assert ctx.post(hr, f"{API}/snapshots", {"month": "10/2026"}).status_code == 422
    assert _snapshot_count(ctx) == 0


def test_seed_freezes_twelve_months_once_and_skips_stub_adapters(
    ctx: Ctx, fp: FakePorts, monkeypatch: pytest.MonkeyPatch
) -> None:
    import random

    from app.container import Ports

    # The real Module 1 and 2 adapters exist now, so "a stub adapter" is simulated: one
    # source raises NotImplementedError, as the old stubs did, and the seed writes nothing.
    stubbed = FakePorts(workforce())

    def stub(**_: Any) -> list[Any]:
        raise NotImplementedError

    monkeypatch.setattr(stubbed.employment_history, "spells", stub)
    with ctx.db() as db, db.begin():
        assert seed_dashboard(db, random.Random(1), stubbed.ports(Ports()), today=TODAY) == 0
        assert seed_dashboard(db, random.Random(1), fp.ports(Ports()), today=TODAY) == 12 * 108
    with ctx.db() as db, db.begin():
        assert seed_dashboard(db, random.Random(1), fp.ports(Ports()), today=TODAY) == 0
