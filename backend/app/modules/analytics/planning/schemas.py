"""Module 3 planning: request and response models (presentation).

Range checks here give the 422 for plain input errors. Cross-field and data-dependent
rules (horizon against raise month, small departments, history length) live in the service.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.analytics.planning import scenario as sc
from app.modules.analytics.planning.service import ForecastParams

Target = Literal["headcount", "fte", "labour_cost"]
Method = Literal["auto", "moving_average", "holt"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Forecast ---------------------------------------------------------------------------------


class ForecastIn(Strict):
    target: Target
    department_id: int | None = Field(None, ge=1, description="Omit for the whole company")
    horizon: int = Field(12, ge=1, le=24, description="Months to forecast")
    method: Method = "auto"
    growth_pct: float = Field(0, ge=-50, le=100, description="Business objective: growth in %")
    raise_pct: float = Field(0, ge=0, le=30, description="Pay raise in %")
    raise_month: int = Field(1, ge=1, le=24, description="Forecast month the raise starts in")

    def params(self) -> ForecastParams:
        return ForecastParams(
            self.target,
            self.department_id,
            self.horizon,
            self.method,
            self.growth_pct,
            self.raise_pct,
            self.raise_month,
        )


class ForecastSaveIn(ForecastIn):
    name: str = Field(min_length=1, max_length=120)


class HistoryPointOut(BaseModel):
    month: str  # YYYY-MM
    value: float
    filled: bool  # a missing month, filled by straight-line interpolation


class ForecastPointOut(BaseModel):
    month: str
    value: float
    lower: float
    upper: float


class MapeOut(BaseModel):
    value: float | None
    used: int
    skipped_zero: int
    reason: str | None


class FitOut(BaseModel):
    alpha: float | None
    beta: float | None
    sigma: float
    holdout_months: int
    n_history: int


class MonthHoursOut(BaseModel):
    month: str
    hours: float


class MonthValueOut(BaseModel):
    month: str
    value: float


class PlanningOut(BaseModel):
    growth_pct: float
    forecast_headcount_end: float
    required_headcount: float
    staffing_gap: float
    absenteeism_pct: float
    capacity_hours: list[MonthHoursOut]
    personnel_cost: list[MonthValueOut] | None  # null without analytics:cost:read


class ForecastOut(BaseModel):
    target: str
    department_id: int | None
    horizon: int
    method: str  # the method behind the forecast line
    requested_method: str
    as_of: str  # last history month
    history: list[HistoryPointOut]
    forecast: list[ForecastPointOut]
    mape: dict[str, MapeOut]
    fit: FitOut
    interval_note: str
    filled_months: list[str]
    planning: PlanningOut
    notes: list[str]
    data_label: str


class SavedForecastOut(ForecastOut):
    id: int
    name: str
    created_at: datetime
    created_by_user_id: int
    already_saved: bool = Field(
        False, description="True when the same forecast was saved before; no new run was added"
    )


class ForecastListItemOut(BaseModel):
    id: int
    name: str
    target: str
    department_id: int | None
    method: str
    horizon: int
    created_at: datetime
    created_by_user_id: int
    mape: dict[str, MapeOut]


# --- Scenarios --------------------------------------------------------------------------------


class HirePlanIn(Strict):
    department_id: int = Field(ge=1)
    month: int = Field(ge=1, le=12)
    count: int = Field(ge=1, le=sc.HIRE_COUNT_MAX)
    annual_cost_per_hire: float = Field(gt=0, le=sc.COST_PER_HIRE_MAX)


class RestructuringIn(Strict):
    from_department_id: int = Field(ge=1)
    to_department_id: int | None = Field(None, ge=1)
    positions_removed: int = Field(0, ge=0, le=100_000)
    month: int = Field(ge=1, le=12)
    severance_months: int = Field(0, ge=0, le=sc.SEVERANCE_MAX_MONTHS)


class CompensationIn(Strict):
    percent: float = Field(ge=0, le=sc.RAISE_MAX_PCT)
    scope: Literal["all", "department", "pay_grade"]
    scope_value: str | None = Field(None, max_length=40)
    month: int = Field(ge=1, le=12)

    @model_validator(mode="after")
    def _scope_value_matches_scope(self) -> Self:
        if self.scope == "all" and self.scope_value is not None:
            raise ValueError("scope_value must be empty when scope is all")
        if self.scope != "all" and not self.scope_value:
            raise ValueError("scope_value is required for this scope")
        return self


class LeversIn(Strict):
    hiring: list[HirePlanIn] = Field(default_factory=list, max_length=sc.MAX_ROWS)
    restructuring: list[RestructuringIn] = Field(default_factory=list, max_length=sc.MAX_ROWS)
    compensation: list[CompensationIn] = Field(default_factory=list, max_length=sc.MAX_ROWS)

    def levers(self) -> sc.Levers:
        return sc.Levers(
            hiring=tuple(
                sc.HirePlan(h.department_id, h.month, h.count, h.annual_cost_per_hire)
                for h in self.hiring
            ),
            restructuring=tuple(
                sc.Restructuring(
                    r.from_department_id,
                    r.to_department_id,
                    r.positions_removed,
                    r.month,
                    r.severance_months,
                )
                for r in self.restructuring
            ),
            raises=tuple(
                sc.Raise(c.percent, c.scope, c.scope_value, c.month) for c in self.compensation
            ),
        )


class SimulateIn(Strict):
    levers: LeversIn


class ScenarioIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    levers: LeversIn


class SeriesPointOut(BaseModel):
    month: str
    headcount: float
    fte: float
    cost: float
    capacity_hours: float
    one_off_cost: float


class TotalsOut(BaseModel):
    headcount_end: float
    fte_end: float
    cost_month_12: float
    cost_12_months: float
    capacity_12_months: float
    one_off_total: float


class ScenarioRunOut(BaseModel):
    series: list[SeriesPointOut]
    totals: TotalsOut


class StartOut(BaseModel):
    headcount: int
    fte: float
    monthly_cost: float


class DepartmentResultOut(BaseModel):
    department_id: int
    name: str
    suppressed: bool  # fewer than k people, or hidden to protect one
    start_headcount: int | None
    start_monthly_cost: float | None
    turnover_pct: float | None
    absenteeism_pct: float | None
    baseline_end_headcount: float | None
    scenario_end_headcount: float | None
    baseline_end_cost: float | None
    scenario_end_cost: float | None


class EventOut(BaseModel):
    month: str
    kind: str
    department_id: int | None
    detail: dict[str, Any] | None


class ScenarioResultOut(BaseModel):
    first_month: str
    start: StartOut
    baseline: ScenarioRunOut
    scenario: ScenarioRunOut
    deltas: TotalsOut
    departments: list[DepartmentResultOut]
    events: list[EventOut]
    warnings: list[str]
    assumptions: list[str]


class ScenarioOut(BaseModel):
    id: int
    name: str
    levers: LeversIn
    result: ScenarioResultOut
    as_of: date
    owner_user_id: int
    owner_name: str | None
    created_at: datetime
    updated_at: datetime
    can_edit: bool  # the caller is the owner or an HR admin


class ScenarioListItemOut(BaseModel):
    id: int
    name: str
    as_of: date
    owner_user_id: int
    owner_name: str | None
    updated_at: datetime
    can_edit: bool
    lever_kinds: list[str]
    headcount_delta: float  # year-end, against the baseline
    cost_delta: float  # over 12 months, against the baseline


class ComparisonColumnOut(BaseModel):
    id: int
    name: str
    as_of: date
    headcount_end: float
    headcount_delta: float
    cost_12_months: float
    cost_delta: float
    capacity_12_months: float
    capacity_delta: float
    series: list[SeriesPointOut]


class ComparisonOut(BaseModel):
    same_as_of: bool
    columns: list[ComparisonColumnOut]
