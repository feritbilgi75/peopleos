# File ownership for Modules 1–3

Status: 28 Nov 2026, after the scaffold commit. Applies to work packages WP-1a…3e.
Rule: one owner per file. If you need a change in a file you do not own, stop and ask the lead.

## 1. What the scaffold already did

The scaffold (WP-0, WP-2.0 and the shared part of WP-3a) is merged. It did these once:

- **Ports.** All port Protocols and DTOs from the three plans are in `core_hr/ports.py`, `talent/ports.py` and `experience/ports.py` (`RoleMatcher`). They are frozen. Changing a port shape needs the lead.
- **Permissions.** All 37 new permissions are in `platform/identity/permissions.py` and in `docs/security/PERMISSION_MATRIX.md`. A test checks that both match.
- **Packages.** Every slice folder exists with empty `api.py` (a router), `service.py`, `models.py`, `repository.py`, pure files and `seed.py`.
- **Adapters.** Each port has a stub adapter in the owning slice (`<slice>/adapters.py`). Methods raise `NotImplementedError`. They are already wired in `app/container.py`.
- **Wiring.** Routers are mounted in `app/api.py`. Every slice `models.py` is imported in `app/models_registry.py`. Seeds are called from `app/seed.py`.
- **Frontend.** Every route of the plans exists in `app/router.tsx` with its guard. Menu entries are in `app/navigation.ts`. Each page is a placeholder file. Each slice has its own API client in `services/<module>/<slice>.ts`.

## 2. Work package → files it owns

Backend paths are under `backend/app/modules/`. Frontend paths are under `frontend/src/`.

| WP | Backend (owns) | Frontend (owns) | Tests (owns) |
|---|---|---|---|
| WP-1a HRIS | `core_hr/hris/**`; migration `m1_hris` | `features/people/**`, `services/hr/hris.ts` | `tests/core_hr/test_hris_*.py` |
| WP-1b Org | `core_hr/org/**`; migration `m1_org` | `features/org/**`, `services/hr/org.ts` | `tests/core_hr/test_org_*.py` |
| WP-1c Time | `core_hr/attendance/**`; `core_hr/adapters.py` (only `SqlLeaveLedger.book` writes `hr_leave_entry`); migration `m1_time` | `features/time/**`, `services/hr/time.ts` | `tests/core_hr/test_time_*.py`, `test_leave_ledger.py` |
| WP-1d Payroll | `core_hr/payroll/**`; migration `m1_payroll` | `features/payroll/**`, `features/me/MyPayslipsPage.tsx`, `services/hr/payroll.ts` | `tests/core_hr/test_payroll_*.py` |
| WP-1e ESS | `core_hr/ess/**` | `features/me/**` except `MyPayslipsPage.tsx`, `services/hr/ess.ts` | `tests/core_hr/test_ess_*.py` |
| WP-1f Integration | `core_hr/api.py` (notice text) | `features/directory/**`, `features/modules/**` | `tests/core_hr/test_migrations.py`, `test_seed_unchanged.py` |
| **Open: lead assigns** | `core_hr/models.py` new columns (`status`, `termination_*`, `position_id`, emergency contact, `hr_department.parent_id`) and migration `m1_core_columns`. The scaffold made no migration. This must merge before WP-1a and WP-1b write their migrations. | — | — |
| WP-2a Recruiting | `talent/recruiting/**`; migration M2-1 | `features/recruiting/**`, `services/talent/recruiting.ts` | `tests/talent/test_recruiting_*.py`, `tests/unit/test_talent_screening.py`, `test_talent_pipeline.py` |
| WP-2b Lifecycle | `talent/lifecycle/**`; migration M2-2 | `features/lifecycle/**`, `services/talent/lifecycle.ts` | `tests/talent/test_lifecycle_*.py` |
| WP-2c Performance | `talent/performance/**`; migration M2-3 | `features/performance/**`, `services/talent/performance.ts` | `tests/talent/test_performance_*.py` |
| WP-2d Learning | `talent/learning/**`; `talent/adapters.py` (only the `courses()` filter); `talent/models.py` (new columns only); migration M2-4 | `features/learning/**`, `services/talent/learning.ts` | `tests/talent/test_learning_*.py`, `tests/architecture/test_skills_port_contract.py` |
| WP-2e Career | `talent/career/**`; migration M2-5 (includes the career path tables) | `features/careers/**`, `services/talent/career.ts` | `tests/talent/test_career_*.py` |
| WP-3a Dashboard | `analytics/{domain,policy,models,deps}.py`, `analytics/dashboard/**`; the one Module 3 migration | — | `tests/analytics/test_dashboard_*.py`, `tests/analytics/fakes.py` |
| WP-3b Planning | `analytics/planning/**` | — | `tests/analytics/test_forecast*.py`, `test_scenario*.py` |
| WP-3c Attrition | `analytics/attrition/**` | — | `tests/analytics/test_attrition*.py`, `test_ml.py` |
| WP-3d Skills | `analytics/skills/**`; new file `experience/decision/adapters.py` (`RoleMatcher` adapter only) | — | `tests/analytics/test_skills*.py` |
| WP-3e Frontend | — | `features/analytics/**`, `components/charts/**`, `services/analytics/analytics.ts` | `frontend/e2e/analytics.spec.ts` |

Each slice may add its own files inside its folder (for example `deps.py`, more pure files, sub-folders).
Audit event names live in the slice's own `domain.py`. `core_hr/events.py` stays empty to avoid a shared file.
Pure files listed in `DOMAIN_FILES` stay free of FastAPI, SQLAlchemy and Pydantic.

## 3. Shared files: nobody edits these without the lead

| File | Why it is shared | What to do instead |
|---|---|---|
| `platform/identity/permissions.py` | every module | Permissions are complete. Ask if one is missing. |
| `docs/security/PERMISSION_MATRIX.md` | test compares it to code | Same as above. |
| `core_hr/ports.py`, `talent/ports.py`, `experience/ports.py`, `analytics/ports.py` | contracts between modules | Ask the lead for a new DTO field or method. |
| `app/api.py`, `app/container.py`, `app/models_registry.py`, `app/main.py` | composition root | Already wired. Exception: WP-3d adds the `role_matcher` field in `container.py`; the lead merges it. |
| `app/seed.py`, `core_hr/seed_m1.py`, `talent/seed_m2.py`, `analytics/seed_m3.py` | seed entry points | Fill your own `<slice>/seed.py`. |
| `frontend/src/app/router.tsx`, `app/navigation.ts`, `app/auth.tsx`, `layouts/AppShell.tsx` | one router and one menu | Replace your page files. Ask for a new route. |
| `frontend/src/services/api.ts`, `components/ui/**`, `styles/tokens.css` | shared by all screens | Use them; do not change them. |
| `frontend/src/types/api.gen.ts` | generated | Regenerate with `scripts/export_openapi.sh`. Never merge by hand. |
| `tests/architecture/**`, `tests/conftest.py` | rules for everyone | Ask the lead to add a pure file to `DOMAIN_FILES`. |
| `talent/hooks.py`, `talent/support.py`, `talent/deps.py`, `talent/api.py`, `analytics/api.py` | used by several slices | `hooks.py`: WP-2a calls `HireListener`, WP-2b implements it inside `lifecycle/`. Put slice dependencies in your own folder. |
| All of `experience/**` except the file named for WP-3d | Module 4 is finished | Do not touch. Module 4 tests must stay green and unedited. |

## 4. Rules for every work package

- Tables use the module prefix: `hr_`, `ta_`, `pa_`. A test enforces it. No foreign key to another module's table.
- Modules import each other only through `ports.py`. Allowed: `talent → core_hr`, `experience → core_hr, talent`, `analytics → core_hr, talent, experience`. `core_hr` imports no business module. A test enforces it.
- Fill the stub adapter of your port in your own `adapters.py`. Keep the class name and signature.
- Your seed uses only the `rng` it receives. Never draw from `Random(411)`; existing values must not move.
- Migrations: each WP writes its own revision on top of the head it sees. Two heads after a merge are expected. The lead runs `alembic merge heads`. The test `test_alembic_has_a_single_head` stays red until then.
- No Module 4 test may be edited. All existing tests must pass after every merge.
- Commit often. Unfinished work gets the prefix `[ara kayıt]`. No `git stash`, `reset --hard`, `rebase` or `push --force`.

## 5. Port names: plan versus code

The plans proposed some port names before the others were fixed. The code is the source of truth.

| Plan text | In code |
|---|---|
| MODULE2 2.5 `WorkforceDirectory` | `core_hr.ports.CoreHRDirectory` (`get`, `reports_of`, `search`) |
| MODULE2 2.5 `PositionDirectory` | `core_hr.ports.OrgDirectory.positions` (criticality lives in `ta_succession_plan`) |
| MODULE2 2.5 `EmploymentRegistry` | `core_hr.ports.EmployeeLifecycle` (`hire`, `terminate`) |
| MODULE2 3.2 `ApprovalGateway`, `LifecycleActivation` | not built: Module 2 runs its own HR approval |
| MODULE3 8.3 `PerformanceRecords.ratings` | `PerformanceFacts.released_cycles` + `ratings` |
| MODULE3 8.5 `recruiting`, `performance` | `Ports.recruiting_pipeline`, `Ports.performance_records` |
