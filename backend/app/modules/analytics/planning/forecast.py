"""Module 3 planning: pure forecasting (standard library only; MODULE3_PLAN.md section 3.2).

Two explainable methods:

* Moving average (baseline): every future month is the mean of the last three months.
* Holt linear trend: ``level`` and ``trend`` are updated each month, the forecast is
  ``level + h * trend``. ``alpha`` and ``beta`` come from a fixed grid, 0.1 to 0.9 in
  steps of 0.1. The pair with the lowest one-step squared error on the fitted part wins;
  on a tie the first pair in grid order wins, so the search is deterministic.

Accuracy comes from a hold-out test: the last six months are hidden, the model is fitted on
the rest, and ``MAPE = mean(|y - yhat| / |y|) * 100`` is taken over the hidden months.
Months where the actual value is zero are skipped, and the result says so.

The interval is ``yhat +/- 1.96 * sigma * sqrt(h)``. ``sigma`` is the sample standard
deviation of the one-step residuals. It is an approximate 95% range and not a guarantee.
All counts and costs are non-negative, so values and bounds are floored at zero.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

MIN_HISTORY: Final = 12
MAX_HORIZON: Final = 24
HOLDOUT: Final = 6
MA_WINDOW: Final = 3
Z95: Final = 1.96
TIE_MARGIN: Final = 1e-9
GRID: Final = tuple(round(0.1 * i, 1) for i in range(1, 10))
MOVING_AVERAGE: Final = "moving_average"
HOLT: Final = "holt"
AUTO: Final = "auto"
METHODS: Final = (MOVING_AVERAGE, HOLT)


class InsufficientHistory(ValueError):
    """Fewer than ``MIN_HISTORY`` usable months."""


@dataclass(frozen=True)
class GapFill:
    values: list[float]
    first_index: int  # index in the input of ``values[0]`` (leading missing months are cut)
    filled: list[int]  # input indexes of months that were missing and are interpolated


def fill_gaps(values: Sequence[float | None]) -> GapFill:
    """Cut missing months at both ends, interpolate linearly across missing months inside.

    A missing month at the start or end carries no information to interpolate from, so it
    is dropped instead of invented. Raises ``InsufficientHistory`` when nothing is left.
    """
    known = [i for i, v in enumerate(values) if v is not None]
    if not known:
        raise InsufficientHistory("No history.")
    first, last = known[0], known[-1]
    out: list[float] = []
    filled: list[int] = []
    for i in range(first, last + 1):
        v = values[i]
        if v is not None:
            out.append(float(v))
            continue
        lo = max(j for j in known if j < i)
        hi = min(j for j in known if j > i)
        lo_v, hi_v = float(values[lo]), float(values[hi])  # type: ignore[arg-type]
        out.append(lo_v + (hi_v - lo_v) * (i - lo) / (hi - lo))
        filled.append(i)
    return GapFill(out, first, filled)


# --- Moving average ---------------------------------------------------------------------------


def moving_average_forecast(
    series: Sequence[float], horizon: int, window: int = MA_WINDOW
) -> list[float]:
    """``yhat(t+h) = mean(y(t-2), y(t-1), y(t))`` for every ``h``."""
    base = statistics.fmean(series[-window:])
    return [base] * horizon


def moving_average_residuals(series: Sequence[float], window: int = MA_WINDOW) -> list[float]:
    """One-step errors ``y(t) - mean(y(t-3..t-1))`` for ``t >= window``."""
    return [
        series[t] - statistics.fmean(series[t - window : t]) for t in range(window, len(series))
    ]


# --- Holt linear trend ------------------------------------------------------------------------


@dataclass(frozen=True)
class HoltFit:
    alpha: float
    beta: float
    level: float
    trend: float
    residuals: tuple[float, ...]
    sse: float


def holt_run(series: Sequence[float], alpha: float, beta: float) -> HoltFit:
    """Run Holt over ``series``. Start: ``l(0) = y(0)``, ``b(0) = y(1) - y(0)``.

    ``l(t) = alpha*y(t) + (1-alpha)*(l(t-1)+b(t-1))``, ``b(t) = beta*(l(t)-l(t-1)) +
    (1-beta)*b(t-1)``. The first one-step error is always zero by construction (the start
    values already pass through ``y(1)``), so errors are counted from ``t = 2``.
    """
    level = series[0]
    trend = series[1] - series[0]
    residuals: list[float] = []
    for t in range(1, len(series)):
        expected = level + trend
        if t >= 2:
            residuals.append(series[t] - expected)
        new_level = alpha * series[t] + (1 - alpha) * expected
        trend = beta * (new_level - level) + (1 - beta) * trend
        level = new_level
    return HoltFit(alpha, beta, level, trend, tuple(residuals), sum(e * e for e in residuals))


def holt_fit(series: Sequence[float]) -> HoltFit:
    """Grid search over ``alpha`` and ``beta``: lowest one-step squared error wins."""
    best: HoltFit | None = None
    for alpha in GRID:
        for beta in GRID:
            fit = holt_run(series, alpha, beta)
            # Equal errors differ by float noise; a relative margin keeps ties deterministic.
            if best is None or fit.sse < best.sse - TIE_MARGIN * max(1.0, best.sse):
                best = fit
    assert best is not None
    return best


def holt_forecast(fit: HoltFit, horizon: int) -> list[float]:
    """``yhat(t+h) = l(t) + h*b(t)``."""
    return [fit.level + h * fit.trend for h in range(1, horizon + 1)]


# --- Accuracy ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Mape:
    value: float | None  # percent; None when no month could be scored
    used: int
    skipped_zero: int
    reason: str | None


def mape(actual: Sequence[float], predicted: Sequence[float]) -> Mape:
    """``mean(|y - yhat| / |y|) * 100``. Zero actuals are skipped and counted."""
    if len(actual) != len(predicted):
        raise ValueError("actual and predicted must have the same length")
    errors = [abs(a - p) / abs(a) for a, p in zip(actual, predicted, strict=True) if a != 0]
    skipped = len(actual) - len(errors)
    if not errors:
        return Mape(None, 0, skipped, "All actual values in the hold-out are zero.")
    reason = f"{skipped} month(s) with a zero actual value were skipped." if skipped else None
    return Mape(statistics.fmean(errors) * 100, len(errors), skipped, reason)


# --- One entry point --------------------------------------------------------------------------


@dataclass(frozen=True)
class ForecastPoint:
    step: int  # 1 = first month after the history
    value: float
    lower: float
    upper: float


@dataclass(frozen=True)
class MethodReport:
    """How one method did on the hold-out. ``alpha`` and ``beta`` are the hold-out fit."""

    method: str
    mape: Mape
    alpha: float | None
    beta: float | None


@dataclass(frozen=True)
class ForecastResult:
    method: str  # the method behind ``points``
    points: tuple[ForecastPoint, ...]
    sigma: float
    alpha: float | None  # final fit on the whole series (Holt only)
    beta: float | None
    reports: dict[str, MethodReport]
    holdout: int
    n_history: int


def _holdout_report(method: str, train: Sequence[float], test: Sequence[float]) -> MethodReport:
    if method == MOVING_AVERAGE:
        predicted = moving_average_forecast(train, len(test))
        return MethodReport(method, mape(test, predicted), None, None)
    fit = holt_fit(train)
    return MethodReport(method, mape(test, holt_forecast(fit, len(test))), fit.alpha, fit.beta)


def choose_method(reports: dict[str, MethodReport]) -> str:
    """Lower hold-out MAPE wins. A method without a MAPE loses to one with a MAPE.
    A tie, or no MAPE at all, goes to the simpler moving average."""
    ma = reports[MOVING_AVERAGE].mape.value
    holt = reports[HOLT].mape.value
    if holt is None:
        return MOVING_AVERAGE
    if ma is None:
        return HOLT
    return HOLT if holt < ma else MOVING_AVERAGE


def forecast(
    series: Sequence[float], horizon: int, method: str = AUTO, holdout: int = HOLDOUT
) -> ForecastResult:
    """Forecast ``horizon`` months. ``method`` is ``auto``, ``moving_average`` or ``holt``.

    Both methods are scored on the hold-out first; ``auto`` then picks the better one.
    The returned forecast is fitted on the whole series.
    """
    if not 1 <= horizon <= MAX_HORIZON:
        raise ValueError(f"horizon must be between 1 and {MAX_HORIZON}")
    if method != AUTO and method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    if len(series) < MIN_HISTORY:
        raise InsufficientHistory(f"At least {MIN_HISTORY} months of history are needed.")

    train, test = series[:-holdout], series[-holdout:]
    reports = {m: _holdout_report(m, train, test) for m in METHODS}
    chosen = choose_method(reports) if method == AUTO else method

    alpha = beta = None
    if chosen == MOVING_AVERAGE:
        values = moving_average_forecast(series, horizon)
        residuals: Sequence[float] = moving_average_residuals(series)
    else:
        fit = holt_fit(series)
        values = holt_forecast(fit, horizon)
        residuals = fit.residuals
        alpha, beta = fit.alpha, fit.beta
    sigma = statistics.stdev(residuals) if len(residuals) >= 2 else 0.0

    points = []
    for h, value in enumerate(values, start=1):
        half = Z95 * sigma * math.sqrt(h)
        points.append(
            ForecastPoint(h, max(value, 0.0), max(value - half, 0.0), max(value + half, 0.0))
        )
    return ForecastResult(chosen, tuple(points), sigma, alpha, beta, reports, holdout, len(series))
