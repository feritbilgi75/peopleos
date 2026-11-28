"""Scenario API (FR-ANALYTICS-305, MODULE3_PLAN.md section 3.5) against the port fakes.

Hand checks read the synthetic company directly (``fp.wf``) and never the service output.
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.analytics.dashboard.metrics import turnover_rate
from app.modules.analytics.models import PaScenario
from app.platform.audit.models import AuditEventRow
from app.platform.identity.permissions import ROLE_PERMISSIONS, Permission, Role
from tests.analytics.fakes import TINY_DEPARTMENT, TODAY, FakePorts, SyntheticWorkforce
from tests.conftest import Ctx

API = "/api/v1/analytics/scenarios"
BIG = 1  # Engineering, 73 people today
ANNUAL = 600_000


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


def hire(dept: int = BIG, month: int = 1, count: int = 1, annual: float = ANNUAL) -> dict[str, Any]:
    return {
        "department_id": dept,
        "month": month,
        "count": count,
        "annual_cost_per_hire": annual,
    }


def simulate(ctx: Ctx, role: str = "hr_specialist", **levers: Any) -> dict[str, Any]:
    r = ctx.post(ctx.as_role(role), f"{API}/simulate", {"levers": levers})
    assert r.status_code == 200, r.text
    return r.json()


def _by_dept(result: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {d["department_id"]: d for d in result["departments"]}


def _series(result: dict[str, Any], key: str, run: str = "scenario") -> list[float]:
    return [p[key] for p in result[run]["series"]]


# --- Acceptance ---------------------------------------------------------------------------------


def test_empty_scenario_equals_baseline(ctx: Ctx, fp: FakePorts) -> None:
    result = simulate(ctx)
    assert result["scenario"] == result["baseline"]
    assert all(v == 0 for v in result["deltas"].values())
    assert result["events"] == [] and result["warnings"] == []
    assert result["first_month"] == "2026-12" and len(result["baseline"]["series"]) == 12
    assert result["start"]["headcount"] == sum(
        1 for p in fp.wf.people.values() if p.employed_on(TODAY)
    )
    assert result["assumptions"]


def test_one_hire_in_month_one_changes_year_end_headcount_by_exactly_one(
    ctx: Ctx, fp: FakePorts
) -> None:
    result = simulate(ctx, hiring=[hire(BIG, 1, 1, ANNUAL)])
    deltas = result["deltas"]
    assert deltas["headcount_end"] == 1.0 and deltas["fte_end"] == 1.0
    assert deltas["cost_month_12"] == ANNUAL / 12
    assert deltas["cost_12_months"] == ANNUAL
    first = (
        result["scenario"]["series"][0]["headcount"] - result["baseline"]["series"][0]["headcount"]
    )
    assert first == pytest.approx(1.0, abs=0.01)
    # capacity: 12 months * 160 hours * (1 - the department's absenteeism)
    absent = _by_dept(result)[BIG]["absenteeism_pct"]
    assert deltas["capacity_12_months"] == pytest.approx(12 * 160 * (1 - absent / 100), abs=0.5)
    (event,) = result["events"]
    assert event == {
        "month": "2026-12",
        "kind": "hiring",
        "department_id": BIG,
        "detail": {"count": 1, "monthly_cost_added": ANNUAL / 12},
    }


def test_raise_for_all_changes_month_12_cost_by_exactly_ten_percent(
    ctx: Ctx, fp: FakePorts
) -> None:
    result = simulate(ctx, compensation=[{"percent": 10, "scope": "all", "month": 1}])
    baseline = result["baseline"]["totals"]["cost_month_12"]
    assert result["deltas"]["cost_month_12"] == pytest.approx(0.10 * baseline, abs=0.02)
    assert result["deltas"]["headcount_end"] == 0


def test_raise_applies_from_its_month_only(ctx: Ctx, fp: FakePorts) -> None:
    result = simulate(ctx, compensation=[{"percent": 10, "scope": "all", "month": 7}])
    base, scen = _series(result, "cost", "baseline"), _series(result, "cost")
    assert scen[:6] == base[:6]
    for i in range(6, 12):
        assert scen[i] == pytest.approx(base[i] * 1.10, abs=0.02)
    assert result["events"][0]["month"] == "2027-06"


def test_raise_by_pay_grade_uses_grade_cost_sum_from_core_hr(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    cost_month = max(c.month for c in wf.cost_cells if c.month <= TODAY)
    spells = wf.spells()
    expected = 0.0
    for dept in {c.department_id for c in wf.cost_cells}:
        grade_cost = sum(
            float(c.monthly_cost)
            for c in wf.cost_cells
            if c.month == cost_month and c.department_id == dept and c.pay_grade == "G3"
        )
        rate = turnover_rate(
            [s for s in spells if s.department_id == dept], TODAY, voluntary_only=True
        ).value
        expected += grade_cost * (1 - (rate or 0.0) / 1200) ** 12
    assert expected > 0
    result = simulate(
        ctx, compensation=[{"percent": 5, "scope": "pay_grade", "scope_value": "G3", "month": 1}]
    )
    assert result["deltas"]["cost_month_12"] == pytest.approx(0.05 * expected, rel=1e-4)
    everyone = simulate(ctx, compensation=[{"percent": 5, "scope": "all", "month": 1}])
    assert 0 < result["deltas"]["cost_month_12"] < everyone["deltas"]["cost_month_12"]


def test_raise_for_one_department_leaves_the_others_alone(ctx: Ctx, fp: FakePorts) -> None:
    result = simulate(
        ctx, compensation=[{"percent": 10, "scope": "department", "scope_value": "2", "month": 1}]
    )
    depts = _by_dept(result)
    assert depts[2]["scenario_end_cost"] == pytest.approx(
        depts[2]["baseline_end_cost"] * 1.10, abs=0.02
    )
    assert depts[1]["scenario_end_cost"] == depts[1]["baseline_end_cost"]
    assert result["deltas"]["cost_month_12"] == pytest.approx(
        0.10 * depts[2]["baseline_end_cost"], abs=0.05
    )


def test_restructuring_moves_people_and_cost(ctx: Ctx, fp: FakePorts) -> None:
    result = simulate(
        ctx,
        restructuring=[
            {"from_department_id": 6, "to_department_id": 7, "positions_removed": 0, "month": 3}
        ],
    )
    depts = _by_dept(result)
    src, dst = depts[6], depts[7]
    assert src["scenario_end_headcount"] == 0 and src["scenario_end_cost"] == 0
    # until the move nothing differs, and the move itself changes no company total
    for key in ("headcount", "fte", "cost"):
        assert _series(result, key)[:3] == pytest.approx(_series(result, key, "baseline")[:3])
    # the people who moved keep leaving at the rate of their new department
    r_src, r_dst = (1 - d["turnover_pct"] / 1200 for d in (src, dst))
    moved = src["start_headcount"] * r_src**3 * r_dst**9
    assert dst["scenario_end_headcount"] == pytest.approx(
        dst["baseline_end_headcount"] + moved, abs=0.05
    )
    moved_cost = src["start_monthly_cost"] * r_src**3 * r_dst**9
    assert dst["scenario_end_cost"] == pytest.approx(
        dst["baseline_end_cost"] + moved_cost, rel=1e-4
    )
    (event,) = result["events"]
    assert event["kind"] == "restructuring" and event["detail"]["to_department_id"] == 7


def test_removed_positions_leave_at_mean_cost_and_severance_is_one_off(
    ctx: Ctx, fp: FakePorts
) -> None:
    levers = {
        "from_department_id": 7,
        "to_department_id": None,
        "positions_removed": 4,
        "month": 12,
    }
    plain = simulate(ctx, restructuring=[{**levers, "severance_months": 0}])
    paid = simulate(ctx, restructuring=[{**levers, "severance_months": 3}])
    dept = _by_dept(plain)[7]
    mean_cost = dept["start_monthly_cost"] / dept["start_headcount"]
    assert plain["deltas"]["headcount_end"] == pytest.approx(-4, abs=1e-9)
    assert plain["deltas"]["cost_month_12"] == pytest.approx(-4 * mean_cost, abs=0.05)
    # severance: 4 people * 3 months * mean cost per head, once, in month 12 only
    one_off = 4 * 3 * mean_cost
    assert paid["deltas"]["one_off_total"] == pytest.approx(one_off, abs=0.05)
    assert paid["events"][0]["detail"]["severance_cost"] == pytest.approx(one_off, abs=0.05)
    assert _series(paid, "cost")[:11] == _series(plain, "cost")[:11]
    assert _series(paid, "one_off_cost")[:11] == [0.0] * 11
    assert paid["deltas"]["cost_month_12"] == plain["deltas"]["cost_month_12"]  # month 12 base cost
    assert paid["deltas"]["cost_12_months"] - plain["deltas"]["cost_12_months"] == pytest.approx(
        one_off, abs=0.05
    )


def test_small_departments_are_hidden_in_the_result_but_not_in_company_totals(
    ctx: Ctx, fp: FakePorts
) -> None:
    result = simulate(ctx, hiring=[hire(BIG)])
    depts = _by_dept(result)
    legal = depts[TINY_DEPARTMENT]  # 4 people
    assert legal["suppressed"] is True
    assert all(
        v is None for k, v in legal.items() if k not in ("department_id", "name", "suppressed")
    )
    assert depts[5]["suppressed"] is True  # the next smallest, hidden so Legal cannot be subtracted
    visible = [d for d in depts.values() if not d["suppressed"]]
    assert visible and all(d["start_headcount"] >= 5 for d in visible)
    hidden_people = result["start"]["headcount"] - sum(d["start_headcount"] for d in visible)
    assert hidden_people >= 5  # what is left after subtracting the visible cells is not one group
    assert result["start"]["headcount"] == sum(
        1 for p in fp.wf.people.values() if p.employed_on(TODAY)
    )


# --- Validation ---------------------------------------------------------------------------------


def test_removing_more_than_headcount_is_422(ctx: Ctx, fp: FakePorts) -> None:
    heads = sum(1 for p in fp.wf.people.values() if p.department_id == 7 and p.employed_on(TODAY))
    hr = ctx.as_role("hr_specialist")
    body = lambda n: {  # noqa: E731
        "levers": {
            "restructuring": [
                {"from_department_id": 7, "positions_removed": n, "month": 1, "severance_months": 0}
            ]
        }
    }
    r = ctx.post(hr, f"{API}/simulate", body(heads + 1))
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_scenario"
    assert "more positions removed" in r.json()["error"]["message"]
    assert ctx.post(hr, f"{API}/simulate", body(heads)).status_code == 200


def test_small_department_cannot_be_a_lever_target(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    for levers in (
        {"hiring": [hire(TINY_DEPARTMENT)]},
        {"restructuring": [{"from_department_id": TINY_DEPARTMENT, "month": 1}]},
        {
            "restructuring": [
                {"from_department_id": 2, "to_department_id": TINY_DEPARTMENT, "month": 1}
            ]
        },
        {
            "compensation": [
                {
                    "percent": 3,
                    "scope": "department",
                    "scope_value": str(TINY_DEPARTMENT),
                    "month": 1,
                }
            ]
        },
    ):
        r = ctx.post(hr, f"{API}/simulate", {"levers": levers})
        assert r.status_code == 422, levers
        assert "fewer than 5 people" in r.json()["error"]["message"]
    # a department that is only hidden for complementary reasons is still a valid target
    assert ctx.post(hr, f"{API}/simulate", {"levers": {"hiring": [hire(5)]}}).status_code == 200


@pytest.mark.parametrize(
    "levers",
    [
        {"hiring": [hire(99)]},  # unknown department
        {"hiring": [hire(month=0)]},
        {"hiring": [hire(month=13)]},
        {"hiring": [hire(count=0)]},
        {"hiring": [hire(count=501)]},
        {"hiring": [hire(annual=0)]},
        {"hiring": [hire(annual=-5)]},
        {"hiring": [hire() for _ in range(51)]},  # more than 50 rows
        {"restructuring": [{"from_department_id": 2, "to_department_id": 2, "month": 1}]},
        {"restructuring": [{"from_department_id": 2, "month": 1, "severance_months": 13}]},
        {"restructuring": [{"from_department_id": 2, "month": 1, "positions_removed": -1}]},
        {"restructuring": [{"from_department_id": 99, "month": 1}]},
        {"compensation": [{"percent": 31, "scope": "all", "month": 1}]},
        {"compensation": [{"percent": -1, "scope": "all", "month": 1}]},
        {"compensation": [{"percent": 5, "scope": "all", "scope_value": "G1", "month": 1}]},
        {"compensation": [{"percent": 5, "scope": "pay_grade", "month": 1}]},
        {"compensation": [{"percent": 5, "scope": "pay_grade", "scope_value": "G99", "month": 1}]},
        {"compensation": [{"percent": 5, "scope": "department", "scope_value": "abc", "month": 1}]},
        {"compensation": [{"percent": 5, "scope": "region", "scope_value": "x", "month": 1}]},
        {"bonus": []},
    ],
)
def test_validation_returns_422(ctx: Ctx, fp: FakePorts, levers: dict[str, Any]) -> None:
    r = ctx.post(ctx.as_role("hr_specialist"), f"{API}/simulate", {"levers": levers})
    assert r.status_code == 422, r.text


def test_limits_are_inclusive(ctx: Ctx, fp: FakePorts) -> None:
    result = simulate(
        ctx,
        hiring=[hire(count=500, month=12) for _ in range(50)],
        restructuring=[
            {"from_department_id": 7, "to_department_id": 6, "month": 12, "severance_months": 12}
        ],
        compensation=[{"percent": 30, "scope": "pay_grade", "scope_value": "G1", "month": 12}],
    )
    assert result["deltas"]["headcount_end"] > 25_000 - 100


# --- Permissions and audit ----------------------------------------------------------------------


@pytest.mark.parametrize("role", ["employee", "manager", "system_admin", "auditor"])
def test_roles_without_planning_rights_are_refused_and_audited(
    ctx: Ctx, fp: FakePorts, role: str
) -> None:
    c = ctx.as_role(role)
    body = {"levers": {}}
    named = {"name": "x", "levers": {}}
    statuses = [
        ctx.post(c, f"{API}/simulate", body).status_code,
        ctx.post(c, API, named).status_code,
        c.get(API).status_code,
        c.get(f"{API}/1").status_code,
        ctx.put(c, f"{API}/1", named).status_code,
        c.delete(f"{API}/1", headers=ctx.csrf(c)).status_code,
        c.get(f"{API}/compare", params={"ids": "1,2"}).status_code,
    ]
    assert statuses == [403] * 7
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert len(denied) == 7
    assert _events(ctx, "scenario.saved") == []


def test_scenarios_need_cost_permission(
    ctx: Ctx, fp: FakePorts, no_cost_for_specialist: None
) -> None:
    admin = ctx.as_role("hr_admin")
    saved = ctx.post(admin, API, {"name": "plan", "levers": {"hiring": [hire()]}}).json()
    hr = ctx.as_role("hr_specialist")
    assert ctx.post(hr, f"{API}/simulate", {"levers": {}}).status_code == 403
    assert ctx.post(hr, API, {"name": "x", "levers": {}}).status_code == 403
    assert hr.get(API).status_code == 403
    assert hr.get(f"{API}/{saved['id']}").status_code == 403
    assert (
        hr.get(f"{API}/compare", params={"ids": f"{saved['id']},{saved['id'] + 1}"}).status_code
        == 403
    )
    denied = [
        e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id("hr_specialist")
    ]
    assert [e.target for e in denied] == ["permission:analytics:cost:read"] * 5


# --- Saved scenarios ----------------------------------------------------------------------------


def test_saved_scenario_round_trips(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    levers = {
        "hiring": [hire(BIG, 2, 3)],
        "compensation": [{"percent": 4, "scope": "all", "month": 6}],
    }
    r = ctx.post(hr, API, {"name": "Grow and raise", "levers": levers})
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["as_of"] == "2026-11-24" and saved["owner_user_id"] == ctx.user_id("hr_specialist")
    assert saved["can_edit"] is True and saved["owner_name"]
    assert saved["levers"]["hiring"] == [hire(BIG, 2, 3)]
    assert saved["levers"]["restructuring"] == []
    assert saved["result"] == simulate(ctx, **levers)  # same engine, same numbers

    one = hr.get(f"{API}/{saved['id']}").json()
    assert one == saved
    # the seed adds demo scenarios: look only at the one this test created
    (item,) = [i for i in hr.get(API).json() if i["id"] == saved["id"]]
    assert item["id"] == saved["id"] and item["lever_kinds"] == ["hiring", "compensation"]
    assert item["headcount_delta"] == saved["result"]["deltas"]["headcount_end"]
    assert item["cost_delta"] == saved["result"]["deltas"]["cost_12_months"]
    assert hr.get(f"{API}/9999").status_code == 404
    with ctx.db() as db:
        row = db.execute(select(PaScenario).where(PaScenario.id == saved["id"])).scalar_one()
        assert row.as_of == TODAY


def test_only_owner_or_hr_admin_can_edit(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    created = ctx.post(admin, API, {"name": "Admin plan", "levers": {"hiring": [hire()]}}).json()
    sid = created["id"]
    hr = ctx.as_role("hr_specialist")
    body = {"name": "Hijacked", "levers": {}}
    assert ctx.put(hr, f"{API}/{sid}", body).status_code == 403
    assert hr.delete(f"{API}/{sid}", headers=ctx.csrf(hr)).status_code == 403
    denied = [
        e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id("hr_specialist")
    ]
    assert [(e.target, e.details) for e in denied] == [
        (f"analytics:scenario:{sid}", {"reason": "not_owner"})
    ] * 2
    assert hr.get(f"{API}/{sid}").json()["name"] == "Admin plan"  # unchanged, but readable
    assert hr.get(f"{API}/{sid}").json()["can_edit"] is False

    mine = ctx.post(hr, API, {"name": "Mine", "levers": {}}).json()["id"]
    assert ctx.put(hr, f"{API}/{mine}", {"name": "Mine v2", "levers": {}}).status_code == 200
    # the HR admin may change and delete the specialist's scenario
    assert ctx.put(admin, f"{API}/{mine}", {"name": "Admin edit", "levers": {}}).status_code == 200
    assert admin.get(f"{API}/{mine}").json()["can_edit"] is True
    assert admin.delete(f"{API}/{mine}", headers=ctx.csrf(admin)).status_code == 204
    assert admin.get(f"{API}/{mine}").status_code == 404
    assert [e.details["id"] for e in _events(ctx, "scenario.deleted")] == [mine]
    assert len(_events(ctx, "scenario.updated")) == 2


def test_update_reruns_on_current_data(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    sid = ctx.post(hr, API, {"name": "Plan", "levers": {"hiring": [hire()]}}).json()["id"]
    before = hr.get(f"{API}/{sid}").json()
    other = FakePorts(SyntheticWorkforce(seed=77))
    container = ctx.client.app.state.container
    container.ports = other.ports(fp.ports())  # the company changed since the save
    r = ctx.put(hr, f"{API}/{sid}", {"name": "Plan v2", "levers": {"hiring": [hire(BIG, 3, 2)]}})
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["name"] == "Plan v2" and after["levers"]["hiring"] == [hire(BIG, 3, 2)]
    assert after["result"]["start"] != before["result"]["start"]
    assert after["result"]["deltas"]["headcount_end"] == 2.0
    assert (
        after["created_at"] == before["created_at"] and after["updated_at"] >= before["updated_at"]
    )
    (event,) = _events(ctx, "scenario.updated")
    assert event.details == {"id": sid, "levers": ["hiring"]}
    assert ctx.put(hr, f"{API}/9999", {"name": "x", "levers": {}}).status_code == 404


def test_scenario_audit_payload_has_no_money_values(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    levers = {
        "hiring": [hire(BIG, 1, 7, 123_456)],
        "compensation": [{"percent": 7, "scope": "all", "month": 2}],
    }
    sid = ctx.post(hr, API, {"name": "Money plan", "levers": levers}).json()["id"]
    ctx.put(hr, f"{API}/{sid}", {"name": "Money plan", "levers": levers})
    hr.delete(f"{API}/{sid}", headers=ctx.csrf(hr))
    kinds = ["hiring", "compensation"]
    rows = [
        _events(ctx, "scenario.saved"),
        _events(ctx, "scenario.updated"),
        _events(ctx, "scenario.deleted"),
    ]
    assert [r[0].details for r in rows] == [
        {"id": sid, "levers": kinds},
        {"id": sid, "levers": kinds},
        {"id": sid},
    ]
    for (event,) in rows:
        text = f"{event.details}{event.target}"
        assert "123456" not in text and "Money plan" not in text


def test_saving_does_not_need_the_scenario_to_be_unique(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    ids = {ctx.post(hr, API, {"name": "Same", "levers": {}}).json()["id"] for _ in range(2)}
    assert len(ids) == 2  # no hidden de-duplication: the plan sets no idempotency rule here


def test_name_is_required(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert ctx.post(hr, API, {"name": "", "levers": {}}).status_code == 422
    assert ctx.post(hr, API, {"name": "x" * 121, "levers": {}}).status_code == 422
    assert ctx.post(hr, API, {"levers": {}}).status_code == 422
    assert ctx.post(hr, API, {"name": "ok"}).status_code == 422


def test_writes_need_a_csrf_token(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert hr.post(f"{API}/simulate", json={"levers": {}}).status_code == 403
    assert hr.post(API, json={"name": "x", "levers": {}}).status_code == 403
    assert hr.put(f"{API}/1", json={"name": "x", "levers": {}}).status_code == 403
    assert hr.delete(f"{API}/1").status_code == 403


# --- Comparison ---------------------------------------------------------------------------------


def _save(ctx: Ctx, client: Any, name: str, **levers: Any) -> int:
    r = ctx.post(client, API, {"name": name, "levers": levers})
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_two_saved_scenarios_compare_side_by_side_with_the_same_as_of(
    ctx: Ctx, fp: FakePorts
) -> None:
    hr = ctx.as_role("hr_specialist")
    a = _save(ctx, hr, "Hire", hiring=[hire(BIG, 1, 5)])
    b = _save(ctx, hr, "Raise", compensation=[{"percent": 10, "scope": "all", "month": 1}])
    r = hr.get(f"{API}/compare", params={"ids": f"{b},{a}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["same_as_of"] is True
    assert [c["id"] for c in body["columns"]] == [b, a]  # the order the caller asked for
    assert {c["as_of"] for c in body["columns"]} == {"2026-11-24"}
    for column in body["columns"]:
        stored = hr.get(f"{API}/{column['id']}").json()["result"]
        assert column["headcount_delta"] == stored["deltas"]["headcount_end"]
        assert column["cost_delta"] == stored["deltas"]["cost_12_months"]
        assert column["capacity_delta"] == stored["deltas"]["capacity_12_months"]
        assert column["series"] == stored["scenario"]["series"] and len(column["series"]) == 12
    by_id = {c["id"]: c for c in body["columns"]}
    assert by_id[a]["headcount_delta"] == 5.0 and by_id[b]["headcount_delta"] == 0.0
    assert by_id[b]["cost_delta"] > 0 and by_id[a]["cost_delta"] == 5 * ANNUAL
    # two scenarios saved on different days do not claim the same data date
    with ctx.db() as db, db.begin():
        db.execute(update(PaScenario).where(PaScenario.id == a).values(as_of=date(2026, 10, 1)))
    assert hr.get(f"{API}/compare", params={"ids": f"{a},{b}"}).json()["same_as_of"] is False


def test_compare_needs_two_to_four_ids(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    ids = [_save(ctx, hr, f"S{i}") for i in range(5)]

    def compare(*picked: Any) -> Any:
        return hr.get(f"{API}/compare", params={"ids": ",".join(str(i) for i in picked)})

    assert compare(ids[0]).status_code == 422
    assert compare(*ids[:2]).status_code == 200
    assert compare(*ids[:3]).status_code == 200
    assert compare(*ids[:4]).status_code == 200
    assert compare(*ids[:5]).status_code == 422
    assert compare(ids[0], ids[0]).status_code == 422  # the same scenario twice
    assert compare(ids[0], 9999).status_code == 404
    assert hr.get(f"{API}/compare", params={"ids": "a,b"}).status_code == 422
    assert hr.get(f"{API}/compare").status_code == 422
    assert compare(*ids[:5]).json()["error"]["code"] == "invalid_comparison"


# --- Bulk reads ---------------------------------------------------------------------------------


def test_simulation_reads_every_port_in_bulk(ctx: Ctx, fp: FakePorts) -> None:
    simulate(ctx, hiring=[hire()])
    calls = fp.total_calls()
    for method in ("spells", "monthly_absence", "monthly_cost", "departments"):
        assert calls[method] == 1, (method, calls)
