"""Shared synthetic data for the attrition tests (MODULE3_PLAN.md section 3.3).

``tests/analytics/fakes.py`` plants a weak exit rule: even the true hidden hazard ranks
leavers with an AUC of only about 0.6 there. So the end-to-end tests also use
``ClearSignalWorkforce``: the same simulated company with stronger planted coefficients.
Both are synthetic. Neither says anything about real people.
"""

from __future__ import annotations

import functools
import math
from datetime import date, timedelta

from app.modules.analytics.attrition.features import Row, snapshot_dates
from app.modules.analytics.attrition.service import Sources, collect_rows
from app.modules.analytics.domain import months_between
from tests.analytics.fakes import (
    DEPARTMENTS,
    GRADE_MIDPOINT,
    TINY_DEPARTMENT,
    TODAY,
    FakePorts,
    Person,
    SyntheticWorkforce,
)

# Planted signs, in FEATURES order. ``None``: the rule does not use the feature.
PLANTED_SIGNS: dict[str, int | None] = {
    "tenure_months": -1,  # the first year carries extra risk
    "months_since_pay_change": 1,
    "compa_ratio": -1,
    "last_rating": -1,
    "unplanned_absence_days_12m": 1,
    "manager_span": None,
    "team_leaver_rate_12m": None,
}


class ClearSignalWorkforce(SyntheticWorkforce):
    """The fake company with a stronger hidden exit rule and an optional size factor."""

    def __init__(self, *, seed: int = 3411, scale: int = 1) -> None:
        self._scale = scale
        super().__init__(seed=seed)

    def _monthly_exit_chance(self, p: Person, d: date) -> float:
        tenure = months_between(p.hire_date, d)
        since_raise = months_between(p.last_change_on(d), d)
        compa = float(p.base_on(d) / GRADE_MIDPOINT[p.pay_grade])
        x = (
            -5.6
            + 1.6 * (tenure < 12)
            + 0.06 * min(since_raise, 36)
            - 6.0 * (compa - 1.0)
            - 0.8 * (p.rating_base - 3)
            + 30.0 * (p.absence_p - 0.03)
        )
        return 1 / (1 + math.exp(-x))

    def _build_initial(self) -> None:
        if self._scale == 1:
            super()._build_initial()
            return
        rng = self._rng
        ceo: int | None = None
        for dept, _name, _code, size in DEPARTMENTS:
            if dept != TINY_DEPARTMENT:
                size *= self._scale
            hired = self.start - timedelta(days=rng.randint(900, 3650))
            head = self._new_person(dept, ceo, hired, grade="G5", exempt=True)
            ceo = ceo or head.id
            self.heads[dept] = head.id
            for _ in range(max(0, size - 1) // 15):
                lead_hired = self.start - timedelta(days=rng.randint(400, 3000))
                lead = self._new_person(dept, head.id, lead_hired, grade="G4", exempt=True)
                self.leads.setdefault(dept, []).append(lead.id)
            for _ in range(size - 1 - len(self.leads.get(dept, []))):
                hired = self.start - timedelta(days=rng.randint(1, 3650))
                self._new_person(dept, self._manager_for(dept), hired)


@functools.cache
def default_workforce() -> SyntheticWorkforce:
    return SyntheticWorkforce()


@functools.cache
def clear_workforce(scale: int = 1) -> ClearSignalWorkforce:
    return ClearSignalWorkforce(scale=scale)


def sources(fp: FakePorts) -> Sources:
    return Sources(
        fp.core_hr, fp.employment_history, fp.absence, fp.payroll_aggregates, fp.performance_facts
    )


def training_rows(wf: SyntheticWorkforce) -> list[Row]:
    return collect_rows(sources(FakePorts(wf)), snapshot_dates(TODAY), TODAY, labelled=True)


# --- sanity checks on the data itself -------------------------------------------------


def test_default_fakes_have_at_least_50_voluntary_leaver_rows() -> None:
    rows = training_rows(default_workforce())
    assert sum(r.label or 0 for r in rows) >= 50


def test_clear_signal_company_has_enough_leavers_and_a_normal_size() -> None:
    wf = clear_workforce()
    rows = training_rows(wf)
    assert sum(r.label or 0 for r in rows) >= 50
    assert 150 <= len(wf.employed_on(TODAY)) <= 320
