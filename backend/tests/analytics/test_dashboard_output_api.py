"""Output per FTE (PDF 3.2.1): HR enters work output, the dashboard divides it by the FTE.

Pure formula checks use hand-made spells with exact answers. The API tests run on the
synthetic workforce of ``fakes.py`` (as ``test_dashboard_api.py``) and compare against FTE
sums computed here from the fake people, so a rounding or scoping mistake shows up.

``tests/analytics/conftest.py`` empties every ``pa_`` table first, so each test starts with
no output entered. The seed test asks for ``keep_seeded_analytics`` to see the demo rows.
"""

from __future__ import annotations

import functools
import random
from collections.abc import Iterator
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from sqlalchemy import func, select

from app.container import Ports
from app.modules.analytics.dashboard.metrics import (
    Facts,
    OutputEntry,
    measure_key,
    output_per_fte,
)
from app.modules.analytics.dashboard.seed import DEPARTMENT_OUTPUT, seed_output
from app.modules.analytics.models import PaOutputEntry
from app.modules.core_hr.ports import EmploymentSpellDTO
from app.platform.audit.models import AuditEventRow
from tests.analytics.fakes import TINY_DEPARTMENT, TODAY, FakePorts, SyntheticWorkforce
from tests.conftest import Ctx

API = "/api/v1/analytics"
MONTH = "2026-11"  # the clock's month; the period ends on 24 Nov
NOV = date(2026, 11, 1)
OCT = date(2026, 10, 1)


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


def _fte(wf: SyntheticWorkforce, department_id: int | None = None) -> tuple[Decimal, int]:
    """FTE and people (FTE above 0) employed on the last day, summed from the fake people."""
    people = [
        p
        for p in wf.people.values()
        if p.employed_on(TODAY)
        and p.fte > 0
        and (department_id is None or p.department_id == department_id)
    ]
    return sum((p.fte for p in people), Decimal(0)), len(people)


def _cents(total: str, fte: Decimal) -> float:
    return float((Decimal(total) / fte).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _enter(ctx: Ctx, client: Any, **body: Any) -> Any:
    payload = {"month": MONTH, "department_id": None, "unit": "orders", **body}
    return ctx.post(client, f"{API}/output-entries", payload)


def _output(client: Any, **params: Any) -> dict[str, Any]:
    body = client.get(f"{API}/indicators", params=params).json()
    return body["output"]


def _measure(section: dict[str, Any], name: str) -> dict[str, Any]:
    (found,) = [m for m in section["measures"] if m["measure"] == name]
    return found


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


# --- The formula, with exact hand-made numbers ---------------------------------------------


def _spell(emp: int, dept: int, fte: str, left: date | None = None) -> EmploymentSpellDTO:
    return EmploymentSpellDTO(
        emp, dept, None, date(2020, 1, 1), left, "voluntary" if left else None, Decimal(fte), "G1"
    )


def _entry(dept: int | None, name: str, value: str, month: date = NOV) -> OutputEntry:
    return OutputEntry(month, dept, measure_key(name), name, "TRY", Decimal(value))


END = date(2026, 11, 30)
TEAM = [
    _spell(1, 1, "1.0"),
    _spell(2, 1, "1.0"),
    _spell(3, 1, "0.5"),
    _spell(4, 2, "1.0"),
    _spell(5, 2, "1.0", left=date(2026, 11, 10)),  # left before the month's last day: no FTE
]


def test_output_per_fte_is_output_over_fte_to_the_cent() -> None:
    # Department 1: FTE 1.0 + 1.0 + 0.5 = 2.5. 1234.56 / 2.5 = 493.824 -> 493.82.
    dept1 = [s for s in TEAM if s.department_id == 1]
    got = output_per_fte([_entry(1, "Revenue", "1234.56")], "revenue", NOV, dept1, END)
    assert got.value == 493.82 and got.n == 3


def test_output_per_fte_rounds_half_up_not_to_even() -> None:
    # 100.01 / 2.0 = 50.005 exactly. Half up gives 50.01; round() on floats gives 50.0.
    two = [_spell(1, 1, "1.0"), _spell(2, 1, "1.0")]
    assert output_per_fte([_entry(1, "Revenue", "100.01")], "revenue", NOV, two, END).value == 50.01


def test_company_entry_is_divided_by_all_fte() -> None:
    # Company FTE on 30 Nov: 1.0 + 1.0 + 0.5 + 1.0 = 3.5 (person 5 left on the 10th).
    got = output_per_fte([_entry(None, "Revenue", "700.00")], "revenue", NOV, TEAM, END)
    assert got.value == 200.0 and got.n == 4


def test_department_entries_are_divided_by_the_fte_of_those_departments_only() -> None:
    # Only department 1 reports "Tickets": 300 / 2.5 = 120.00, not 300 / 3.5 (all FTE).
    got = output_per_fte([_entry(1, "Tickets", "300")], "tickets", NOV, TEAM, END)
    assert got.value == 120.0 and got.n == 3
    # Both departments report: (300 + 100) / (2.5 + 1.0) = 114.2857 -> 114.29.
    both = output_per_fte(
        [_entry(1, "Tickets", "300"), _entry(2, "Tickets", "100")], "tickets", NOV, TEAM, END
    )
    assert both.value == 114.29 and both.n == 4


def test_company_entry_wins_over_department_entries() -> None:
    entries = [_entry(None, "Revenue", "350"), _entry(1, "Revenue", "9999")]
    assert output_per_fte(entries, "revenue", NOV, TEAM, END).value == 100.0


def test_nothing_entered_or_no_fte_gives_no_value() -> None:
    assert output_per_fte([], "revenue", NOV, TEAM, END).value is None
    other_month = [_entry(None, "Revenue", "700", month=OCT)]
    assert output_per_fte(other_month, "revenue", NOV, TEAM, END).value is None
    assert output_per_fte(other_month, "revenue", OCT, [], END).value is None  # nobody employed
    assert output_per_fte([_entry(1, "Revenue", "0")], "revenue", NOV, TEAM, END).value == 0.0


def test_measure_names_are_one_measure_when_only_case_or_spaces_differ() -> None:
    assert measure_key("  Tickets   Resolved ") == measure_key("tickets resolved")


def test_facts_keep_only_a_departments_output_in_its_scope() -> None:
    facts = Facts(
        spells=tuple(TEAM), outputs=(_entry(1, "Tickets", "300"), _entry(None, "Revenue", "1"))
    )
    assert [e.measure_name for e in facts.for_department(1).outputs] == ["Tickets"]
    assert facts.for_people(frozenset({1, 2})).outputs == ()  # a reporting tree gets none


# --- Output per FTE on the dashboard -------------------------------------------------------------


def test_company_output_per_fte_equals_hand_computed_value(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert _enter(ctx, hr, measure="Orders shipped", value=4_200_000.5).status_code == 201
    fte, people = _fte(fp.wf)
    section = _output(hr)
    assert section["label"] == "Output per FTE (month)" and section["has_data"] is True
    m = _measure(section, "Orders shipped")
    assert m["unit"] == "orders" and m["no_data"] is False and m["suppressed"] is False
    assert m["value"] == _cents("4200000.5", fte)
    assert m["n"] == people
    # 12 months of trend, the last point is the current month; last year has nothing entered.
    assert next(p["month"] for p in m["trend"]) == "2025-12" and len(m["trend"]) == 12
    assert m["trend"][-1]["value"] == m["value"]
    assert m["previous_year"] == {
        "month": "2025-11",
        "value": None,
        "suppressed": False,
        "no_data": True,
    }
    assert m["change"] is None
    assert section["formula"]


def test_department_output_uses_that_departments_fte(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert (
        _enter(ctx, hr, measure="Orders shipped", department_id=1, value=61234.56).status_code
        == 201
    )
    fte, people = _fte(fp.wf, 1)
    m = _measure(_output(hr, department_id=1), "Orders shipped")
    assert m["value"] == _cents("61234.56", fte) and m["n"] == people
    # Company scope has no company entry, so it divides by the FTE of the reporting department.
    company = _measure(_output(hr), "Orders shipped")
    assert company["value"] == m["value"]
    # Another department did not report anything: no data, not zero.
    other = _output(hr, department_id=2)
    assert other["has_data"] is False and other["measures"] == []


def test_change_against_last_year_and_trend_from_entered_months(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    for month, value in (("2025-11", 1_000_000), ("2026-10", 1_100_000), ("2026-11", 1_250_000)):
        assert (
            _enter(ctx, hr, month=month, measure="Revenue", unit="TRY", value=value).status_code
            == 201
        )
    m = _measure(_output(hr), "Revenue")
    assert m["value"] is not None and m["previous_year"]["value"] is not None
    assert m["change"] == round(m["value"] - m["previous_year"]["value"], 2)
    by_month = {p["month"]: p for p in m["trend"]}
    assert by_month["2026-10"]["value"] is not None and by_month["2026-10"]["no_data"] is False
    assert by_month["2026-09"]["value"] is None and by_month["2026-09"]["no_data"] is True


def test_no_output_entered_says_so_and_invents_nothing(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    body = hr.get(f"{API}/indicators").json()
    assert body["output"] == {
        "label": "Output per FTE (month)",
        "formula": body["output"]["formula"],
        "has_data": False,
        "message": "No output data entered",
        "measures": [],
    }
    assert not any("output" in i["key"] for i in body["indicators"])
    dept = hr.get(f"{API}/indicators", params={"department_id": 1}).json()["output"]
    assert dept["message"] == "No output data entered for this department"
    assert (
        hr.get(f"{API}/output-per-fte/breakdown", params={"measure": "Revenue"}).status_code == 404
    )


def test_existing_indicators_are_unchanged_by_output_data(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    before = hr.get(f"{API}/indicators").json()["indicators"]
    assert _enter(ctx, hr, measure="Revenue", unit="TRY", value=5_000_000).status_code == 201
    assert hr.get(f"{API}/indicators").json()["indicators"] == before
    keys = [i["key"] for i in before]
    assert len(keys) == 12 and "output_per_fte" not in keys
    proxies = {i["key"]: i for i in before if i["proxy"]}
    assert set(proxies) == {"goal_attainment_rate", "average_rating"}
    assert all("indicator of effort and results" in i["label"] for i in proxies.values())


def test_a_small_department_is_hidden_not_shown_and_not_called_no_data(
    ctx: Ctx, fp: FakePorts
) -> None:
    hr = ctx.as_role("hr_specialist")
    assert (
        len(
            [
                p
                for p in fp.wf.people.values()
                if p.employed_on(TODAY) and p.department_id == TINY_DEPARTMENT
            ]
        )
        == 4
    )
    assert (
        _enter(
            ctx, hr, measure="Orders shipped", department_id=TINY_DEPARTMENT, value=9000
        ).status_code
        == 201
    )
    m = _measure(_output(hr, department_id=TINY_DEPARTMENT), "Orders shipped")
    assert m["suppressed"] is True and m["no_data"] is False
    assert m["value"] is None and m["n"] is None and m["change"] is None
    assert all(p["value"] is None for p in m["trend"])
    # The company view must not give the four people back either: only Legal reported.
    company = _measure(_output(hr), "Orders shipped")
    assert company["suppressed"] is True and company["value"] is None


def test_breakdown_by_department_hides_small_cells_with_a_partner(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    for dept, value in ((1, 61000), (2, 30500), (TINY_DEPARTMENT, 900)):
        assert (
            _enter(ctx, hr, measure="Orders shipped", department_id=dept, value=value).status_code
            == 201
        )
    r = hr.get(f"{API}/output-per-fte/breakdown", params={"measure": "orders SHIPPED"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key"] == "output_per_fte" and body["label"] == "Output per FTE: Orders shipped"
    assert body["unit"] == "orders" and body["by"] == "department" and body["month"] == MONTH
    cells = {c["department_id"]: c for c in body["cells"]}
    assert len(cells) == 8
    assert (
        cells[1]["value"] == _cents("61000", _fte(fp.wf, 1)[0]) and cells[1]["suppressed"] is False
    )
    assert cells[3]["value"] is None and cells[3]["no_data"] is True  # nothing entered
    assert cells[3]["suppressed"] is False
    assert cells[TINY_DEPARTMENT]["suppressed"] is True
    assert cells[TINY_DEPARTMENT]["value"] is None and cells[TINY_DEPARTMENT]["n"] is None
    # Hiding Legal alone would leave 4 people; a partner cell goes with it.
    assert sum(1 for c in cells.values() if c["suppressed"]) >= 2
    assert body["total"]["label"] == "Company"


# --- Who may enter output, and the audit trail --------------------------------------------------


@pytest.mark.parametrize("role", ["manager", "employee", "auditor", "system_admin"])
def test_only_hr_may_enter_output_and_a_refusal_is_audited(
    ctx: Ctx, fp: FakePorts, role: str
) -> None:
    c = ctx.as_role(role)
    assert _enter(ctx, c, measure="Orders shipped", value=10).status_code == 403
    assert c.get(f"{API}/output-entries").status_code == 403
    assert ctx.db().execute(select(func.count()).select_from(PaOutputEntry)).scalar_one() == 0
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert len(denied) == 2


def test_manager_sees_no_output_and_cannot_open_its_breakdown(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert _enter(ctx, hr, measure="Orders shipped", value=10).status_code == 201
    manager = ctx.as_role("manager")
    assert manager.get(f"{API}/indicators").json()["output"] is None
    r = manager.get(f"{API}/output-per-fte/breakdown", params={"measure": "Orders shipped"})
    assert r.status_code == 403
    assert _events(ctx, "access.denied")[-1].details == {"reason": "output_needs_company_scope"}


def test_enter_correct_and_delete_are_audited_with_values(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    r = _enter(ctx, hr, measure="  Orders   shipped ", department_id=1, value=1500.25)
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["measure"] == "Orders shipped" and entry["department_name"] == "Engineering"
    assert entry["month"] == MONTH and entry["value"] == 1500.25
    (entered,) = _events(ctx, "analytics.output_entered")
    assert entered.actor_user_id == ctx.user_id("hr_admin")
    assert entered.target == f"analytics:output:{entry['id']}"
    assert entered.details == {
        "month": MONTH,
        "department_id": 1,
        "measure": "Orders shipped",
        "unit": "orders",
        "value": "1500.25",
    }

    fixed = ctx.put(hr, f"{API}/output-entries/{entry['id']}", {"value": 1600})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["value"] == 1600.0
    (corrected,) = _events(ctx, "analytics.output_corrected")
    assert (
        corrected.details["old_value"] == "1500.25" and corrected.details["new_value"] == "1600.00"
    )
    fte, _ = _fte(fp.wf, 1)
    assert _measure(_output(hr, department_id=1), "Orders shipped")["value"] == _cents("1600", fte)

    gone = hr.delete(f"{API}/output-entries/{entry['id']}", headers=ctx.csrf(hr))
    assert gone.status_code == 204
    (deleted,) = _events(ctx, "analytics.output_deleted")
    assert deleted.details["value"] == "1600.00" and deleted.details["measure"] == "Orders shipped"
    assert hr.get(f"{API}/output-entries").json() == []
    assert _output(hr, department_id=1)["has_data"] is False
    assert hr.delete(f"{API}/output-entries/{entry['id']}", headers=ctx.csrf(hr)).status_code == 404
    assert ctx.put(hr, f"{API}/output-entries/{entry['id']}", {"value": 1}).status_code == 404


def test_listing_shows_entries_newest_month_first(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    for month in ("2026-09", "2026-11", "2026-10"):
        assert _enter(ctx, hr, month=month, measure="Orders shipped", value=10).status_code == 201
    rows = hr.get(f"{API}/output-entries").json()
    assert [r["month"] for r in rows] == ["2026-11", "2026-10", "2026-09"]
    assert rows[0]["department_id"] is None and rows[0]["department_name"] is None


def test_writes_need_a_csrf_token(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    body = {"month": MONTH, "measure": "Orders", "unit": "orders", "value": 1}
    assert hr.post(f"{API}/output-entries", json=body).status_code == 403


# --- Validation and conflicts ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"month": "2026-12"}, 422),  # future
        ({"month": "2024-10"}, 422),  # before the first data month
        ({"month": "11-2026"}, 422),
        ({"value": -1}, 422),
        ({"value": 10.123}, 422),  # more than cents
        ({"value": 10**13}, 422),
        ({"measure": "   "}, 422),
        ({"measure": "x" * 61}, 422),
        ({"unit": "u" * 25}, 422),
        ({"department_id": 0}, 422),
        ({"department_id": 99}, 404),
        ({"month": "2024-11", "value": 0}, 201),  # past month and zero are fine
    ],
)
def test_validation(ctx: Ctx, fp: FakePorts, body: dict[str, Any], status: int) -> None:
    hr = ctx.as_role("hr_specialist")
    payload = {"measure": "Orders shipped", "value": 10, **body}
    assert _enter(ctx, hr, **payload).status_code == status


def test_a_second_entry_for_the_same_cell_is_refused(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert _enter(ctx, hr, measure="Orders shipped", value=10).status_code == 201
    again = _enter(ctx, hr, measure="ORDERS  shipped", value=11)  # no department: the company cell
    assert again.status_code == 409 and again.json()["error"]["code"] == "output_exists"
    assert _enter(ctx, hr, measure="Orders shipped", department_id=1, value=11).status_code == 201
    dup = _enter(ctx, hr, measure="orders shipped", department_id=1, value=12)
    assert dup.status_code == 409
    with ctx.db() as db:
        assert db.execute(select(func.count()).select_from(PaOutputEntry)).scalar_one() == 2


def test_one_measure_keeps_one_name_and_one_unit(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert _enter(ctx, hr, measure="Revenue", unit="TRY", value=10).status_code == 201
    same = _enter(ctx, hr, month="2026-10", measure="REVENUE", unit="try", value=20)
    assert same.status_code == 201 and same.json()["measure"] == "Revenue"
    assert same.json()["unit"] == "TRY"
    clash = _enter(ctx, hr, month="2026-09", measure="revenue", unit="EUR", value=30)
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "unit_mismatch"
    names = {m["measure"] for m in _output(hr)["measures"]}
    assert names == {"Revenue"}


# --- Seed -----------------------------------------------------------------------------------------


def test_seed_gives_a_demo_series_once(ctx: Ctx, keep_seeded_analytics: None) -> None:
    with ctx.db() as db:
        rows = list(db.execute(select(PaOutputEntry)).scalars())
    assert {r.measure_name for r in rows} == {"Revenue"} | {
        v[0] for v in DEPARTMENT_OUTPUT.values()
    }
    assert any(r.department_id is None for r in rows) and all(r.value >= 0 for r in rows)
    revenue = [r for r in rows if r.measure_name == "Revenue"]
    assert len(revenue) == 25  # 24 months back and this month
    assert len({(r.month, r.department_id, r.measure_key) for r in rows}) == len(rows)
    with ctx.db() as db, db.begin():
        assert seed_output(db, random.Random(1), Ports()) == 0  # entries exist: nothing added
