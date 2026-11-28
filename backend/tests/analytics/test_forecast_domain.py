"""Pure forecast and staffing formulas (MODULE3_PLAN.md section 3.2), checked by hand."""

from __future__ import annotations

import itertools
import math
import random

import pytest

from app.modules.analytics.planning import forecast as fc
from app.modules.analytics.planning import staffing as st

# --- Moving average ---------------------------------------------------------------------------


def test_moving_average_forecast_is_mean_of_last_three() -> None:
    series = [float(v) for v in range(10, 34)]  # 10 .. 33; last three: 31, 32, 33
    assert fc.moving_average_forecast(series, 4) == [32.0, 32.0, 32.0, 32.0]


def test_moving_average_residuals_are_one_step_errors() -> None:
    # t=3: 10-10 = 0; t=4: 16-10 = 6; t=5: 10-(10+10+16)/3 = -2
    assert fc.moving_average_residuals([10, 10, 10, 10, 16, 10]) == pytest.approx([0, 6, -2])


# --- Holt -------------------------------------------------------------------------------------


def test_holt_run_matches_hand_calculation() -> None:
    # y = 10, 12, 11, 15 with alpha = beta = 0.5. l0 = 10, b0 = 2.
    # t=1: expected 12 -> l 12,    b 2
    # t=2: expected 14, error -3 -> l 12.5,   b 1.25
    # t=3: expected 13.75, error 1.25 -> l 14.375, b 1.5625
    fit = fc.holt_run([10, 12, 11, 15], 0.5, 0.5)
    assert fit.residuals == pytest.approx((-3.0, 1.25))
    assert fit.sse == pytest.approx(10.5625)
    assert fit.level == pytest.approx(14.375) and fit.trend == pytest.approx(1.5625)
    assert fc.holt_forecast(fit, 2) == pytest.approx([15.9375, 17.5])


def test_holt_recovers_linear_trend_exactly() -> None:
    series = [100 + 2.5 * t for t in range(30)]  # slope 2.5 per month
    fit = fc.holt_fit(series)
    assert fit.sse == pytest.approx(0, abs=1e-9)
    expected = [100 + 2.5 * (29 + h) for h in range(1, 7)]
    assert fc.holt_forecast(fit, 6) == pytest.approx(expected, rel=1e-9)
    result = fc.forecast(series, 6, "holt")
    assert [p.value for p in result.points] == pytest.approx(expected, rel=1e-9)
    # within 1% of the known trend (plan acceptance), and a flat interval: no noise
    assert all(abs(p.value - e) / e < 0.01 for p, e in zip(result.points, expected, strict=True))
    assert result.sigma == pytest.approx(0, abs=1e-9)


def test_holt_grid_search_is_deterministic() -> None:
    rng = random.Random(7)
    series = [200 + 1.5 * t + rng.uniform(-4, 4) for t in range(36)]
    first = fc.holt_fit(series)
    assert fc.holt_fit(series) == first
    assert first.alpha in fc.GRID and first.beta in fc.GRID
    # exhaustive check: no grid pair beats the winner
    best = min(fc.holt_run(series, a, b).sse for a in fc.GRID for b in fc.GRID)
    assert first.sse == best
    # on an exact line every pair ties; the first grid pair wins
    line = fc.holt_fit([50 + t for t in range(20)])
    assert (line.alpha, line.beta) == (0.1, 0.1)


# --- Accuracy ---------------------------------------------------------------------------------


def test_mape_on_known_values() -> None:
    # |100-90|/100 = 0.1 and |200-220|/200 = 0.1 -> 10 %
    result = fc.mape([100, 200], [90, 220])
    assert result.value == pytest.approx(10.0)
    assert (result.used, result.skipped_zero, result.reason) == (2, 0, None)


def test_mape_skips_zero_actuals_with_reason() -> None:
    # errors 0.1, 0.1, (skipped), 0.0 -> mean 0.0667 -> 6.667 %
    result = fc.mape([100, 200, 0, 50], [110, 180, 5, 50])
    assert result.value == pytest.approx(20 / 3)
    assert (result.used, result.skipped_zero) == (3, 1)
    assert result.reason is not None and "zero" in result.reason
    none = fc.mape([0, 0], [1, 2])
    assert none.value is None and none.used == 0 and none.reason


def test_holdout_mape_is_scored_on_the_last_six_months_only() -> None:
    # 30 flat months at 100, then six months at 110. Moving average fitted on the first
    # 30 months predicts 100 for all six: error 10/110 each -> 9.0909 %.
    series = [100.0] * 30 + [110.0] * 6
    report = fc.forecast(series, 3).reports[fc.MOVING_AVERAGE]
    assert report.mape.value == pytest.approx(10 / 110 * 100)
    assert report.mape.used == 6


# --- Interval, method choice, edge cases ---------------------------------------------------------


def test_interval_widens_with_horizon() -> None:
    rng = random.Random(3)
    series = [1000 + 3 * t + rng.uniform(-20, 20) for t in range(36)]
    result = fc.forecast(series, 12, "holt")
    assert result.sigma > 0
    half = [(p.upper - p.lower) / 2 for p in result.points]
    assert all(b > a for a, b in itertools.pairwise(half))
    for p in result.points:  # half width = 1.96 * sigma * sqrt(h)
        assert (p.upper - p.value) == pytest.approx(1.96 * result.sigma * math.sqrt(p.step))
        assert p.lower < p.value < p.upper


def test_interval_and_values_never_go_below_zero() -> None:
    series = [max(60 - 4 * t, 0) + (t % 2) for t in range(20)]
    result = fc.forecast([float(v) for v in series], 12, "holt")
    assert all(p.value >= 0 and p.lower >= 0 and p.upper >= p.value for p in result.points)


def test_auto_picks_lower_holdout_mape() -> None:
    trend = [100 + 4.0 * t for t in range(36)]
    result = fc.forecast(trend, 6)
    assert result.method == fc.HOLT
    assert result.reports[fc.HOLT].mape.value < result.reports[fc.MOVING_AVERAGE].mape.value
    # a seesaw has no trend: whichever method scored lower must be the one used
    seesaw = [100 + (8 if t % 2 else -8) for t in range(36)]
    r = fc.forecast([float(v) for v in seesaw], 6)
    ma, holt = (r.reports[m].mape.value for m in (fc.MOVING_AVERAGE, fc.HOLT))
    assert r.method == (fc.HOLT if holt < ma else fc.MOVING_AVERAGE)


def _report(method: str, value: float | None) -> fc.MethodReport:
    return fc.MethodReport(
        method, fc.Mape(value, 6 if value is not None else 0, 0, None), None, None
    )


@pytest.mark.parametrize(
    ("ma", "holt", "expected"),
    [
        (5.0, 2.0, fc.HOLT),
        (2.0, 5.0, fc.MOVING_AVERAGE),
        (3.0, 3.0, fc.MOVING_AVERAGE),  # tie: the simpler method
        (None, 4.0, fc.HOLT),
        (4.0, None, fc.MOVING_AVERAGE),
        (None, None, fc.MOVING_AVERAGE),
    ],
)
def test_choose_method_rules(ma: float | None, holt: float | None, expected: str) -> None:
    reports = {fc.MOVING_AVERAGE: _report(fc.MOVING_AVERAGE, ma), fc.HOLT: _report(fc.HOLT, holt)}
    assert fc.choose_method(reports) == expected


def test_explicit_method_is_respected_and_both_mapes_returned() -> None:
    series = [100 + 4.0 * t for t in range(36)]
    result = fc.forecast(series, 3, fc.MOVING_AVERAGE)
    assert result.method == fc.MOVING_AVERAGE and result.alpha is None
    assert set(result.reports) == {fc.MOVING_AVERAGE, fc.HOLT}
    assert result.reports[fc.HOLT].alpha in fc.GRID


@pytest.mark.parametrize("n", [0, 1, 11])
def test_short_history_is_refused(n: int) -> None:
    with pytest.raises(fc.InsufficientHistory):
        fc.forecast([10.0] * n, 3)


def test_twelve_months_is_enough() -> None:
    result = fc.forecast([10.0 + t for t in range(12)], 3)
    assert result.n_history == 12 and len(result.points) == 3


def test_zero_series_gives_zero_forecast_and_no_mape() -> None:
    result = fc.forecast([0.0] * 24, 4)
    assert [p.value for p in result.points] == [0, 0, 0, 0]
    assert all(r.mape.value is None and r.mape.reason for r in result.reports.values())
    assert result.method == fc.MOVING_AVERAGE and result.sigma == 0


@pytest.mark.parametrize("horizon", [0, 25, -1])
def test_horizon_outside_range_is_refused(horizon: int) -> None:
    with pytest.raises(ValueError, match="horizon"):
        fc.forecast([1.0] * 24, horizon)


def test_unknown_method_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown method"):
        fc.forecast([1.0] * 24, 3, "arima")


def test_missing_months_inside_are_interpolated_and_ends_are_cut() -> None:
    out = fc.fill_gaps([None, 1, None, 3, None, None, 6, None])
    assert out.values == pytest.approx([1, 2, 3, 4, 5, 6])
    assert out.first_index == 1 and out.filled == [2, 4, 5]
    with pytest.raises(fc.InsufficientHistory):
        fc.fill_gaps([None, None])
    assert fc.fill_gaps([5, 6]).filled == []


# --- Staffing formulas ------------------------------------------------------------------------


def test_staffing_gap_and_capacity_formulas() -> None:
    # 200 people in the last forecast month, 8 % growth objective
    required = st.required_headcount(200, 8)
    assert required == pytest.approx(216.0)
    assert st.staffing_gap(required, 200) == pytest.approx(16.0)
    assert st.staffing_gap(st.required_headcount(200, -10), 200) == pytest.approx(-20.0)
    # 190 FTE, 5 % unplanned absence: 190 * 160 * 0.95
    assert st.capacity_hours(190, 5) == pytest.approx(28880.0)


def test_personnel_cost_applies_raise_from_its_month_only() -> None:
    # 190 FTE * 50,000 per FTE = 9,500,000; a 10 % raise from month 4 on
    assert st.personnel_cost(190, 50_000, 10, 3, 4) == pytest.approx(9_500_000)
    assert st.personnel_cost(190, 50_000, 10, 4, 4) == pytest.approx(10_450_000)
    assert st.personnel_cost(190, 50_000, 10, 12, 4) == pytest.approx(10_450_000)


def test_plan_builds_one_row_per_forecast_month() -> None:
    plan = st.plan(
        [100, 101, 102, 103],
        [95, 96, 97, 98],
        growth_pct=10,
        absenteeism_pct=4,
        cost_per_fte=1000,
        raise_pct=5,
        raise_month=3,
    )
    assert plan.required_headcount == pytest.approx(113.3)
    assert plan.staffing_gap == pytest.approx(10.3)
    assert plan.capacity_hours == pytest.approx(tuple(f * 160 * 0.96 for f in (95, 96, 97, 98)))
    assert plan.personnel_cost == pytest.approx((95000, 96000, 97 * 1050, 98 * 1050))
    hidden = st.plan(
        [1.0],
        [1.0],
        growth_pct=0,
        absenteeism_pct=0,
        cost_per_fte=None,
        raise_pct=0,
        raise_month=1,
    )
    assert hidden.personnel_cost is None


@pytest.mark.parametrize(
    ("growth", "raise_pct", "month"),
    [(-51, 0, 1), (101, 0, 1), (0, -1, 1), (0, 30.5, 1), (0, 5, 0), (0, 5, 13)],
)
def test_objective_validation(growth: float, raise_pct: float, month: int) -> None:
    with pytest.raises(ValueError):
        st.validate_objective(growth, raise_pct, month, 12)
    st.validate_objective(-50, 0, 1, 12)
    st.validate_objective(100, 30, 12, 12)
