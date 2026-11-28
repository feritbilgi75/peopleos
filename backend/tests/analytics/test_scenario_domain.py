"""Pure scenario maths (MODULE3_PLAN.md section 3.5), checked with hand-made departments.

Department 1: 100 people, 95 FTE, 12 % turnover (1 % a month), 5 % absence, grades G1 and G3.
Department 2: 50 people, no turnover. Department 3: 20 people. Department 4: 4 people.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.analytics.planning import scenario as sc

K = 5
GRADES = {"G1", "G2", "G3"}


def depts() -> list[sc.DeptStart]:
    return [
        sc.DeptStart(1, "Alpha", 100, 95.0, {"G1": 100_000.0, "G3": 400_000.0}, 12.0, 5.0),
        sc.DeptStart(2, "Beta", 50, 50.0, {"G3": 200_000.0}, 0.0, 0.0),
        sc.DeptStart(3, "Gamma", 20, 20.0, {"G2": 40_000.0}, 0.0, 0.0),
        sc.DeptStart(4, "Delta", 4, 4.0, {"G1": 8_000.0}, 0.0, 0.0),
    ]


def start_map() -> dict[int, sc.DeptStart]:
    return {d.department_id: d for d in depts()}


def run(levers: sc.Levers) -> sc.ScenarioResult:
    sc.validate_levers(levers, start_map(), K, GRADES)
    return sc.simulate(depts(), levers)


def hire(dept: int = 1, month: int = 1, count: int = 1, annual: float = 120_000) -> sc.HirePlan:
    return sc.HirePlan(dept, month, count, annual)


# --- Baseline and levers ----------------------------------------------------------------------


def test_empty_scenario_equals_baseline() -> None:
    r = run(sc.Levers())
    assert r.scenario.points == r.baseline.points
    d = r.deltas
    assert (d.headcount_end, d.cost_12_months, d.capacity_12_months, d.one_off_total) == (
        0,
        0,
        0,
        0,
    )
    assert r.scenario.events == ()


def test_baseline_leavers_are_fractional_monthly_turnover() -> None:
    r = run(sc.Levers())
    first, last = r.baseline.points[0], r.baseline.points[-1]
    # only department 1 loses people: 1 % of its legacy heads each month, no backfill
    assert first.headcount == pytest.approx(100 * 0.99 + 50 + 20 + 4)
    assert last.headcount == pytest.approx(100 * 0.99**12 + 74)
    assert last.cost == pytest.approx(500_000 * 0.99**12 + 248_000)
    # capacity: FTE * 160 * (1 - absence); only department 1 has absence (5 %)
    assert first.capacity == pytest.approx(95 * 0.99 * 160 * 0.95 + (50 + 20 + 4) * 160)


def test_one_hire_adds_one_head_and_monthly_cost() -> None:
    r = run(sc.Levers(hiring=(hire(1, 1, 1, 120_000),)))
    base, scen = r.baseline.points, r.scenario.points
    assert scen[0].headcount - base[0].headcount == pytest.approx(1)
    assert scen[0].cost - base[0].cost == pytest.approx(10_000)  # 120,000 / 12
    d = r.deltas
    assert d.headcount_end == pytest.approx(1.0, abs=1e-9)  # exactly +1 at year end
    assert d.cost_month_12 == pytest.approx(10_000)
    assert d.cost_12_months == pytest.approx(120_000)
    assert d.fte_end == pytest.approx(1.0)
    assert d.capacity_12_months == pytest.approx(12 * 160 * 0.95)  # department 1 absence 5 %


def test_hire_counts_from_its_month() -> None:
    r = run(sc.Levers(hiring=(hire(2, 4, 3, 60_000),)))
    delta = [
        s.headcount - b.headcount for s, b in zip(r.scenario.points, r.baseline.points, strict=True)
    ]
    assert delta[:3] == [0, 0, 0] and delta[3:] == pytest.approx([3.0] * 9)
    assert r.deltas.cost_12_months == pytest.approx(3 * 5_000 * 9)


def test_raise_applies_from_its_month_only() -> None:
    r = run(sc.Levers(raises=(sc.Raise(10, "all", None, 5),)))
    base, scen = r.baseline.points, r.scenario.points
    for i in range(4):  # months 1-4 unchanged
        assert scen[i].cost == pytest.approx(base[i].cost)
    for i in range(4, 12):  # month 5 on: exactly +10 %
        assert scen[i].cost == pytest.approx(base[i].cost * 1.10)
    assert r.deltas.cost_month_12 == pytest.approx(0.10 * base[-1].cost)


def test_ten_percent_raise_for_all_is_ten_percent_of_month_12_cost() -> None:
    r = run(sc.Levers(raises=(sc.Raise(10, "all", None, 1),)))
    assert r.deltas.cost_month_12 == pytest.approx(0.10 * r.baseline_totals.cost_month_12)
    assert r.deltas.headcount_end == 0


def test_raise_by_pay_grade_uses_grade_cost_sum() -> None:
    r = run(sc.Levers(raises=(sc.Raise(5, "pay_grade", "G3", 1),)))
    # month 1: grade G3 = 400,000 * 0.99 (department 1, after leavers) + 200,000 (department 2)
    assert r.scenario.points[0].cost - r.baseline.points[0].cost == pytest.approx(
        0.05 * (400_000 * 0.99 + 200_000)
    )
    assert r.deltas.cost_month_12 == pytest.approx(0.05 * (400_000 * 0.99**12 + 200_000))


def test_raise_for_one_department_leaves_the_others_alone() -> None:
    r = run(sc.Levers(raises=(sc.Raise(10, "department", "2", 1),)))
    assert r.deltas.cost_month_12 == pytest.approx(20_000)  # 10 % of 200,000
    scen, base = r.scenario.departments, r.baseline.departments
    assert scen[1].cost == base[1].cost and scen[3].cost == base[3].cost


def test_raise_also_covers_hires_made_before_it() -> None:
    hired = (hire(2, 1, 2, 120_000),)
    scen = run(sc.Levers(hiring=hired, raises=(sc.Raise(10, "department", "2", 3),))).scenario
    plain = run(sc.Levers(hiring=hired)).scenario
    # hires cost 2 * 10,000 = 20,000; the raise adds 10 % of (200,000 + 20,000) from month 3
    assert scen.points[1].cost == pytest.approx(plain.points[1].cost)
    assert scen.points[2].cost - plain.points[2].cost == pytest.approx(22_000)


def test_restructuring_moves_people_and_cost() -> None:
    r = run(sc.Levers(restructuring=(sc.Restructuring(2, 3, 0, 3, 0),)))
    base, scen = r.baseline.points, r.scenario.points
    assert [p.headcount for p in scen] == pytest.approx([p.headcount for p in base])
    assert [p.cost for p in scen] == pytest.approx([p.cost for p in base])
    ends = r.scenario.departments
    assert ends[2].headcount == 0 and ends[2].cost == 0
    assert ends[3].headcount == pytest.approx(70) and ends[3].cost == pytest.approx(240_000)
    assert r.baseline.departments[2].headcount == 50


def test_restructuring_with_removed_positions_leaves_at_mean_cost_per_head() -> None:
    r = run(sc.Levers(restructuring=(sc.Restructuring(2, None, 5, 3, 0),)))
    # department 2: 200,000 / 50 = 4,000 per head; 5 leave from month 3 on
    assert r.deltas.headcount_end == pytest.approx(-5)
    assert r.deltas.cost_month_12 == pytest.approx(-20_000)
    assert r.scenario.points[1].cost == pytest.approx(r.baseline.points[1].cost)
    (event,) = r.scenario.events
    assert event.kind == "restructuring" and event.detail["positions_removed"] == 5


def test_severance_is_one_off() -> None:
    plain = run(sc.Levers(restructuring=(sc.Restructuring(2, None, 10, 3, 0),)))
    paid = run(sc.Levers(restructuring=(sc.Restructuring(2, None, 10, 3, 3),)))
    # 10 people * 3 months * 4,000 per head = 120,000, in month 3 only
    for i, (a, b) in enumerate(zip(paid.scenario.points, plain.scenario.points, strict=True)):
        extra = 120_000 if i == 2 else 0
        assert a.cost - b.cost == pytest.approx(extra)
        assert a.one_off == pytest.approx(extra)
    assert paid.scenario_totals.one_off_total == pytest.approx(120_000)
    assert paid.deltas.cost_month_12 == pytest.approx(plain.deltas.cost_month_12)  # no one-off


def test_removing_everyone_then_removing_again_warns_instead_of_failing() -> None:
    levers = sc.Levers(
        restructuring=(sc.Restructuring(2, None, 50, 2, 0), sc.Restructuring(2, None, 5, 3, 0))
    )
    r = run(levers)
    assert r.scenario.departments[2].headcount == 0
    assert any("empty" in w for w in r.scenario.warnings)


def test_removals_cap_at_people_left() -> None:
    r = run(sc.Levers(restructuring=(sc.Restructuring(1, None, 100, 12, 0),)))
    # 100 positions asked, only about 88.6 legacy people are left in month 12
    assert r.scenario.departments[1].headcount == pytest.approx(0, abs=1e-9)
    assert any("only" in w for w in r.scenario.warnings)


# --- Validation -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "levers",
    [
        sc.Levers(hiring=(hire(99),)),  # unknown department
        sc.Levers(hiring=(hire(4),)),  # fewer than 5 people: cannot be a target
        sc.Levers(hiring=(hire(month=0),)),
        sc.Levers(hiring=(hire(month=13),)),
        sc.Levers(hiring=(hire(count=0),)),
        sc.Levers(hiring=(hire(count=501),)),
        sc.Levers(hiring=(hire(annual=0),)),
        sc.Levers(hiring=(hire(annual=float("nan")),)),
        sc.Levers(hiring=tuple(hire() for _ in range(51))),  # more than 50 rows
        sc.Levers(restructuring=(sc.Restructuring(2, 2, 0, 1, 0),)),  # same department
        sc.Levers(restructuring=(sc.Restructuring(2, 4, 0, 1, 0),)),  # small target
        sc.Levers(restructuring=(sc.Restructuring(4, None, 1, 1, 0),)),  # small source
        sc.Levers(restructuring=(sc.Restructuring(2, 99, 0, 1, 0),)),
        sc.Levers(restructuring=(sc.Restructuring(2, None, 51, 1, 0),)),  # more than headcount
        sc.Levers(restructuring=(sc.Restructuring(2, None, -1, 1, 0),)),
        sc.Levers(restructuring=(sc.Restructuring(2, None, 1, 1, 13),)),
        sc.Levers(restructuring=(sc.Restructuring(2, None, 1, 1, -1),)),
        sc.Levers(raises=(sc.Raise(31, "all", None, 1),)),
        sc.Levers(raises=(sc.Raise(-1, "all", None, 1),)),
        sc.Levers(raises=(sc.Raise(5, "everyone", None, 1),)),
        sc.Levers(raises=(sc.Raise(5, "department", "4", 1),)),
        sc.Levers(raises=(sc.Raise(5, "department", "x", 1),)),
        sc.Levers(raises=(sc.Raise(5, "pay_grade", "G9", 1),)),
        sc.Levers(raises=(sc.Raise(5, "all", None, 13),)),
    ],
)
def test_broken_levers_are_refused(levers: sc.Levers) -> None:
    with pytest.raises(sc.ScenarioError):
        sc.validate_levers(levers, start_map(), K, GRADES)


def test_removing_more_than_headcount_is_refused_with_a_clear_message() -> None:
    with pytest.raises(sc.ScenarioError, match="more positions removed"):
        sc.validate_levers(
            sc.Levers(restructuring=(sc.Restructuring(3, None, 21, 1, 0),)), start_map(), K, GRADES
        )


def test_small_department_message_names_the_limit() -> None:
    with pytest.raises(sc.ScenarioError, match="fewer than 5 people"):
        sc.validate_levers(sc.Levers(hiring=(hire(4),)), start_map(), K, GRADES)


def test_limits_are_inclusive() -> None:
    sc.validate_levers(
        sc.Levers(
            hiring=tuple(hire(count=500) for _ in range(50)),
            restructuring=(sc.Restructuring(3, 2, 20, 12, 12),),
            raises=(sc.Raise(30, "pay_grade", "G1", 12),),
        ),
        start_map(),
        K,
        GRADES,
    )


# --- Output -----------------------------------------------------------------------------------


def test_to_dict_hides_numbers_of_suppressed_departments() -> None:
    levers = sc.Levers(hiring=(hire(3, 2, 2, 60_000),), raises=(sc.Raise(5, "all", None, 1),))
    out = sc.to_dict(run(levers), date(2026, 12, 1), hidden={3})
    by_id = {d["department_id"]: d for d in out["departments"]}
    assert by_id[3]["suppressed"] is True and by_id[3]["start_headcount"] is None
    assert by_id[3]["scenario_end_cost"] is None
    assert by_id[2]["suppressed"] is False and by_id[2]["start_headcount"] == 50
    hiring = next(e for e in out["events"] if e["kind"] == "hiring")
    assert hiring["detail"] is None and hiring["department_id"] == 3
    assert out["scenario"]["series"][0]["month"] == "2026-12"
    assert out["scenario"]["series"][-1]["month"] == "2027-11"
    assert len(out["baseline"]["series"]) == 12
    assert out["assumptions"] and out["start"]["headcount"] == 174


def test_deltas_equal_scenario_minus_baseline_in_the_output() -> None:
    out = sc.to_dict(run(sc.Levers(hiring=(hire(1, 1, 5, 100_000),))), date(2026, 12, 1), set())
    for key in ("headcount_end", "cost_12_months", "capacity_12_months"):
        assert out["deltas"][key] == pytest.approx(
            out["scenario"]["totals"][key] - out["baseline"]["totals"][key], abs=0.02
        )
    assert out["deltas"]["headcount_end"] == 5


def test_comparison_column_reads_a_stored_result() -> None:
    out = sc.to_dict(run(sc.Levers(hiring=(hire(1, 1, 2, 120_000),))), date(2026, 12, 1), set())
    col = sc.comparison_column(7, "Plan", date(2026, 11, 24), out)
    assert (col.id, col.name, col.as_of) == (7, "Plan", date(2026, 11, 24))
    assert col.headcount_delta == 2 and col.cost_delta == pytest.approx(240_000)
    assert len(col.series) == 12


def test_lever_kinds_for_audit_payloads() -> None:
    levers = sc.Levers(hiring=(hire(),), raises=(sc.Raise(1, "all", None, 1),))
    assert levers.kinds() == ["hiring", "compensation"]
    assert sc.Levers().kinds() == []
