# Module 3 implementation plan: People Analytics & Workforce Intelligence

Source: PDF §3.2.1–3.2.5. Deadline: 11 Dec 2026. Written on 28 Nov 2026.
The instructor asked on 27 Nov 2026 for all four modules to be built.
This plan covers Module 3 only. Modules 1 and 2 have their own plans.

Status on 28 Nov 2026: Module 3 is built (`backend/app/modules/analytics`). Section 1 describes the state before the build and is kept as the starting point. The built state is in `PROJECT_STATUS.md` and `docs/requirements/REQUIREMENTS.md`.

## 1. Current state (before the build)

Module 3 had no code at the time of writing. Only architecture documents described it.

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

New package `backend/app/modules/analytics`. It copies the Module 4 shape: one sub-package per slice,
so work packages do not share files.

| Path | Layer | Content |
|---|---|---|
| `analytics/api.py` | Presentation | Mounts the sub-routers under `/api/v1/analytics` |
| `analytics/deps.py` | Presentation | Builds services from the container ports |
| `analytics/domain.py` | Domain | Shared: k = 5 suppression, month helpers, protected attribute list |
| `analytics/policy.py` | Domain | Scope rules: team, all, cost |
| `analytics/ports.py` | Domain | DTOs Module 3 exposes (none needed by others yet) |
| `analytics/models.py` | Infrastructure | All `pa_` ORM models, so one migration covers them |
| `analytics/dashboard/` | all layers | `api.py`, `service.py`, `metrics.py` (formulas) |
| `analytics/planning/` | all layers | `api.py`, `service.py`, `forecast.py`, `scenario.py`, `repository.py` |
| `analytics/attrition/` | all layers | `api.py`, `service.py`, `ml.py`, `features.py`, `repository.py` |
| `analytics/skills/` | all layers | `api.py`, `service.py`, `gaps.py`, `repository.py` |

`metrics.py`, `forecast.py`, `scenario.py`, `ml.py`, `features.py` and `gaps.py` are domain files.
They import no FastAPI, SQLAlchemy or Pydantic. Each one, plus `analytics.domain`, `analytics.policy`
and `analytics.ports`, is added to `DOMAIN_FILES` in `backend/tests/architecture/test_module_boundaries.py`.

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
- `pa_skill_target`: HR's target skill level and share per department.

The catalogue also names `pa_skill_supply`. Skill supply is cheap to compute live.
So this plan drops that table and adds `pa_skill_target`. The catalogue gets updated.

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
| `fte` | Sum of FTE on the last day of P. `full_time` = 1.0, `part_time` = 0.5, `contractor` = 1.0 (one rule for the HRIS, the organisation headcount and this indicator) | `EmploymentHistory` |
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

### 3.3 Retention and attrition prediction (PDF §3.2.3, FR-ANALYTICS-303)

**User story.** As an HR admin, I train a model on past leavers and see how well it predicts.
I see which departments carry more risk. For one person, I see the score and why.
I record my own judgement before anyone acts. The model never acts on its own.

**Model.** Logistic regression in pure Python (`ml.py`). No numpy, no scikit-learn.

- Features, all job-related, measured at a snapshot date:
  1. `tenure_months`
  2. `months_since_pay_change`
  3. `compa_ratio` (pay ÷ grade midpoint, computed inside Core HR)
  4. `last_rating` (1–5; missing → training mean)
  5. `unplanned_absence_days_12m`
  6. `manager_span` (direct reports of the person's manager)
  7. `team_leaver_rate_12m` (leavers in the same manager's team ÷ team size)
- Never used: age, birth date, gender, nationality, home city, phone, health, family, survey answers.
  A test checks feature names against the protected list.
  Tenure can correlate with age. The model card says this.
- Label: 1 if the person left voluntarily within 12 months after the snapshot. Else 0.
- Rows: one row per person active at each snapshot date. Snapshots at 36, 30, 24, 18 and 12 months ago.
- Split: by employee, not by row, so one person is never in both sets.
  Employees are shuffled with `random.Random(411)`. 75% train, 25% test.
- Standardisation: mean and standard deviation from the training set only. Stored with the model.
- Training: full-batch gradient descent on log loss plus L2 penalty (λ = 0.01).
  Weights start at zero. Learning rate 0.1. At most 300 epochs. Stop when loss changes by less than 1e-6.
- Threshold: the one with the best F1 on the training set. Stored with the model.
- Test metrics: accuracy, precision, recall, F1 at the threshold, ROC AUC, base rate, row counts.
  AUC uses the rank formula (Mann–Whitney), with ties counted as half.
- Explanation: global table of standardised coefficients and odds ratio per 1 SD.
  Per person: top 3 contributions `coefficient × standardised value`, in plain words.
- Activation gate: a new run is a "candidate". An HR admin activates it.
  Activation is refused when test AUC < 0.60.

**Training data and its honesty.** All data is synthetic. Module 1 must add the data model:

- Employment spells with `termination_date` and `termination_type` (voluntary, involuntary).
- Pay history rows with `effective_from`.
- Dated absence records with a planned or unplanned flag.
- Module 2 adds review ratings with a cycle end date.

The seed generator (owned by the Module 1 seed work, called from `seed.py`) must:

- Simulate 36 months back, month by month, with its own `random.Random(4113)` stream.
- Give each active person a monthly leave chance `sigmoid(b0 + b·x)` from the features above.
  The hidden `b` values are written in the generator: short tenure, old pay change, low compa ratio,
  low rating, high absence and a high team leaver rate raise the chance.
- Add 2% yearly involuntary exits at random. These are not positives.
- Hire replacements plus about 3% net growth per year, so forecasts have a trend.
- Keep the 240-person mode near 240 active people today. Keep 5,000 mode near 5,000.

Every model run stores `data_label = "synthetic"`. The screen states:
"Trained on synthetic demo data. These numbers say nothing about real people."
The plan claims no real-world accuracy. A test checks that the model recovers the signs of the hidden `b`.

**Human oversight and ethics.**

- Scores are decision support only. No workflow, notification or manager view uses them.
- Individual scores need `attrition:read` (HR admin only). Every list and detail view is audited.
- Each detail view shows a review box. The reviewer picks agree, disagree or not actionable and writes a note.
- Scores are not exported and not shown to the employee's manager.
- The model card on the page lists purpose, features, excluded data, metrics, data label and limits.

**Tables.** `pa_model_run`, `pa_risk_score`, `pa_risk_review`.

**API.**

| Method and path | Permission | Notes |
|---|---|---|
| `POST /api/v1/analytics/attrition/models` | `attrition:model:manage` | Trains a candidate. Returns metrics and coefficients |
| `GET /api/v1/analytics/attrition/models` | `attrition:model:manage` | Runs with metrics and status |
| `POST /api/v1/analytics/attrition/models/{id}/activate` | `attrition:model:manage` | 409 if AUC < 0.60. Scores all active people, retires the old run |
| `GET /api/v1/analytics/attrition/summary?by=department` | `analytics:read:all` | Mean risk and high-risk share per department, k = 5 |
| `GET /api/v1/analytics/attrition/scores?department_id=&band=` | `attrition:read` | Names, band, top factors. Paginated |
| `GET /api/v1/analytics/attrition/scores/{employee_id}` | `attrition:read` | Score, factors, past reviews |
| `POST /api/v1/analytics/attrition/scores/{employee_id}/reviews` | `attrition:read` | Body: `decision`, `note` (10–1000 characters) |

**Audit events.** `attrition.model_trained`, `attrition.model_activated`, `attrition.scores_listed`
(filter, count), `attrition.score_viewed` (employee id), `attrition.review_recorded`, `access.denied`.
No score value or note text goes into the audit payload.

**Screens.** `/analytics/attrition`.

- Top: the synthetic-data notice and the model card (metrics as a short table, not cards).
- Coefficient chart: horizontal bars around a zero line, with the value written on each bar.
- Department summary: horizontal bar chart of mean risk, suppressed bars as text.
- For HR admin only: a table of people with band and top factor. Rows open `/analytics/attrition/:employeeId`.
- Detail page: probability with band, factor list in words, review form and review history.
- `/analytics/attrition/models`: train button, run list, activate button with a confirm dialog.

**Validation and errors.** Training with fewer than 50 positives → 422 "not enough leavers to train".
No active model → summary and scores return 409 "no active model". Unknown employee → 404.
Note too short or long → 422. Training twice at once → 409.

**Acceptance.** On the 240 seed, training finishes and test AUC is shown with row counts.
On the 5,000 seed, training finishes within 20 seconds (section 9).
A manager and an HR specialist get 403 on individual scores, and the denials are audited.

**Tests.**

- `test_sigmoid_is_stable_for_large_inputs`
- `test_standardiser_uses_training_statistics_only`
- `test_split_keeps_each_employee_in_one_set`
- `test_gradient_descent_is_deterministic_with_seed`
- `test_gradient_descent_fits_separable_toy_data`
- `test_auc_matches_hand_computed_value_with_ties`
- `test_precision_recall_at_threshold`
- `test_model_recovers_signs_of_planted_coefficients`
- `test_feature_names_exclude_protected_attributes`
- `test_contributions_sum_to_logit_minus_intercept`
- `test_activation_refused_below_auc_floor`
- `test_model_run_is_labelled_synthetic`
- `test_individual_scores_need_attrition_read`
- `test_score_views_are_audited_without_values`
- `test_review_requires_decision_and_note`
- `test_department_summary_suppresses_small_groups`
- `test_training_time_on_5000_employees` (marked slow)

### 3.4 Skills and talent intelligence (PDF §3.2.4, FR-ANALYTICS-304)

**User story.** As an HR specialist, I see which skills the company lacks and where.
I see how many people are ready for each key role.
For one employee, I see the roles that fit best and the courses that close the gaps.

**What already exists.** Module 4 ranks people for one role (`/talent`) and shows own gaps (`/growth`).
Module 3 adds the organisation view and the employee-to-roles direction. It does not copy Module 4 scoring.
It asks Module 4 for match scores through a port (section 8), so both screens give the same number.

**Definitions.**

- Skill supply, per department and skill: people with level ≥ 3, their share of headcount, mean level.
- Skill target: HR sets, per department and skill, a target level and a target share.
  Example: "60% of Engineering at level 3 or more in Python". Stored in `pa_skill_target`.
- Skill gap: `target_share − actual_share`, in percentage points. Positive means a gap.
  People short: `ceil(gap × headcount)`.
- Role coverage (bench strength), per active role: people with match ≥ 80 ("ready"),
  60–79 ("ready with development"), and the total. Match is the Module 4 score.
- Employee matches: top 3 roles by match for one person, each with the missing skills
  and courses from the skills port whose `target_level` closes the gap.

**Tables.** `pa_skill_target` (department_id, skill_key, target_level, target_share, updated_by, updated_at).
The seed adds a few default targets per department, marked as demo values.

**API.**

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/analytics/skills/supply?department_id=` | `analytics:read:team` or `analytics:read:all` | Supply per skill, k = 5 |
| `GET /api/v1/analytics/skills/gaps?department_id=` | same | Target vs actual, people short |
| `PUT /api/v1/analytics/skills/targets` | `analytics:plan` | Replace targets for one department. Level 1–5, share 0–100 |
| `GET /api/v1/analytics/skills/role-coverage` | `analytics:read:all` | Ready counts per role, k = 5 on each count |
| `GET /api/v1/analytics/skills/employees/{id}/matches` | `talent:recommend` | Manager: own reports only. HR: all |

**Policy.** Scope rules as in 3.1. Employee matches reuse the Module 4 rule: managers see only `reports_of`.
Role coverage counts are aggregates; names stay in Module 4's `/talent` page.

**Audit events.** `skills.targets_updated` (department, count), `skills.matches_viewed` (employee id), `access.denied`.

**Screens.** `/analytics/skills`.

- A department × skill grid. Each cell shows the actual share as text, for example "42% (target 60%)".
  Cell tint shows the gap size with token colours. Colour is never the only signal.
- A gap list sorted by people short.
- A role coverage table with a stacked horizontal bar per role (ready, ready with development, rest).
- An "Edit targets" dialog for `analytics:plan`.
- `/analytics/skills/employees/:id`: three role matches with missing skills and courses.
  It links to the Module 4 role ranking.

**Validation and errors.** Unknown skill or department → 422. Share outside 0–100 → 422.
Level outside 1–5 → 422. Employee outside a manager's scope → 403 plus audit.

**Acceptance.** For a seeded department, the share shown equals a hand count from `ta_employee_skill`.
Match scores on the employee page equal those on `/talent` for the same role.

**Tests.**

- `test_supply_counts_level_three_or_more`
- `test_gap_is_target_share_minus_actual_share`
- `test_people_short_rounds_up`
- `test_role_coverage_bands_use_80_and_60`
- `test_role_coverage_suppresses_small_counts`
- `test_employee_matches_equal_module4_scores`
- `test_course_suggestions_close_missing_levels`
- `test_targets_validate_level_and_share`
- `test_targets_need_plan_permission`
- `test_manager_cannot_see_matches_outside_team`

### 3.5 Scenario analysis and decision support (PDF §3.2.5, FR-ANALYTICS-305)

**User story.** As an HR specialist, I build a what-if scenario from a hiring plan, a restructuring
and a pay raise. I see the effect on headcount, cost and capacity over 12 months.
I save scenarios and compare up to four side by side.

**Levers.** A scenario holds zero or more of each lever. All arithmetic is in `scenario.py`.

| Lever | Parameters |
|---|---|
| Hiring plan | Rows of `department_id`, `month` (1–12), `count` (1–500), `annual_cost_per_hire` |
| Restructuring | `from_department_id`, `to_department_id` or none, `positions_removed` (≥ 0), `month`, `severance_months` (0–12) |
| Compensation | `percent` (0–30), `scope` (all, department, pay grade), `scope_value`, `month` |

**Simulation.** Monthly steps, 12 months, per department.

- Start: today's headcount, FTE and monthly cost per department (from ports).
- Baseline leavers: `headcount × voluntary_turnover_rate ÷ 12`, kept fractional. No backfill.
- Hires add headcount and `annual_cost_per_hire ÷ 12` per month from their month on.
- Restructuring moves people and cost to the target department. Removed positions leave at the
  department's mean cost per head. Severance adds a one-off `months × monthly cost per head`.
- Raises multiply the cost of the scope by `1 + percent ÷ 100` from their month on.
  Scope cost by pay grade comes as a sum from Core HR.
- Capacity: `fte × 160 × (1 − absenteeism_rate ÷ 100)`, as in 3.2.
- Output: monthly series for headcount, FTE, cost and capacity. Totals and deltas against the baseline.
- No behavioural effect is assumed. A raise does not lower turnover in the model.
  The screen says so. This keeps every number traceable to one input.

**Tables.** `pa_scenario` (name, levers JSON, result JSON, `as_of` date, owner, timestamps).

**API.**

| Method and path | Permission | Notes |
|---|---|---|
| `POST /api/v1/analytics/scenarios/simulate` | `analytics:read:all` and `analytics:cost:read` | Returns result. Not saved |
| `POST /api/v1/analytics/scenarios` | `analytics:plan` and `analytics:cost:read` | Saves levers and result |
| `GET /api/v1/analytics/scenarios` | `analytics:read:all` and `analytics:cost:read` | List with totals |
| `GET /api/v1/analytics/scenarios/{id}` | same | One scenario |
| `PUT /api/v1/analytics/scenarios/{id}` | `analytics:plan` | Owner or HR admin. Re-runs on current data |
| `DELETE /api/v1/analytics/scenarios/{id}` | `analytics:plan` | Owner or HR admin |
| `GET /api/v1/analytics/scenarios/compare?ids=1,2` | read permissions above | 2 to 4 ids |

**Policy.** Owner or HR admin may change or delete. Others with read rights can view.
A department with fewer than 5 people cannot be a lever target → 422.

**Audit events.** `scenario.saved`, `scenario.updated`, `scenario.deleted`, `access.denied`.
Payloads hold ids and lever kinds, not money values.

**Screens.**

- `/analytics/scenarios`: saved list with name, owner, `as_of`, year-end headcount delta and cost delta.
  Checkboxes pick 2–4 rows for comparison.
- `/analytics/scenarios/new` and `/analytics/scenarios/:id`: lever forms on the left.
  On the right, a line chart of cost (baseline and scenario) and a headcount line chart.
  A plain sentence sums up: "Cost +TRY 4,120,000 over 12 months; year-end headcount +18."
  Money uses the seeded currency (TRY).
- `/analytics/scenarios/compare?ids=`: one table, scenarios as columns, measures as rows.
  One line chart with one line per scenario, each with a label at the line end.

**Validation and errors.** Unknown department → 422. Same source and target department → 422.
Removing more positions than headcount → 422. More than 50 hiring rows → 422.
Compare with fewer than 2 or more than 4 ids → 422. Missing id → 404. Edit by non-owner → 403 plus audit.

**Acceptance.** A scenario with one hire in month 1 changes year-end headcount by exactly +1.
A 10% raise for all changes month-12 cost by exactly 10% of baseline month-12 cost.
Two saved scenarios compare side by side with the same `as_of` shown.

**Tests.**

- `test_empty_scenario_equals_baseline`
- `test_one_hire_adds_one_head_and_monthly_cost`
- `test_raise_applies_from_its_month_only`
- `test_raise_by_pay_grade_uses_grade_cost_sum`
- `test_restructuring_moves_people_and_cost`
- `test_severance_is_one_off`
- `test_removing_more_than_headcount_is_422`
- `test_small_department_cannot_be_a_lever_target`
- `test_only_owner_or_hr_admin_can_edit`
- `test_compare_needs_two_to_four_ids`
- `test_scenario_audit_payload_has_no_money_values`

## 4. New permissions

Added to `Permission` in `backend/app/platform/identity/permissions.py`.
Mirrored in `docs/security/PERMISSION_MATRIX.md` and the frontend permission type.

| Permission | Value | Employee | Manager | HR specialist | HR admin | System admin | Auditor |
|---|---|---|---|---|---|---|---|
| `ANALYTICS_READ_TEAM` | `analytics:read:team` | | ✓ | | | | |
| `ANALYTICS_READ_ALL` | `analytics:read:all` | | | ✓ | ✓ | | |
| `ANALYTICS_COST_READ` | `analytics:cost:read` | | | ✓ | ✓ | | |
| `ANALYTICS_PLAN` | `analytics:plan` | | | ✓ | ✓ | | |
| `ATTRITION_READ` | `attrition:read` | | | | ✓ | | |
| `ATTRITION_MODEL_MANAGE` | `attrition:model:manage` | | | | ✓ | | |

Reused, not new: `talent:recommend` for employee role matches (3.4), `audit:read` for audit events.

What each one allows:

- `analytics:read:team`: indicators and skill supply for the caller's reporting tree.
- `analytics:read:all`: the same for any scope, plus forecasts, attrition summary, role coverage.
- `analytics:cost:read`: any number derived from pay. Labour cost, cost forecasts, scenarios.
- `analytics:plan`: save forecasts, scenarios, skill targets and snapshots.
- `attrition:read`: individual risk scores and review notes.
- `attrition:model:manage`: train, list and activate attrition models.

The permission tests in `backend/tests/security` gain one row per new permission and role.

## 5. Database migration

One new Alembic revision owned by WP-3a: `module_3_people_analytics`.
Its `down_revision` is the head after the Module 1 and 2 migrations land. If the head moves,
WP-3a regenerates this one file. Merged revisions are never edited.
`downgrade()` drops all seven tables. `uv run alembic check` must pass on both databases.

| Table | Columns | Keys and indexes |
|---|---|---|
| `pa_metric_snapshot` | `id`, `month` date, `department_id` int null (null = company), `metric_key` str(40), `value` numeric(14,4) null, `n` int, `suppressed` bool, `created_at`, `created_by_user_id` | unique (`month`, `department_id`, `metric_key`) |
| `pa_forecast_run` | `id`, `name` str(120), `target` str(24), `department_id` int null, `method` str(24), `params` JSON, `horizon` int, `mape` JSON, `points` JSON, `data_label` str(16), `created_at`, `created_by_user_id` | index `created_at` |
| `pa_model_run` | `id`, `status` str(16) (candidate, active, retired), `algorithm` str(32), `seed` int, `features` JSON, `means` JSON, `stds` JSON, `coefficients` JSON, `intercept` float, `threshold` float, `metrics` JSON, `n_train` int, `n_test` int, `data_label` str(16), `trained_at`, `trained_by_user_id`, `activated_at` null | partial unique: one `active` row |
| `pa_risk_score` | `model_run_id` FK → `pa_model_run`, `employee_id` int, `probability` float, `band` str(8), `contributions` JSON, `scored_at` | PK (`model_run_id`, `employee_id`) |
| `pa_risk_review` | `id`, `model_run_id` FK → `pa_model_run`, `employee_id` int, `reviewer_user_id` int, `decision` str(16), `note` text, `created_at` | index (`employee_id`, `created_at`) |
| `pa_scenario` | `id`, `name` str(120), `levers` JSON, `result` JSON, `as_of` date, `owner_user_id` int, `created_at`, `updated_at` | index `owner_user_id` |
| `pa_skill_target` | `department_id` int, `skill_key` str(40), `target_level` int, `target_share` numeric(5,2), `updated_at`, `updated_by_user_id` | PK (`department_id`, `skill_key`) |

Foreign keys exist only between `pa_` tables. `employee_id`, `department_id`, `skill_key` and
user ids are plain values (ADR-004). The partial unique index on `pa_model_run` needs a SQLite
and PostgreSQL check. If SQLite rejects it, the service enforces "one active" in a transaction.

## 6. Frontend

### 6.1 Routes

New feature folder `frontend/src/features/analytics`. Routes sit under the existing `RequirePermission` pattern.

| Route | Page | Guard |
|---|---|---|
| `/analytics` | Workforce indicators | `analytics:read:team` or `analytics:read:all` |
| `/analytics/indicators/:key` | One indicator: trend and departments | same |
| `/analytics/forecast` | Forecast form, chart, saved runs | `analytics:read:all` |
| `/analytics/attrition` | Model card, coefficients, department risk, people list (HR admin) | `analytics:read:all` |
| `/analytics/attrition/models` | Train and activate | `attrition:model:manage` |
| `/analytics/attrition/:employeeId` | Score, factors, review | `attrition:read` |
| `/analytics/skills` | Supply grid, gaps, role coverage | `analytics:read:team` or `analytics:read:all` |
| `/analytics/skills/employees/:id` | Role matches and courses | `talent:recommend` |
| `/analytics/scenarios` | Saved list and compare picker | `analytics:read:all` and `analytics:cost:read` |
| `/analytics/scenarios/new`, `/analytics/scenarios/:id` | Scenario editor | same |
| `/analytics/scenarios/compare` | Side-by-side table and chart | same |

`navigation.ts`: a new "Analytics" group with Indicators, Forecast, Attrition, Skills, Scenarios.
The "People analytics" entry under modules changes `scope` to `implemented`.
`RequirePermission` takes one permission today. It needs an "any of" form for two routes.
Hiding a link is never the control. The API checks every call.

### 6.2 Charts

There is no chart library and no chart component today. The plan adds small SVG components,
not a new npm package. Needs are few: line, band, horizontal bar, stacked bar.
A library such as Recharts would add weight and its own styling outside the tokens.

New files in `frontend/src/components/charts/`:

- `LineChart.tsx`: one or more series, optional dashed forecast part, optional band.
- `BarChart.tsx`: horizontal bars, optional zero line for signed values, value labels on bars.
- `StackedBar.tsx`: one horizontal stacked bar per row with a legend in text.
- `Sparkline.tsx`: a tiny line for indicator rows. `aria-hidden`; the row text carries the value.
- `ChartFigure.tsx`: wraps a chart in `<figure>` with `<figcaption>`, a one-sentence summary
  and a "Show as table" toggle that renders the same data with `DataTable`.

Rules for every chart:

- Colours from `tokens.css` only. Blue accent is not used for data series.
- Suppressed points are gaps in the line, with a text note below.
- Each series has a direct text label. Colour is never the only signal.
- Axis ticks are real `<text>` nodes. Numbers use the same formatter as tables.

### 6.3 Design and motion

Follow `DESIGN_SYSTEM.md`: sentence case, no uppercase eyebrows, no KPI card grids,
no invented metrics, every status pill has text. Indicators are a list, not cards.

Motion stays small, per the project owner's preference. Lines draw in once on load.
Bars grow from zero once. Rows appear in sequence. All motion uses spring values from the
feel skill, not hand-picked durations. `prefers-reduced-motion` turns all of it off.
The audit script of the feel skill must pass for the chart files.

Review at 1440, 1280, 768 and 390 px. At 390 px charts take full width and tables scroll inside their box.

### 6.4 Frontend tests

- `analytics.test.tsx`: indicator list renders values, suppressed text, cost rows hidden without permission.
- `charts.test.tsx`: figure has caption and summary; table view shows the same numbers; suppressed points become gaps.
- `attrition.test.tsx`: synthetic notice always shown; review form needs decision and note.
- `scenarios.test.tsx`: compare picker allows 2 to 4; summary sentence matches totals.
- Playwright `analytics.spec.ts`: HR admin trains, activates, reviews; manager sees only own tree.

## 7. Work packages and file ownership

One file has one owner at a time. Hot shared files belong to WP-3a only.
Other packages ask WP-3a for changes there, or wait until WP-3a merges.

| WP | Scope | Owns | Depends on |
|---|---|---|---|
| WP-3a Foundation and dashboard | Package skeleton, permissions, migration, all `pa_` models, shared policy and suppression, slice 3.1 | `analytics/__init__.py`, `api.py`, `deps.py`, `domain.py`, `policy.py`, `ports.py`, `models.py`, `analytics/dashboard/**`; `platform/identity/permissions.py`; `container.py`; `app/api.py`; the new migration; `docs/security/PERMISSION_MATRIX.md`; `tests/architecture/test_module_boundaries.py`; `tests/analytics/test_dashboard_*.py`, `tests/analytics/fakes.py` | Port contracts in section 8 (not their real adapters) |
| WP-3b Planning | Slices 3.2 and 3.5 | `analytics/planning/**`; `tests/analytics/test_forecast*.py`, `test_scenario*.py` | WP-3a merged |
| WP-3c Attrition | Slice 3.3 | `analytics/attrition/**`; `tests/analytics/test_attrition*.py`, `test_ml.py` | WP-3a merged; Module 1 history seed for the real run |
| WP-3d Skills | Slice 3.4, plus the Module 4 `RoleMatcher` port and adapter | `analytics/skills/**`; `experience/ports.py` (add only); new `experience/decision/adapters.py`; `tests/analytics/test_skills*.py` | WP-3a merged; lead's approval to touch Module 4 files |
| WP-3e Frontend | Charts and all analytics pages | `frontend/src/components/charts/**`, `frontend/src/features/analytics/**`, `app/router.tsx`, `app/navigation.ts`, `types/api.gen.ts` (regenerated), `frontend/e2e/analytics.spec.ts` | Charts: none. Pages: OpenAPI from 3a–3d |

Fakes: `tests/analytics/fakes.py` holds in-memory versions of every port in section 8.
WP-3b, 3c and 3d build and test against these fakes before Modules 1 and 2 deliver.

Order over the 14 days (28 Nov to 11 Dec):

1. Days 1–3: WP-3a. WP-3e builds the chart components and their tests in parallel.
2. Days 3–8: WP-3b, WP-3c, WP-3d in parallel. WP-3e builds pages as each API lands.
3. Days 9–10: switch from fakes to real Module 1 and 2 adapters. Run the 5,000-employee timing checks.
4. Days 11–12: Playwright run, screenshots at 390 and 1280 px, review by the checker agent.
5. Days 12–13: documents. `REQUIREMENTS.md` rows 301–305, `TEST_REPORT.md`, `MODULE_CATALOGUE.md`,
   `DATA_DICTIONARY.md` (`pa_` tables), ADR-012, `PROJECT_STATUS.md`. Owner: the lead assigns one agent.
6. Day 14: buffer.

The seed history generator is not in these packages. It belongs to the Module 1 seed work.
WP-3c needs it by day 8. If it is late, WP-3c ships against fakes and says so in the report.

## 8. Ports needed from other modules

These are proposals. The lead merges them with the Module 1 and 2 plans.
All methods are bulk reads. Module 3 never calls a port once per employee.
No method returns names, birth dates, home city or raw salary.

### 8.1 Already there and reused

- `CoreHRDirectory.departments()` and `CoreHRDirectory.reports_of(manager_employee_id)` for scope.
- `SkillsDirectory.skills()`, `.profiles(employee_ids)`, `.courses()` for skills intelligence.
- `CoreHRDirectory.get(employee_id)` only for the name on the HR admin risk pages.

### 8.2 From Module 1 (Core HR), in `core_hr/ports.py`

```python
@dataclass(frozen=True)
class EmploymentSpellDTO:
    employee_id: int
    department_id: int
    manager_id: int | None
    hire_date: date
    termination_date: date | None
    termination_type: str | None  # "voluntary" | "involuntary"
    fte: Decimal  # 1.0 full time, 0.5 part time, 1.0 contractor
    pay_grade: str


class EmploymentHistory(Protocol):
    def spells(self, *, start: date, end: date) -> list[EmploymentSpellDTO]:
        """Every spell that overlaps [start, end], leavers included."""
        ...


@dataclass(frozen=True)
class MonthlyAbsenceDTO:
    employee_id: int
    month: date  # first day of the month
    planned_days: Decimal  # annual leave and other booked leave
    unplanned_days: Decimal  # sickness and other unplanned absence


class AbsenceRecords(Protocol):
    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]: ...


@dataclass(frozen=True)
class CostCellDTO:
    month: date
    department_id: int
    pay_grade: str
    headcount: int
    monthly_cost: Decimal  # sum of annual_base / 12 * (1 + bonus_target_pct / 100)


@dataclass(frozen=True)
class PayFeatureDTO:
    employee_id: int
    compa_ratio: float  # pay / grade midpoint
    months_since_pay_change: int


class PayrollAggregates(Protocol):
    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]: ...

    def pay_features(self, *, as_of: date, employee_ids: Iterable[int]) -> dict[int, PayFeatureDTO]: ...
```

Notes for Module 1:

- A department transfer splits a spell in two. If Module 1 has no transfers, one spell per employment is fine.
- `PayrollAggregates` keeps raw pay inside Core HR. Core HR decides whether to audit these reads.
  One audit event per call is enough. Per-employee audit would flood the log.
- Module 1 owns the seed history generator described in 3.3.

### 8.3 From Module 2 (Talent), in `talent/ports.py`

```python
@dataclass(frozen=True)
class RequisitionDTO:
    id: int
    department_id: int
    opened_on: date
    filled_on: date | None
    cancelled_on: date | None
    applicants: int
    offers_made: int
    offers_accepted: int


class RecruitingPipeline(Protocol):
    def requisitions(self, *, start: date, end: date) -> list[RequisitionDTO]:
        """Requisitions open at any point in [start, end]."""
        ...


@dataclass(frozen=True)
class GoalOutcomeDTO:
    employee_id: int
    due_on: date
    completed: bool


@dataclass(frozen=True)
class RatingDTO:
    employee_id: int
    cycle_end: date
    rating: int  # 1-5, final rating only


class PerformanceRecords(Protocol):
    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]: ...

    def ratings(self, *, start: date, end: date) -> list[RatingDTO]: ...
```

Notes for Module 2: candidate identities never reach Module 3. Only counts and dates.

### 8.4 From Module 4 (Experience), in `experience/ports.py`

```python
@dataclass(frozen=True)
class RoleDTO:
    key: str
    title: str
    skills: tuple[tuple[str, int, int], ...]  # (skill_key, required_level, weight)


class RoleMatcher(Protocol):
    def roles(self) -> list[RoleDTO]:
        """Active role requirements."""
        ...

    def scores(self, role_key: str, employee_ids: Iterable[int]) -> dict[int, float]:
        """Match score 0-100, the same number Module 4 shows on /talent."""
        ...
```

The adapter wraps `make_scorer` from `experience/decision/scoring.py`. WP-3d writes it, with the lead's approval.

### 8.5 Container wiring

`container.Ports` gets `employment_history`, `absence`, `payroll_aggregates`, `recruiting`,
`performance` and `role_matcher` factories. Tests replace them with the fakes from `tests/analytics/fakes.py`.

## 9. Risks

| Risk | Effect | Plan |
|---|---|---|
| Windows Application Control blocks compiled packages | numpy or scikit-learn fail to import on the demo laptop | No compiled packages. `ml.py` and `forecast.py` use only the standard library (`math`, `random`, `statistics`). `uv.lock` has no numpy, scipy or scikit-learn today. A test fails if the analytics package imports any of them |
| Pure Python training is slow at 5,000 employees | About 5 snapshots × 5,000 rows × 7 features × 300 epochs ≈ 50 million multiply-adds. Likely 10–30 s | Budget: under 20 s on 5,000 rows. Early stop. If over budget, cap training rows at 8,000 with a seeded stratified sample, and say so on the model card. Last resort: move training to the worker. That is a design change for the lead |
| Dashboard cost at 5,000 employees | 36 months × spells and absence rows per request | One bulk port call per source, then in-memory grouping. Target p95 under 500 ms for `/indicators`. Add a Locust task. If slow, read past months from `pa_metric_snapshot` |
| Holt grid search on many departments | 81 parameter pairs × 36 points × 9 groups | About 26,000 steps. Negligible. Tested for time anyway |
| Synthetic labels look like real accuracy | Readers trust an AUC that comes from planted rules | `data_label = "synthetic"` on every run. Notice on every attrition screen and in the report. No real-world claim |
| Fairness and proxies | Tenure and absence can act as proxies for age, health or caring duties | Protected list test. Model card names the proxies. Human review before any action. Scores never reach managers |
| Small groups leak individuals | A department of 4 shows one person's absence or pay | k = 5 on every cell, plus complementary suppression. Tests in 3.1, 3.3, 3.4 |
| Modules 1 and 2 ship late or change port shapes | Slices block or need rework | Ports are agreed on day 1. Fakes let 3b–3d proceed. Shape changes go through the lead |
| Module 4 file changes for `RoleMatcher` | Risk to a finished, tested module | Add-only change, new adapter file, Module 4 tests must stay green |
| Migration order with Modules 1 and 2 | Two Alembic heads | One Module 3 revision, made after their heads merge. `alembic heads` must show one head |
| Fourteen days for five slices | Something slips | Order in section 7 delivers 3.1 first. Each slice is usable alone. Day 14 is buffer |
| Holdout MAPE on short or flat series | MAPE breaks on zero actuals | Zero actuals are skipped with a stated reason. Fewer than 12 months → 422 |

## 10. Decisions for the lead

1. Read through ports instead of event projections (2.2). Needs ADR-012.
2. Drop `pa_skill_supply`, add `pa_skill_target` (2.3, 3.4).
3. Individual attrition scores for HR admin only, not HR specialist (2.5, 4).
4. WP-3d may add the `RoleMatcher` port and adapter inside Module 4 (8.4).
5. Module 1 owns the seed history generator and delivers it by day 8 (3.3, 7).
6. Hand-written SVG charts, no chart library (6.2).
