"""Attrition features (MODULE3_PLAN.md section 3.3): hand-built rows and the protected list.

Fictional people only. No database.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.modules.analytics.attrition import features
from app.modules.analytics.attrition.features import (
    FEATURES,
    LABELS,
    ProtectedFeature,
    build_rows,
    guard_features,
    snapshot_dates,
)
from app.modules.analytics.domain import PROTECTED_ATTRIBUTES
from app.modules.core_hr.ports import EmploymentSpellDTO, MonthlyAbsenceDTO, PayFeatureDTO

SNAP = date(2025, 5, 1)


def spell(
    eid: int,
    *,
    manager: int | None = 1,
    hired: date = date(2020, 1, 15),
    left: date | None = None,
    kind: str | None = None,
) -> EmploymentSpellDTO:
    return EmploymentSpellDTO(eid, 1, manager, hired, left, kind, Decimal("1.0"), "G2")


def by_id(rows: list[features.Row]) -> dict[int, features.Row]:
    return {r.employee_id: r for r in rows}


def value(row: features.Row, name: str) -> float | None:
    return row.values[FEATURES.index(name)]


# --- Protected attributes -----------------------------------------------------------------


def test_feature_names_exclude_protected_attributes() -> None:
    assert len(FEATURES) == 7
    assert not set(FEATURES) & PROTECTED_ATTRIBUTES
    guard_features(FEATURES)  # the real list passes
    assert set(LABELS) == set(FEATURES)


@pytest.mark.parametrize(
    "bad",
    ["age", "employee_age_years", "gender", "birth_date", "home_city", "Disability", "nationality"],
)
def test_guard_rejects_any_protected_attribute(bad: str) -> None:
    with pytest.raises(ProtectedFeature):
        guard_features([*FEATURES, bad])


def test_guard_matches_whole_words_only() -> None:
    guard_features(["manager_span", "average_tenure", "agent_count"])  # "age" inside a word


def test_protected_list_covers_the_plan() -> None:
    plan = {"age", "birth_date", "gender", "nationality", "home_city", "phone", "health"}
    assert plan <= PROTECTED_ATTRIBUTES
    assert {"family", "survey_answers", "disability"} <= PROTECTED_ATTRIBUTES


# --- Rows ---------------------------------------------------------------------------------


def test_snapshot_dates_are_36_to_12_months_back() -> None:
    assert snapshot_dates(date(2026, 11, 24)) == [
        date(2023, 11, 1),
        date(2024, 5, 1),
        date(2024, 11, 1),
        date(2025, 5, 1),
        date(2025, 11, 1),
    ]


def test_rows_cover_people_employed_on_the_snapshot_only() -> None:
    spells = [
        spell(2),
        spell(3, hired=date(2025, 6, 1)),  # not yet hired
        spell(4, left=date(2025, 4, 30), kind="voluntary"),  # already gone
        spell(5, left=date(2025, 5, 2), kind="voluntary"),  # leaves after the snapshot
    ]
    rows = by_id(build_rows(SNAP, spells, {}, [], [], labelled=True))
    assert set(rows) == {2, 5}


def test_label_is_voluntary_exit_within_12_months() -> None:
    spells = [
        spell(2, left=date(2026, 5, 1), kind="voluntary"),  # exactly 12 months: counts
        spell(3, left=date(2026, 5, 2), kind="voluntary"),  # one day too late
        spell(4, left=date(2025, 9, 1), kind="involuntary"),  # not a positive
        spell(5),
    ]
    rows = by_id(build_rows(SNAP, spells, {}, [], [], labelled=True))
    assert {e: r.label for e, r in rows.items()} == {2: 1, 3: 0, 4: 0, 5: 0}
    unlabelled = build_rows(SNAP, spells, {}, [], [], labelled=False)
    assert all(r.label is None for r in unlabelled)


def test_feature_values_from_ports() -> None:
    spells = [
        spell(1, manager=None, hired=date(2015, 1, 1)),  # the manager
        spell(2, hired=date(2023, 3, 10)),
        spell(3, hired=date(2024, 11, 20)),
        spell(4, left=date(2025, 1, 15), kind="voluntary"),  # left the team in the window
        spell(5, left=date(2023, 1, 15), kind="voluntary"),  # left before the window
    ]
    pay = {2: PayFeatureDTO(2, 0.93, 14)}
    absences = [
        MonthlyAbsenceDTO(2, date(2024, 5, 1), Decimal(1), Decimal(2)),  # in the window
        MonthlyAbsenceDTO(2, date(2025, 4, 1), Decimal(0), Decimal(1)),  # in the window
        MonthlyAbsenceDTO(2, date(2024, 4, 1), Decimal(0), Decimal(9)),  # before it
        MonthlyAbsenceDTO(2, date(2025, 5, 1), Decimal(0), Decimal(9)),  # snapshot month
        MonthlyAbsenceDTO(3, date(2025, 1, 1), Decimal(0), Decimal(1)),
    ]
    ratings = [(2, date(2024, 6, 30), 2), (2, date(2024, 12, 31), 4), (2, date(2025, 6, 30), 1)]
    rows = by_id(build_rows(SNAP, spells, pay, absences, ratings, labelled=True))
    r2 = rows[2]
    assert value(r2, "tenure_months") == 26  # March 2023 to May 2025
    assert value(r2, "months_since_pay_change") == 14
    assert value(r2, "compa_ratio") == 0.93
    assert value(r2, "last_rating") == 4  # latest cycle ended on or before the snapshot
    # 3 unplanned days over 2 recorded months, scaled to a year.
    assert value(r2, "unplanned_absence_days_12m") == pytest.approx(18.0)
    assert value(r2, "manager_span") == 2  # people 2 and 3 report to 1 today
    assert value(r2, "team_leaver_rate_12m") == pytest.approx(1 / 3)  # 1 leaver, team of 2
    r3 = rows[3]
    assert value(r3, "months_since_pay_change") is None  # no pay data: imputed later
    assert value(r3, "last_rating") is None
    assert value(r3, "unplanned_absence_days_12m") == 12.0
    assert value(rows[1], "manager_span") == 0  # no manager


def test_no_absence_record_in_window_is_missing_not_zero() -> None:
    rows = build_rows(SNAP, [spell(2)], {}, [], [], labelled=True)
    assert value(rows[0], "unplanned_absence_days_12m") is None
