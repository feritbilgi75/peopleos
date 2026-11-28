"""Unit tests for the twelve dashboard formulas (MODULE3_PLAN.md section 3.1).

Each test uses a small hand-made case. The expected number is worked out by hand in the
comment next to it, so a reader can check the arithmetic without running anything.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.modules.analytics.dashboard import metrics as m
from app.modules.analytics.domain import working_days
from app.modules.core_hr.ports import CostCellDTO, EmploymentSpellDTO, MonthlyAbsenceDTO
from app.modules.talent.ports import GoalOutcomeDTO, RatingDTO, RequisitionDTO

NOV = date(2026, 11, 1)
NOV_END = date(2026, 11, 30)


def spell(
    emp: int,
    hire: date,
    term: date | None = None,
    kind: str | None = None,
    fte: str = "1.0",
    dept: int = 1,
) -> EmploymentSpellDTO:
    return EmploymentSpellDTO(emp, dept, None, hire, term, kind, Decimal(fte), "G2")


def req(
    rid: int,
    opened: date,
    filled: date | None = None,
    cancelled: date | None = None,
    made: int = 0,
    accepted: int = 0,
) -> RequisitionDTO:
    return RequisitionDTO(rid, 1, opened, filled, cancelled, 10, made, accepted)


def test_twelve_indicators_are_defined_once() -> None:
    keys = [d.key for d in m.METRICS]
    assert len(keys) == 12 == len(set(keys))
    assert {d.key for d in m.METRICS if d.cost} == {"labour_cost_month", "labour_cost_per_fte"}
    assert {d.key for d in m.METRICS if d.proxy} == {"goal_attainment_rate", "average_rating"}


def test_headcount_counts_people_active_on_month_end() -> None:
    d = date(2026, 3, 31)
    spells = [
        spell(1, date(2026, 1, 10)),  # active
        spell(2, date(2026, 3, 31)),  # hired on the day: active
        spell(3, date(2026, 4, 1)),  # hired after: not active
        spell(4, date(2020, 1, 1), date(2026, 3, 31), "voluntary"),  # left on the day: gone
        spell(5, date(2020, 1, 1), date(2026, 4, 2), "voluntary"),  # leaves later: active
    ]
    assert m.headcount(spells, d) == m.MetricValue(3.0, 3)


def test_headcount_counts_a_person_with_two_spells_once() -> None:
    # A transfer ends one spell and starts the next on the same day.
    spells = [
        spell(1, date(2020, 1, 1), date(2026, 5, 1), None, dept=1),
        spell(1, date(2026, 5, 1), dept=2),
    ]
    assert m.headcount(spells, date(2026, 5, 31)).value == 1


def test_fte_sums_full_and_part_time_and_leaves_out_contractors() -> None:
    spells = [
        spell(1, date(2025, 1, 1), fte="1.0"),
        spell(2, date(2025, 1, 1), fte="0.5"),
        spell(3, date(2025, 1, 1), fte="0"),  # contractor
    ]
    assert m.fte(spells, NOV_END) == m.MetricValue(1.5, 2)


def _turnover_case() -> list[EmploymentSpellDTO]:
    old = date(2020, 1, 1)
    stayers = [spell(i, old) for i in range(1, 9)]  # 8 people all along
    return [
        *stayers,
        spell(20, old, date(2025, 11, 30), "voluntary"),  # left before the window
        spell(21, old, date(2025, 12, 15), "involuntary"),  # in the window
        spell(22, old, date(2026, 2, 10), "voluntary"),  # in the window
        # A transfer: two spells, no termination type. Not a leaver.
        spell(23, old, date(2026, 5, 1), None, dept=1),
        spell(23, date(2026, 5, 1), dept=2),
    ]


def test_turnover_rate_uses_average_of_13_month_end_headcounts() -> None:
    # Month ends Nov 2025 .. Nov 2026 (13 points). Person 20 is gone on 30 Nov 2025.
    # Headcounts: Nov 25 = 8 + 21 + 22 + 23 = 11; Dec 25 and Jan 26 = 10; Feb..Nov 26 = 9.
    # Sum = 11 + 2 * 10 + 10 * 9 = 121; average = 121 / 13 = 9.3077.
    # Leavers in Dec 2025 .. Nov 2026: 21 and 22 = 2. Rate = 2 / 9.3077 * 100 = 21.49.
    v = m.turnover_rate(_turnover_case(), NOV_END)
    assert v == m.MetricValue(21.49, 9)


def test_voluntary_turnover_counts_voluntary_leavers_only() -> None:
    # Only person 22 left voluntarily in the window: 1 / 9.3077 * 100 = 10.74.
    assert m.turnover_rate(_turnover_case(), NOV_END, voluntary_only=True).value == 10.74


def test_turnover_of_an_empty_scope_has_no_value() -> None:
    assert m.turnover_rate([], NOV_END) == m.MetricValue(None, 0)


def test_working_days_count_weekdays_both_ends_included() -> None:
    # November 2026 starts on a Sunday: 30 days minus 4 Saturdays and 5 Sundays = 21.
    assert working_days(NOV, NOV_END) == 21
    assert working_days(date(2026, 11, 16), NOV_END) == 11  # Mon 16 .. Mon 30
    assert working_days(NOV_END, NOV) == 0


def test_absenteeism_excludes_planned_annual_leave() -> None:
    spells = [
        spell(1, date(2024, 1, 1), fte="1.0"),  # 21 scheduled days
        spell(2, date(2024, 1, 1), fte="0.5"),  # 21 * 0.5 = 10.5
        spell(3, date(2024, 1, 1), fte="0"),  # contractor: not scheduled
        spell(4, date(2026, 11, 16), fte="1.0"),  # hired mid-month: 11
        spell(5, date(2024, 1, 1), date(2026, 11, 11), "voluntary"),  # Nov 2..10: 7
    ]
    absences = [
        MonthlyAbsenceDTO(1, NOV, Decimal(5), Decimal(2)),  # 5 planned days ignored
        MonthlyAbsenceDTO(2, NOV, Decimal(0), Decimal(1)),
        MonthlyAbsenceDTO(3, NOV, Decimal(0), Decimal(3)),  # contractor: ignored
        MonthlyAbsenceDTO(5, NOV, Decimal(0), Decimal(1)),
        MonthlyAbsenceDTO(1, date(2026, 10, 1), Decimal(0), Decimal(4)),  # other month
    ]
    # Unplanned 2 + 1 + 1 = 4. Scheduled 21 + 10.5 + 11 + 7 = 49.5. 4 / 49.5 * 100 = 8.08.
    assert m.absenteeism_rate(spells, absences, NOV_END) == m.MetricValue(8.08, 4)


def test_absenteeism_for_the_current_month_counts_up_to_today() -> None:
    # 1..24 Nov 2026: weekdays 2-6, 9-13, 16-20, 23-24 = 17. One unplanned day: 5.88%.
    spells = [spell(1, date(2024, 1, 1))]
    absences = [MonthlyAbsenceDTO(1, NOV, Decimal(0), Decimal(1))]
    assert m.absenteeism_rate(spells, absences, date(2026, 11, 24)).value == 5.88


def test_time_to_fill_is_median_of_filled_requisitions() -> None:
    reqs = [
        req(1, date(2026, 10, 1), filled=date(2026, 10, 31)),  # filled in October: out
        req(2, date(2026, 11, 2), filled=date(2026, 11, 12)),  # 10 days
        req(3, date(2026, 9, 21), filled=date(2026, 11, 5)),  # 9 + 31 + 5 = 45 days
        req(5, date(2026, 11, 1)),  # still open: out
    ]
    # Filled in November: 10 and 45 days. Median of two = (10 + 45) / 2 = 27.5.
    assert m.time_to_fill_days(reqs, NOV, NOV_END) == m.MetricValue(27.5, 2)
    odd = [*reqs, req(6, date(2026, 10, 30), filled=date(2026, 11, 29))]  # 30 days
    assert m.time_to_fill_days(odd, NOV, NOV_END) == m.MetricValue(30.0, 3)  # 10, 30, 45


def test_offer_acceptance_counts_offers_of_requisitions_closed_in_the_month() -> None:
    reqs = [
        req(1, date(2026, 10, 1), filled=date(2026, 11, 3), made=2, accepted=1),
        req(2, date(2026, 10, 1), filled=date(2026, 11, 20), made=1, accepted=1),
        req(3, date(2026, 10, 1), cancelled=date(2026, 11, 9), made=1, accepted=0),
        req(4, date(2026, 9, 1), filled=date(2026, 10, 20), made=3, accepted=1),  # October
    ]
    # Made 2 + 1 + 1 = 4, accepted 1 + 1 + 0 = 2: 50%.
    assert m.offer_acceptance_rate(reqs, NOV, NOV_END) == m.MetricValue(50.0, 4)
    assert m.offer_acceptance_rate([], NOV, NOV_END) == m.MetricValue(None, 0)


def test_open_requisitions_on_the_last_day() -> None:
    reqs = [
        req(1, date(2026, 10, 1)),  # open
        req(2, date(2026, 10, 1), filled=NOV_END),  # filled on the day: closed
        req(3, date(2026, 10, 1), filled=date(2026, 12, 2)),  # filled later: open
        req(4, date(2026, 10, 1), cancelled=date(2026, 11, 15)),  # cancelled: closed
        req(5, date(2026, 12, 1)),  # not opened yet
    ]
    assert m.requisitions_open(reqs, NOV_END) == m.MetricValue(2.0, 2)


def _cells() -> list[CostCellDTO]:
    return [
        CostCellDTO(NOV, 1, "G1", 3, Decimal("100000.50")),
        CostCellDTO(NOV, 1, "G2", 2, Decimal("80000.00")),
        CostCellDTO(NOV, 2, "G1", 4, Decimal("120000.00")),
        CostCellDTO(date(2026, 10, 1), 1, "G1", 3, Decimal("99999.00")),  # October: out
    ]


def test_labour_cost_matches_sum_from_core_hr_aggregate() -> None:
    # 100000.50 + 80000 + 120000 = 300000.50, behind 3 + 2 + 4 = 9 people.
    assert m.labour_cost_month(_cells(), NOV) == m.MetricValue(300000.5, 9)
    assert m.labour_cost_month([], NOV) == m.MetricValue(None, 0)


def test_labour_cost_per_fte() -> None:
    # 300000.50 / 7.5 = 40000.0667 -> 40000.07. n is the smaller of 9 and 8.
    cost = m.labour_cost_month(_cells(), NOV)
    assert m.labour_cost_per_fte(cost, m.MetricValue(7.5, 8)) == m.MetricValue(40000.07, 8)
    assert m.labour_cost_per_fte(cost, m.MetricValue(0.0, 0)).value is None


def test_goal_attainment_counts_goals_due_in_the_month() -> None:
    goals = [
        GoalOutcomeDTO(1, date(2026, 11, 30), True),
        GoalOutcomeDTO(1, date(2026, 11, 30), False),
        GoalOutcomeDTO(2, date(2026, 11, 15), True),
        GoalOutcomeDTO(3, date(2026, 11, 1), False),
        GoalOutcomeDTO(4, date(2026, 12, 31), True),  # due later: out
    ]
    # 2 of 4 completed = 50%, from 3 people.
    assert m.goal_attainment_rate(goals, NOV, NOV_END) == m.MetricValue(50.0, 3)


def test_average_rating_uses_the_latest_closed_cycle() -> None:
    cycles = [
        (1, "2026 mid-year", date(2026, 1, 1), date(2026, 6, 30)),
        (2, "2025 annual", date(2025, 7, 1), date(2025, 12, 31)),
        (3, "2026 annual", date(2026, 7, 1), date(2026, 12, 31)),  # not closed yet
    ]
    ratings = {
        1: [RatingDTO(e, 1, r, None) for e, r in ((1, 3), (2, 4), (3, 5), (4, 4))],
        2: [RatingDTO(1, 2, 2, None)],
        3: [RatingDTO(1, 3, 1, None)],
    }
    # Cycle 1 is the latest closed one on 30 Nov: (3 + 4 + 5 + 4) / 4 = 4.0.
    assert m.average_rating(cycles, ratings, NOV_END) == m.MetricValue(4.0, 4)
    # On 31 Mar 2026 the latest closed cycle is 2: one rating of 2.
    assert m.average_rating(cycles, ratings, date(2026, 3, 31)) == m.MetricValue(2.0, 1)
    assert m.average_rating([], {}, NOV_END) == m.MetricValue(None, 0)


def test_compute_dispatches_every_key() -> None:
    facts = m.Facts(spells=tuple(_turnover_case()), cost_cells=tuple(_cells()))
    for d in m.METRICS:
        assert isinstance(m.compute(facts, d.key, NOV_END), m.MetricValue)
    assert m.compute(facts, "turnover_rate", NOV_END).value == 21.49
    with pytest.raises(KeyError):
        m.compute(facts, "revenue_per_employee", NOV_END)


def test_facts_for_department_keeps_only_that_department() -> None:
    spells = (spell(1, date(2024, 1, 1), dept=1), spell(2, date(2024, 1, 1), dept=2))
    facts = m.Facts(
        spells=spells,
        absences=(
            MonthlyAbsenceDTO(1, NOV, Decimal(0), Decimal(1)),
            MonthlyAbsenceDTO(2, NOV, Decimal(0), Decimal(9)),
        ),
        cost_cells=tuple(_cells()),
    )
    one = facts.for_department(1)
    assert [s.employee_id for s in one.spells] == [1]
    assert [a.employee_id for a in one.absences] == [1]
    assert {c.department_id for c in one.cost_cells} == {1}
    team = facts.for_people(frozenset({2}))
    assert [s.employee_id for s in team.spells] == [2] and team.cost_cells == ()
