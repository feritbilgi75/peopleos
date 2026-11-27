# Module 3 implementation plan: People Analytics & Workforce Intelligence

Source: PDF §3.2.1–3.2.5. Deadline: 11 Dec 2026. Written on 28 Nov 2026.
The instructor asked on 27 Nov 2026 for all four modules to be built.
This plan covers Module 3 only. Modules 1 and 2 have their own plans.

## 1. Current state

Module 3 has no code today. Only architecture documents describe it.

| What exists | Where | Use for Module 3 |
|---|---|---|
| Catalogue entry, prefix `pa_`, k = 5 rule | `docs/architecture/MODULE_CATALOGUE.md`, ADR-004 | Table prefix and privacy rule |
| Requirements `FR-ANALYTICS-301..305` | `docs/requirements/REQUIREMENTS.md` | Status "Architecture only"; to be updated |
| Nav link to an "architecture only" page | `frontend/src/app/navigation.ts` (`/modules/analytics`) | Replace with real pages |
| Core HR port: employees, departments, current pay, leave balances | `backend/app/modules/core_hr/ports.py` | Headcount and cost today |
| Skills port: skills, levels 1–5, courses | `backend/app/modules/talent/ports.py` | Skill supply |
| Role requirements and weighted scoring | `xp_role_requirement`, `experience/decision/scoring.py` | Skill demand; scoring is Module 4 code |
| Minimum group size setting (5) | `app/core/config.py` `survey_min_group_size` | Same rule for analytics |
| Seed: 240 employees, 8 departments, seed 411; `--employees 5000` mode | `backend/app/seed.py` | Demo and load data |

What the data cannot support today:

- No leavers. `hr_employee` has no status or termination date. Turnover and attrition need this.
- No absence history. Only yearly leave balances exist. Absenteeism needs dated absence records.
- No recruiting data. No requisitions or candidates. Recruitment performance needs them.
- No pay history. Only the current salary. Cost trends and "months since last raise" need history.
- No performance data. Productivity indicators need goals or ratings.
- No chart component in the frontend. No chart library in `package.json`.

Modules 1 and 2 must add these data. Section 8 lists the ports Module 3 needs from them.

## 2. Architecture

### 2.1 Package layout

New package `backend/app/modules/analytics`. It follows the existing layer rules.

| File | Layer | Content |
|---|---|---|
| `api.py` | Presentation | FastAPI routers under `/api/v1/analytics/...` |
| `service.py` | Application | Use cases. Reads ports, calls domain functions, writes `pa_` tables, writes audit |
| `domain.py` | Domain | Metric formulas, k = 5 suppression. Pure functions |
| `forecast.py` | Domain | Moving average, Holt linear, MAPE, intervals. Pure functions |
| `ml.py` | Domain | Logistic regression, standardisation, split, AUC. Pure Python |
| `scenario.py` | Domain | Scenario simulation. Pure functions |
| `skills.py` | Domain | Supply, demand, gaps, role coverage. Pure functions |
| `policy.py` | Domain | Resource policy: who sees which scope |
| `ports.py` | Domain | Module 3's own DTOs and its public read port |
| `models.py`, `repository.py` | Infrastructure | `pa_` ORM models and queries |

Domain files import no FastAPI, SQLAlchemy or Pydantic. The existing test
`test_domain_has_no_framework_imports` must cover the new domain files.

### 2.2 How data flows in

Module 3 only reads. It never writes to another module.

1. `container.Ports` gets new factories for the read ports in section 8.
2. `service.py` receives these ports. It never imports `hr_`, `ta_` or `xp_` models.
3. Domain functions get plain DTO lists and return plain results.
4. Results are returned, and some are stored in `pa_` tables.

The catalogue says Module 3 builds projections from events (CQRS). This plan
does not do that in the prototype. Reading through ports is simpler and fast
enough at 5,000 employees (section 9). Events stay the target design.
This change needs a short ADR (proposed ADR-012). The lead decides.

### 2.3 Own tables

All tables use the `pa_` prefix from ADR-004. No foreign keys to other modules.
`employee_id` and `department_id` are plain integers. Full list in section 5.

- `pa_metric_snapshot`: frozen monthly metric values. Forecast input stays reproducible.
- `pa_forecast_run`: a saved forecast with method, parameters, MAPE and points.
- `pa_model_run`: one trained attrition model with coefficients and test metrics.
- `pa_risk_score`: per-employee score of one model run.
- `pa_risk_review`: a human review note on one score.
- `pa_scenario`: a saved what-if scenario with parameters and result.

The catalogue also names `pa_skill_supply`. Skill numbers are cheap to compute live.
So this plan drops that table. The catalogue gets updated.

### 2.4 Privacy rules (all slices)

- Small groups: any aggregate cell with fewer than 5 people is suppressed.
  The API returns `{"suppressed": true, "value": null}` for that cell.
- Complementary suppression: if exactly one cell in a breakdown is hidden and a total is shown,
  the next smallest cell is hidden too. Otherwise subtraction reveals it.
- The threshold reuses `survey_min_group_size`. Config already rejects values below 5.
- No raw pay leaves Core HR. Module 3 asks for sums and ratios (section 8).
- Protected attributes never enter a model or a score. `analytics/domain.py` keeps its own copy
  of the list in `experience/decision/scoring.py`. Module boundaries forbid importing Module 4 domain code.
- Individual attrition scores are visible only with `attrition:read`. Each view is audited.
- Every denial writes `access.denied` and commits before raising, as in Module 4.

### 2.5 Scope by role

| Role | Dashboard scope | Pay-based numbers | Individual risk |
|---|---|---|---|
| Employee | None | No | No |
| Manager | Own reporting tree (`reports_of`), k = 5 | No | No |
| HR specialist | Whole company, k = 5 | Yes | No (department aggregates only) |
| HR admin | Whole company, k = 5 | Yes | Yes, with review note |
| System admin, auditor | None | No | No |

## 3. Vertical slices

Each slice ends with a working screen, tests and a passing acceptance check.
"Real data" means values computed from the seeded rows through ports. No hard-coded numbers.

### 3.1 HR analytics dashboard (PDF §3.2.1, FR-ANALYTICS-301)

**User story.** As an HR specialist, I see the main workforce indicators for the company or one department.
I see how each one moved over 12 months, so I can spot problems early.
As a manager, I see the same for my own reporting tree.

**Indicators and formulas.** Period P is a calendar month unless stated. `n` is the people count behind the value.

| Key | Formula | Source port |
|---|---|---|
| `headcount` | People employed on the last day of P: `hire_date ≤ d` and (`termination_date` is null or `> d`) | `EmploymentHistory` |
| `fte` | Sum of FTE on the last day of P. `full_time` = 1.0, `part_time` = 0.5. Contractors are excluded | `EmploymentHistory` |
| `turnover_rate` | Leavers in last 12 months ÷ average headcount × 100. Average = mean of 13 month-end headcounts | `EmploymentHistory` |
| `voluntary_turnover_rate` | Same, voluntary leavers only | `EmploymentHistory` |
| `absenteeism_rate` | Unplanned absence days ÷ scheduled working days × 100. Scheduled days = working days employed × FTE. Planned annual leave is not absence | `AbsenceRecords` |
| `time_to_fill_days` | Median days from requisition opened to filled, for requisitions filled in P | `RecruitingPipeline` |
| `offer_acceptance_rate` | Offers accepted ÷ offers made in P × 100 | `RecruitingPipeline` |
| `requisitions_open` | Open requisitions on the last day of P | `RecruitingPipeline` |
| `labour_cost_month` | Sum over employed people of `annual_base ÷ 12 × (1 + bonus_target_pct ÷ 100)`, using pay valid in P. Computed inside Core HR | `PayrollAggregates` |
| `labour_cost_per_fte` | `labour_cost_month ÷ fte` | derived |
| `goal_attainment_rate` | Goals completed ÷ goals due in P × 100. Shown as a productivity proxy, and labelled so | `PerformanceRecords` |
| `average_rating` | Mean of final review ratings (1–5) in the latest closed cycle | `PerformanceRecords` |

There is no revenue or output data in the system. So "productivity" is goal attainment and ratings.
The screen says this in plain words. No revenue-per-employee figure is invented.

**Tables.** `pa_metric_snapshot` (frozen month-end values). The dashboard itself computes live.

**API.**

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/analytics/indicators?department_id=&month=` | `analytics:read:team` or `analytics:read:all` | All indicators for one month, each with value, unit, `n`, `suppressed`, 12-point trend |
| `GET /api/v1/analytics/indicators/{key}/breakdown?by=department&month=` | same | One indicator per department, with complementary suppression |
| `POST /api/v1/analytics/snapshots` body `{month}` | `analytics:plan` | Freezes month-end values into `pa_metric_snapshot`. Idempotent per month |

**Policy.**

- `analytics:read:team`: scope is the caller's `reports_of(employee_id)`. Asking for any other department returns 403.
- `analytics:read:all`: any department or the whole company.
- Pay-based keys (`labour_cost_*`) need `analytics:cost:read` too. Without it they are left out, not zeroed.
- k = 5 applies to every value and every trend point.

**Audit events.** `analytics.cost_viewed` (scope, month; no values). `analytics.snapshot_created`. `access.denied`.

**Screens.** `/analytics` titled "Workforce indicators".
A filter row (department, month) sits above an indicator list. No KPI card grid.
Each row: name, value with unit, change against 12 months ago, a small SVG trend line, and `n`.
A suppressed value shows the text "Fewer than 5 people". The row links to `/analytics/indicators/:key`.
That page shows a 24-month line chart and a department bar chart.
Each chart has a caption, a one-sentence text summary and a "Show as table" switch.
The formula is shown under the chart in plain words.

**Validation and errors.** Unknown `key` → 404. Month in the future or before the first data month → 422.
Department outside scope → 403 plus audit. Empty scope → 200 with all cells suppressed.

**Acceptance.** With the 240-person seed, headcount for the current month equals the count of active rows.
Turnover equals a hand count from the seeded leavers. A manager with 3 reports sees only suppressed cells.

**Tests.**

- `test_headcount_counts_people_active_on_month_end`
- `test_turnover_rate_uses_average_of_13_month_end_headcounts`
- `test_absenteeism_excludes_planned_annual_leave`
- `test_time_to_fill_is_median_of_filled_requisitions`
- `test_labour_cost_matches_sum_from_core_hr_aggregate`
- `test_cells_below_five_people_are_suppressed`
- `test_complementary_suppression_hides_second_smallest_cell`
- `test_manager_sees_only_own_reporting_tree`
- `test_manager_asking_for_other_department_gets_403_and_audit`
- `test_cost_indicators_hidden_without_cost_permission`
- `test_employee_cannot_read_indicators`
- `test_snapshot_is_idempotent_per_month`
- Frontend: `IndicatorList shows suppressed text`, `chart has text summary and table view`

### 3.2 Workforce planning and forecasting (PDF §3.2.2, FR-ANALYTICS-302)

**User story.** As an HR specialist, I forecast headcount, capacity and personnel cost for the next 12 months.
I enter a business objective, such as 8% growth, and see the staffing gap.
I can see how accurate the method was on past data.

**Method.** Both methods are explainable and pure Python in `forecast.py`.

- Input series: 36 month-end values of `headcount`, `fte` or `labour_cost_month`. Built from ports or `pa_metric_snapshot`.
- Moving average (baseline): `ŷ(t+h) = mean(y(t-2), y(t-1), y(t))` for every h.
- Holt linear trend:
  - level `l(t) = α·y(t) + (1−α)·(l(t−1) + b(t−1))`
  - trend `b(t) = β·(l(t) − l(t−1)) + (1−β)·b(t−1)`
  - forecast `ŷ(t+h) = l(t) + h·b(t)`
  - start: `l(0) = y(0)`, `b(0) = y(1) − y(0)`
  - α and β come from a grid 0.1 to 0.9 in steps of 0.1. The pair with the lowest one-step squared error on the training part wins.
- Holdout: the last 6 months are hidden, the model is fitted on the rest.
  `MAPE = mean(|y − ŷ| ÷ |y|) × 100` over the 6 months.
- `method=auto` picks the method with the lower holdout MAPE. Both MAPEs are returned.
- Interval: `ŷ ± 1.96 · σ · √h`. σ is the standard deviation of one-step residuals.
  The screen calls it an "approximate 95% range". It is not a formal guarantee.
- Fewer than 12 months of history → 422 "not enough history".

**Derived planning numbers.**

- Required headcount: `forecast × (1 + growth_pct ÷ 100)` at the horizon end. Growth is the business objective input.
- Staffing gap: `required − forecast`. Positive means hires are needed.
- Capacity in hours: `fte_forecast × 160 × (1 − absenteeism_rate ÷ 100)`. 160 is a stated constant.
- Personnel cost: `fte_forecast × labour_cost_per_fte × (1 + raise_pct ÷ 100)` from the raise month on.

**Tables.** `pa_forecast_run`. Reads `pa_metric_snapshot` when frozen months exist.

**API.**

| Method and path | Permission | Notes |
|---|---|---|
| `POST /api/v1/analytics/forecasts/preview` | `analytics:read:all` | Body: `target` (headcount, fte, labour_cost), `department_id?`, `horizon` 1–24, `method` (auto, moving_average, holt), `growth_pct`, `raise_pct`, `raise_month`. Returns history, forecast, interval, MAPE per method. Not saved |
| `POST /api/v1/analytics/forecasts` | `analytics:plan` | Same body plus `name`. Saves the run |
| `GET /api/v1/analytics/forecasts` | `analytics:read:all` | List of saved runs |
| `GET /api/v1/analytics/forecasts/{id}` | `analytics:read:all` | One run |

**Policy.** Target `labour_cost` needs `analytics:cost:read`. A department with fewer than 5 people in any history month → 422 "group too small".

**Audit events.** `forecast.saved` (id, target, method). `analytics.cost_viewed` for cost targets. `access.denied`.

**Screens.** `/analytics/forecast`. Left: a short form for the inputs. Right: a line chart.
Solid line for history, dashed line for forecast, a shaded band for the range.
Below: a sentence like "Holt linear, holdout MAPE 2.4%. Moving average MAPE 3.9%."
Then a small table of planning numbers: required headcount, gap, capacity hours, cost.
Saved runs appear in a list under the form.

**Validation and errors.** Horizon outside 1–24 → 422. Negative growth below −50% or above 100% → 422.
`raise_pct` outside 0–30 → 422. Unknown department → 404. History too short → 422.

**Acceptance.** On a fixed synthetic series with known trend, Holt returns that trend within 1%.
The seeded company forecast shows both MAPE values and a band that widens with h.

**Tests.**

- `test_moving_average_forecast_is_mean_of_last_three`
- `test_holt_recovers_linear_trend_exactly`
- `test_holt_grid_search_is_deterministic`
- `test_mape_on_known_values`
- `test_mape_skips_zero_actuals_with_reason`
- `test_interval_widens_with_horizon`
- `test_auto_picks_lower_holdout_mape`
- `test_short_history_returns_422`
- `test_staffing_gap_and_capacity_formulas`
- `test_cost_forecast_requires_cost_permission`
- `test_small_department_forecast_is_refused`
- `test_saved_forecast_round_trips_and_is_audited`
