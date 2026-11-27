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
