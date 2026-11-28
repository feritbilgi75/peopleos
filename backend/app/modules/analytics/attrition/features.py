"""Module 3 attrition prediction: pure feature building (MODULE3_PLAN.md section 3.3).

Seven job-related features per person, measured at a snapshot date. The input is plain
port DTOs; this file reads no database and imports no framework.

Protected attributes (age, gender, nationality, health and so on) never become a
feature. ``guard_features`` enforces this at import time and again before each training.
Tenure can still correlate with age, and absence with health or caring duties. The model
card says so, and a human reviews every score before any action.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from app.modules.analytics.domain import PROTECTED_ATTRIBUTES, add_months, months_between
from app.modules.core_hr.ports import EmploymentSpellDTO, MonthlyAbsenceDTO, PayFeatureDTO

FEATURES: tuple[str, ...] = (
    "tenure_months",
    "months_since_pay_change",
    "compa_ratio",
    "last_rating",
    "unplanned_absence_days_12m",
    "manager_span",
    "team_leaver_rate_12m",
)

LABELS: dict[str, str] = {
    "tenure_months": "Months in the company",
    "months_since_pay_change": "Months since the last pay change",
    "compa_ratio": "Pay compared with the grade midpoint",
    "last_rating": "Last performance rating",
    "unplanned_absence_days_12m": "Unplanned absence days per year, last 12 months",
    "manager_span": "Number of people reporting to the same manager",
    "team_leaver_rate_12m": "Share of the team who left in the last 12 months",
}

HORIZON_MONTHS = 12  # label: voluntary exit within this many months after the snapshot
SNAPSHOT_MONTHS_AGO = (36, 30, 24, 18, 12)


class ProtectedFeature(ValueError):
    pass


def _tokens(name: str) -> list[str]:
    return [t for t in name.lower().replace("-", "_").split("_") if t]


def guard_features(names: Iterable[str]) -> None:
    """Raise when any name contains a protected attribute as a whole word sequence.

    Token matching catches ``employee_age_years`` but not ``manager_span`` (which holds
    the letters "age" inside another word).
    """
    for name in names:
        tokens = _tokens(name)
        for attr in PROTECTED_ATTRIBUTES:
            want = _tokens(attr)
            for i in range(len(tokens) - len(want) + 1):
                if tokens[i : i + len(want)] == want:
                    raise ProtectedFeature(f"protected attribute in feature name: {name}")


guard_features(FEATURES)


@dataclass(frozen=True)
class Row:
    employee_id: int
    snapshot: date
    values: tuple[float | None, ...]  # in FEATURES order; None = missing
    label: int | None  # 1 voluntary exit within the horizon, 0 otherwise, None for today


def snapshot_dates(today: date) -> list[date]:
    """First day of the month, 36, 30, 24, 18 and 12 months before today."""
    first = today.replace(day=1)
    return [add_months(first, -m) for m in SNAPSHOT_MONTHS_AGO]


def _active(s: EmploymentSpellDTO, d: date) -> bool:
    return s.hire_date <= d and (s.termination_date is None or s.termination_date > d)


def _label(s: EmploymentSpellDTO, d: date) -> int:
    end = add_months(d, HORIZON_MONTHS)
    left = s.termination_date
    return int(s.termination_type == "voluntary" and left is not None and d < left <= end)


def build_rows(
    snapshot: date,
    spells: Sequence[EmploymentSpellDTO],
    pay: Mapping[int, PayFeatureDTO],
    absences: Sequence[MonthlyAbsenceDTO],
    ratings: Sequence[tuple[int, date, int]],
    *,
    labelled: bool,
) -> list[Row]:
    """One row per person employed on ``snapshot``.

    ``ratings`` holds ``(employee_id, cycle_end, rating)``.

    Absence uses the 12 whole months before the snapshot. It is scaled to 12 months over
    the months with an absence record, so a new joiner is not "low absence" only because
    they were not there yet. No record in the window: missing.

    The team is the people with the same manager. The team leaver rate is
    ``leavers in the window / (team today + those leavers)``, so it stays in 0..1.
    """
    active = [s for s in spells if _active(s, snapshot)]
    window_start = add_months(snapshot, -12)

    absence: dict[int, float] = defaultdict(float)
    absence_months: dict[int, int] = defaultdict(int)
    for a in absences:
        if window_start <= a.month < snapshot:
            absence[a.employee_id] += float(a.unplanned_days)
            absence_months[a.employee_id] += 1

    last_rating: dict[int, tuple[date, int]] = {}
    for employee_id, cycle_end, rating in ratings:
        if cycle_end <= snapshot:
            seen = last_rating.get(employee_id)
            if seen is None or cycle_end > seen[0]:
                last_rating[employee_id] = (cycle_end, rating)

    span: dict[int, int] = defaultdict(int)
    for s in active:
        if s.manager_id is not None:
            span[s.manager_id] += 1
    team_leavers: dict[int, int] = defaultdict(int)
    for s in spells:
        left = s.termination_date
        if s.manager_id is not None and left is not None and window_start <= left <= snapshot:
            team_leavers[s.manager_id] += 1

    rows: list[Row] = []
    for s in sorted(active, key=lambda s: s.employee_id):
        p = pay.get(s.employee_id)
        team = span[s.manager_id] if s.manager_id is not None else 0
        leavers = team_leavers[s.manager_id] if s.manager_id is not None else 0
        rated = last_rating.get(s.employee_id)
        months = absence_months[s.employee_id]
        values: tuple[float | None, ...] = (
            float(months_between(s.hire_date, snapshot)),
            None if p is None else float(p.months_since_pay_change),
            None if p is None else float(p.compa_ratio),
            None if rated is None else float(rated[1]),
            absence[s.employee_id] * 12 / months if months else None,
            float(team),
            leavers / (team + leavers) if team + leavers else 0.0,
        )
        rows.append(Row(s.employee_id, snapshot, values, _label(s, snapshot) if labelled else None))
    return rows
