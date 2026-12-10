# Test Report

This report mixes runs from four days. Each row says which day it comes from and who ran it.

- **2026-12-10 (backend, SQLite, this document's newest measurement):** Windows 11, Python 3.12.10, pytest 9.2.0, SQLite only. The seven feature branches were merged (main tip `88accf5`; the backend of the later main commits up to `d3d80cb` is identical, they change documents, benchmarks and e2e specs only). The full backend package ran twice. Run 1 (on `88accf5`) found 7 failures. Their root causes were fixed in commits `b52bda7` and `7aa6591`. Run 2 (on those fixes) has 0 failures. Details are in the summary table and in "Test run of 2026-12-10". PostgreSQL, coverage, e2e and the frontend were **not** measured in these two runs.

- **2026-11-24:** macOS 26.3.1, Python 3.12.13, Node 24.10, PostgreSQL 16.16.
- **2026-11-27:** Windows 11, Python 3.12.10, Node 26.13.0, pytest 9.2.0. The machine had no system PostgreSQL and no Docker. For the PostgreSQL runs it used an embedded PostgreSQL 16.2 build (PyPI package `pgserver` 0.1.4, local port 54329). All 390 tests of that day were Module 4 and platform tests.
- **2026-11-28:** Modules 1, 2 and 3 were built, then a security audit led to fixes. The lead ran the full suites on the main branch (Windows, SQLite). The documentation agent counted tests and ran lint and types on its own branch. A separate run used PostgreSQL 16.2 (embedded `pgserver`, port 54329). Rows say who ran what.

What this report does not claim:

- The full backend package on PostgreSQL has no pytest summary line. The `addopts` of `pyproject.toml` already has `-q`, and the `-q` on the command line made it `-qq`, so pytest did not print "N passed". We counted the characters in the progress output: 2,030 dots, 2 `s`, no `F` and no `E`. A separate `pytest --collect-only` gave 2,032, and 2,030 plus 2 equals 2,032. The run took 9,889 s (164 minutes). We did not repeat it.
- The 164-minute duration may be inflated. Alembic ran at the same time in a separate database on the same PostgreSQL server.
- One of the two skipped tests is `tests/integration/test_seed_sequences.py::test_sqlite_is_a_no_op`. It carries `skipif(ON_POSTGRES, reason="SQLite no-op check")`, so it is skipped on PostgreSQL by design. The other is the 5,000-employee timing test (`PEOPLEOS_PERF=1`).
- Docker was **not run on this machine**. The Docker smoke test passed in GitHub CI on 2026-11-27 (see below).

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend, SQLite | `cd backend && uv run python -m pytest -p no:cacheprovider -o addopts="" -q --strict-markers -rfEs` | **2026-12-10, final run (main `11e3ff6`, quiet machine):** 2,169 collected, **2,160 passed, 9 skipped, 0 failed**, 3,472 s (57 min 51 s, summary line printed by pytest). The three tests more than the run before are the dashboard equivalence tests (`analytics/test_dashboard_perf_equivalence.py`). **Run before it (main backend of `88accf5` plus fix commits `b52bda7` and `7aa6591`):** 2,166 collected, 2,157 passed, 9 skipped, 0 failed, 7,222 s (2 h 0 min 22 s). The nine skipped tests need PostgreSQL (eight) or `PEOPLEOS_PERF=1` (one timing test). **First run of the same day on `88accf5` without the fixes:** 2,163 collected, 2,147 passed, 9 skipped, **7 failed**, 2,842 s (47 min). The seven are explained in "Test run of 2026-12-10". The two runs differ in duration by a factor of 2.5 on the same laptop; the cause was not measured (other work ran on the machine). Earlier, **2026-11-28 (main branch):** 2,032 collected, 2,023 passed, 9 skipped, 0 failed. |
| Backend, PostgreSQL 16 | `PEOPLEOS_TEST_DATABASE_URL=… uv run python -m pytest` | **2026-11-28, embedded PostgreSQL 16.2 (main commit `aa54813`, later commits are documents only):** 2,032 collected, **2,030 passed, 2 skipped**, 0 failed. It took 9,889 s (164 minutes), and we did not repeat it. There is no pytest summary line, so we counted the progress characters (see "What this report does not claim"). Ran PostgreSQL-only: the leave ledger, lockout, audit and workflow concurrency tests, the two-worker reminder test, the hire race test and the two seed sequence tests. An earlier run of the same day had 16 failures from seed id sequences (see Defects). They are fixed and pass. On 2026-11-27 the 390 tests of that day passed (before Modules 1–3). **Dated 28 Nov 2026; not renewed in the 2026-12-10 run** (the package has 134 more tests since, and the PostgreSQL-only tests have not run on the new code). |
| Backend coverage (SQLite run) | `uv run python -m pytest --cov=app` | **2026-11-28, main branch:** 21,548 statements, 502 missed, so 97.7 % (97.67 %), which rounds to 98 %. Line coverage; scope `backend/app`; SQLite; full package. To repeat, run the command (about 50 minutes). **Dated 28 Nov 2026; not renewed in the 2026-12-10 run** (no coverage was measured then, and the code has changed since). |
| Backend lint / format / types | `ruff check`, `ruff format --check`, `mypy` | **2026-12-10 (on the fix commits above):** `ruff check app tests` all checks passed, `ruff format --check app tests` 367 files already formatted, `mypy` no issues in 235 source files. **Earlier, 2026-11-28 (lead, main branch):** `ruff check` clean, `ruff format` clean (349 files), `mypy` clean (228 source files). **Documentation agent, own branch after the comment-only code changes:** `ruff check app tests` clean, `ruff format --check` 350 files already formatted, `mypy` clean (228 source files), `pytest tests/architecture` 126 passed. |
| Migrations vs. models | `alembic upgrade head`, `alembic check` | **2026-12-10, SQLite, a throwaway database file (`PEOPLEOS_DATABASE_URL`, not the dev database):** `alembic heads` gives one head, `merge_wave_heads`. `alembic upgrade head` ran clean, `alembic current` says `merge_wave_heads (head) (mergepoint)`, `alembic check` says "No new upgrade operations detected". PostgreSQL was not re-run on 2026-12-10 (the PostgreSQL results below are from 2026-11-28). **Earlier, 2026-11-28, SQLite (lead):** one head, `m2_career`. `alembic check` says "No new upgrade operations detected". `test_alembic_has_a_single_head` guards the single head. **PostgreSQL 16.2:** `upgrade head`, `check`, `downgrade` and `upgrade` again ran clean. The schema dump equals the dump of the SQLite chain. **PostgreSQL 16.2, database `peopleos_dev`, 28 Nov:** `upgrade head` clean, `current` is `m2_career` (head), `alembic check` says "No new upgrade operations detected". |
| Backend dependencies | `pip-audit` | 2026-11-24: no known vulnerabilities. Not re-run. |
| Frontend unit | `npm test` (Vitest) | **2026-12-10 (main commit `2ece105`, after the seven feature branches and the backend seed and dashboard changes; measured twice, on `88accf5` and on `2ece105`):** **690 tests passed in 57 files**, 0 failed, 49 s (Windows laptop, jsdom). Earlier count (2026-11-28): 649 in 52 files. |
| Frontend lint / types / build | `npm run lint`, `npm run typecheck`, `npm run build` | **2026-12-10 (main commit `2ece105`; `npm ci` fresh on `88accf5`):** `eslint` clean, `tsc` 0 errors, `vite build` clean (one warning: the main chunk is 633 kB, above the 500 kB advice; not changed). Contract check on `2ece105`: `scripts/export_openapi.sh` gave an identical `backend/openapi.json` and no content change in `frontend/src/types/api.gen.ts` (only line endings differ on Windows). |
| Frontend dependencies | `npm audit --omit=dev --audit-level=high` | 2026-11-24: 0 vulnerabilities. Not re-run. |
| End-to-end, all specs | `npx playwright test` (15 spec files) | 78 `test(...)` blocks in 15 files: `auth` 4, `navigation` 8, `module4` 14, `module1-hris` 5, `module1-org` 7, `module1-time` 4, `module1-payroll` 3, `module1-ess` 8, `recruiting` 2, `lifecycle` 2, `performance` 6, `learning` 3, `career` 1, `analytics` 6, `integration` 5 (counted with `grep -c "test("`). **SQLite, 2026-12-10, main commit `2ece105` (Windows laptop, own temporary SQLite file, backend on port 8190, Vite on 5290, outbox worker running, one Playwright worker, nothing else heavy on the machine):** **78 of 78 passed in two consecutive full runs (6.3 and 6.6 minutes)**, 0 failed. Before each run: `alembic upgrade head` and the **plain** `python -m app.seed --reset --history` (no wrapper; it finished and printed 300 employees). The seed defect found earlier the same day (`Net pay of employee CV-10290 would be negative`) is fixed in `b52bda7` and no longer occurs. Earlier the same day, on main `88accf5`, the suite had passed 78 of 78 twice, but only with a throwaway seed wrapper that clamped that one net pay; that result is superseded by the runs above. That day also had two runs that do not count as passes: one without the outbox worker (77 of 78; the manager's notification never arrived, a setup error, the worker is required, see CLAUDE.md) and one that lost four tests to a Chromium crash (`Target crashed`, exit code 3221225794) with nine unrun (looks like resource exhaustion on the laptop). One spec change was made that day: the three-user document approval flow (`module4.spec.ts`) got `test.slow()`, because it took 19 s in one run and passed the 30 s limit in another on a busy laptop; the assertions are unchanged. The e2e run rewrites the screenshots in `docs/screenshots`; we kept only the two whose screens changed (`28-employee-file-pay.png`, `35-ess-profile-390.png`) and restored the rest, because they show random test record names. Before that, on 2026-11-28 (commit a88fb82), SQLite: 78 of 78 passed twice, with `alembic upgrade head` and `seed --reset --history` before each run, about 5.5 minutes per run. An older run passed 77 of 77, twice; the 78th test (pay change, bonus and deduction, commit 7ee28e5) was added later. **PostgreSQL 16.2 (28 Nov 2026, permanent fixes in the code):** 78 of 78 passed in each of two runs, 0 failed. The runs took 7.1 minutes (428 s) and 7.6 minutes (460 s). `python -m app.seed --reset --history` ran before each run. An earlier PostgreSQL run had passed 78 of 78 with a temporary fix for three outdated expectations. We then made the fixes permanent, and the two runs above used that code. On 2026-11-27 the 26 platform and Module 4 tests passed six times on SQLite and twice on PostgreSQL. |
| Docker Compose | `docker compose up --build` | Not run on this machine. The CI job "Docker compose smoke test" **passed on 2026-11-27**: run 46065953231 on commit `fd3404f`. It builds the images, starts the stack, signs in through nginx and checks that the worker runs. The job did not run on Modules 1–3 code. |
| CI (GitHub Actions) | `.github/workflows/ci.yml` | **Checked with `gh run list` on 2026-11-28:** the five runs of 2026-11-27 (12:39 to 20:46 UTC) all have the result success. I read the job list of two runs. Backend, frontend, API contract and e2e passed in both. Docker passed in the last one. The run of 2026-11-24 failed in the e2e job, and that was fixed. **No CI run exists after 2026-11-27 20:46 UTC**, so none covers Modules 1–3. |

### Backend package on both databases

| Date | Database | Collected | Passed | Skipped | Failed | Time | Source of the numbers |
|---|---|---|---|---|---|---|---|
| 2026-12-10, final run (`11e3ff6`) | SQLite | 2,169 | 2,160 | 9 | 0 | 3,472 s (57 min 51 s) | pytest summary line |
| 2026-12-10, after the fixes (`88accf5` + `b52bda7`, `7aa6591`) | SQLite | 2,166 | 2,157 | 9 | 0 | 7,222 s (2 h 0 min) | pytest summary line |
| 2026-12-10, first run (`88accf5`) | SQLite | 2,163 | 2,147 | 9 | 7 | 2,842 s (47 min) | pytest summary line |
| 2026-11-28 | SQLite | 2,032 | 2,023 | 9 | 0 | not recorded (the coverage run took about 50 minutes) | pytest summary line |
| 2026-11-28 (not renewed on 2026-12-10) | PostgreSQL 16.2 | 2,032 | 2,030 | 2 | 0 | 9,889 s (164 minutes) | progress characters; no summary line |

### Test run of 2026-12-10 (SQLite, full backend package)

Both runs used `uv run python -m pytest -p no:cacheprovider -o addopts="" -q --strict-markers -rfEs`: no coverage, no xdist (not installed), the `addopts` of `pyproject.toml` replaced for the run only so that one `-q` prints the summary line. `pyproject.toml` was not changed. The nine skips are the same in both runs. Eight need PostgreSQL: one each in `reliability/test_audit_concurrency.py`, `test_leave_ledger_concurrency.py`, `test_lockout_concurrency.py` and `test_workflow_concurrency.py`, one each in `talent/test_learning_api.py` and `talent/test_recruiting_api.py` (row locking), and two in `integration/test_seed_sequences.py`. One needs `PEOPLEOS_PERF=1` (`analytics/test_forecast_perf.py`).

The seven failures of run 1 and what was done:

| # | Test | Root cause | Kind of fix | Where |
|---|---|---|---|---|
| 1 | `analytics/test_attrition_seed_auc.py::test_seeded_history_model_passes_the_activation_threshold` | `seed --history` stopped with `Unprocessable: Net pay of employee CV-10290 would be negative`. The history seed hires a person on 2026-06-30 (one employed day in June). The payroll seed gave that person a 5,000 salary advance that began in May. Since the pay run cuts the base pay of a part month (FR-PAY-009), net pay became negative and the run correctly refuses that. | **Code** (seed data) | `backend/app/modules/core_hr/payroll/seed.py` (`_advance_window`) |
| 2 | `integration/test_seed_cli.py::test_default_seed_has_no_leavers_and_history_flag_adds_them` | Same cause as 1: it seeds with `history=True`. | Code (same fix) | same |
| 3 | `integration/test_seed_cli.py::test_dashboard_seed_equals_the_month_by_month_computation` | Same cause as 1. | Code (same fix) | same |
| 4 | `integration/test_seed_cli.py::test_history_seed_keeps_positions_consistent` | Same cause as 1. | Code (same fix) | same |
| 5, 6 | `integration/test_seed_stability.py::test_base_seed_values_have_not_moved[40]` and `[240]` | The pinned digest of the base seed changed because the seed now has a new request type, `equipment_purchase` (FR-WORKFLOW-013), a new `xp_workflow_definition` row. Checked by computing the digest with that one row left out: it equals the old pins for both sizes (40 and 240). So nothing else moved. | **Test** (pins updated to the new correct state; the test still catches any other drift, and `test_digest_notices_a_changed_value` still passes) | `backend/tests/integration/test_seed_stability.py` |
| 7 | `talent/test_foundation_models.py::test_m2_0_migration_keeps_existing_rows_valid_and_round_trips` | The test starts `python -m alembic` as a subprocess. The subprocess ended with exit code 3221225794 (`0xC0000142`, Windows "DLL initialization failed"), before running any migration. The same test passed alone (14 of 14 in the file) and in run 2. This is a resource problem of the Windows machine, not a code or test defect. No change was made. The e2e notes of the same day record the same exit code from a crashed Chromium. | **None** (environmental, passed on rerun) | none |

**Regression tests for fix 1.** New file `backend/tests/core_hr/test_payroll_seed_history.py` (3 tests): two unit tests of `_advance_window` (hire on the 30th gives no advance in that month, exit on the 1st or in the middle of a month ends the window before the exit month, an advance wholly before a hire gives no window) and one test that seeds with `history=True` and checks that no seeded advance covers a month the person does not work in full. **Mutation check:** with the clamp to the first full month switched off, all three fail; restored, all pass. For fix 2 the existing `test_attrition_seed_auc.py` and `test_seed_cli.py` tests are the proof: they failed on `88accf5` and pass after the fix.

**Fix 1 changes seed data only.** Advance deductions are now shortened or dropped for people hired or leaving inside the 12-month window. The random draw for the advance start month is still made for every person, so later draws in the seed do not move. The deductions table is not part of the base seed digest (fix 5/6). The 5,000-employee seed with `--history` was not run after the fix; the check was the 240-employee seed.

On 2026-11-28, PostgreSQL passed 7 more tests than SQLite. The PostgreSQL-only tests ran there, and the SQLite-only test `test_sqlite_is_a_no_op` was skipped. The perf test `test_planning_time_on_5000_employees` is skipped on both databases without `PEOPLEOS_PERF=1`.

## Backend tests by category

The counts come from `uv run python -m pytest --collect-only -q -o addopts=""` on 2026-12-10 (main backend of `88accf5` plus the three new tests of fix 1). Each case of a parametrised test counts once. The column "28 Nov" keeps the earlier count (documentation agent, main at `3509ce9`).

| Category | Folder | Tests (10 Dec) | 28 Nov | What they prove |
|---|---|---|---|---|
| Unit | `tests/unit/` | 489 | 489 | Passwords, sessions, audit chain, access policy (every role and relationship, and the 37 new permissions), rate limiter, client IP, worker scheduler. Module 4: workflow state machine, copilot, scoring, sentiment. Module 2 pure rules: screening, pipeline, lifecycle checklists, performance cycle, goals and 360 feedback, learning, career. |
| Integration | `tests/integration/` | 62 | 61 | Login, role matrix, audit API, catalogue, directory, health, metrics, seed command, worker jobs, the **6 cross-module flows** and the seed id sequences |
| Module 4 | `tests/module4/` | 129 | 110 | Workflows (now with document processing and department steps), Copilot, decision support (now with two more recommendation kinds), engagement |
| Core HR (Module 1) | `tests/core_hr/` | 519 | 455 | HRIS, organisation, time and leave, payroll, self-service, the leave ledger, seed |
| Talent (Module 2) | `tests/talent/` | 388 | 372 | Recruiting, lifecycle, performance, learning, career and succession, port adapters, seed |
| Analytics (Module 3) | `tests/analytics/` | 421 | 396 | Dashboard, forecasts and scenarios, attrition model, skills. Most API tests use synthetic port fakes (`tests/analytics/fakes.py`). |
| Security | `tests/security/` | 21 | 13 | Every route requires auth, peer pay denied, CSRF, role escalation, headers, log privacy, payroll log privacy |
| Reliability | `tests/reliability/` | 10 | 10 | Commit before response, audit appends, lockout, outbox, approvals, leave ledger. **Four need PostgreSQL** and were skipped on SQLite. |
| Architecture | `tests/architecture/` | 130 | 126 | Layer and module rules, dependency matrix, table prefixes, single Alembic head, pure domain files, permission matrix against code, frozen skills port |
| **Total** | | **2,169** | **2,032** | 2,160 passed, 9 skipped, 0 failed on SQLite (2026-12-10, main `11e3ff6`); see the summary. The nine folder sums add up to 2,169. |

Tests that skip on SQLite, found in the code with `grep` for `skipif` (the lead's `-rs` list had 7 on the older commit): `reliability/test_audit_concurrency.py`, `reliability/test_lockout_concurrency.py`, `reliability/test_workflow_concurrency.py`, `reliability/test_leave_ledger_concurrency.py`, `talent/test_learning_api.py::test_two_workers_do_not_duplicate_reminders` and `talent/test_recruiting_api.py::test_two_concurrent_hires_do_not_exceed_headcount` need PostgreSQL. `integration/test_seed_sequences.py` has two more PostgreSQL-only tests, and `analytics/test_forecast_perf.py` runs only with `PEOPLEOS_PERF=1`. The first three passed on PostgreSQL on 2026-11-27. In the full PostgreSQL run of 2026-11-28 all of these PostgreSQL-only tests ran and passed. PostgreSQL passed 7 more tests than SQLite (2,030 against 2,023): the PostgreSQL-only tests ran there, and one SQLite-only test (`test_sqlite_is_a_no_op`) was skipped.

### Tests by slice (Modules 1–3)

**These slice counts are from 2026-11-28 and were not recomputed on 2026-12-10;** the folder totals in the category table above are current (for example `tests/core_hr/` is now 519, not 455). A script on 2026-11-28 added up the collected tests per file in `tests/core_hr`, `tests/talent` and `tests/analytics` and grouped the files by name. Tests of these modules that sit in `tests/unit`, `tests/integration` and `tests/security` are not in this table.

| Module | Slice | Tests |
|---|---|---|
| 1 | HRIS (`test_hris_*`, `test_document_limits`) | 137 |
| 1 | Organisation and positions (`test_org_*`) | 59 |
| 1 | Time, attendance and leave (`test_time_*`, `test_leave_ledger*`) | 102 |
| 1 | Payroll and benefits (`test_payroll_*`, with `test_payroll_hardening`) | 91 |
| 1 | Employee self-service (`test_ess_*`) | 56 |
| 1 | Core columns and the FTE rule (`test_core_columns`, `test_fte_rule`) | 10 |
| | Sum, `tests/core_hr/` | 455 |
| 2 | Recruiting and ATS (`test_recruiting_*`) | 80 |
| 2 | Onboarding and offboarding (`test_lifecycle_api`) | 74 |
| 2 | Performance and goals (`test_performance_*`) | 67 |
| 2 | Learning and development (`test_learning_api`) | 50 |
| 2 | Career and succession (`test_career_*`) | 87 |
| 2 | Foundation (`test_foundation_models`) | 14 |
| | Sum, `tests/talent/` | 372 |
| 3 | Dashboard (`test_dashboard_*`) | 67 |
| 3 | Planning: forecasts and scenarios (`test_forecast_*`, `test_scenario_*`) | 171 |
| 3 | Attrition (`test_attrition_*`, `test_ml`) | 73 |
| 3 | Skills (`test_skills_*`) | 85 |
| | Sum, `tests/analytics/` | 396 |

## Cross-module flow tests

`tests/integration/test_cross_module_flows.py` uses the real adapters and no fakes. It has five flows. Each follows one business event through the modules.

| Flow | Test | What it checks |
|---|---|---|
| Hire | `test_hire_decision_to_a_working_employee_in_every_module` | A hire decision in recruiting opens an onboarding case. Approval creates the employee in Module 1. The person shows up in HRIS, the org data, the directory and Module 3. |
| Offboarding | `test_offboarding_removes_the_person_and_moves_turnover` | Approving an offboarding case ends the job. The person leaves search. Module 3 turnover moves. |
| Leave | `test_approved_sick_leave_reaches_the_ledger_the_balance_and_module_3` | A sick leave request approved in Module 4 books the ledger and the balance. It also reaches the absence data that Module 3 reads. |
| Payroll | `test_payroll_run_and_pay_change_reach_module_3_labour_cost` | A pay change and an approved payroll run move labour cost in Module 3. |
| Performance | `test_released_review_cycle_reaches_the_module_3_rating_indicator` | A released review cycle in Module 2 moves the rating indicator in Module 3. |

**An integration defect found by these flows.** Module 4 booked an approved leave request in the balance and the ledger only. The leave never became an absence record, so the absenteeism indicator of Module 3 did not see it. The fix (commit `bf47742`) lets `LeaveLedger.book` take optional dates and write `hr_absence`. Regression tests: `core_hr/test_leave_ledger_absence.py::test_dated_sick_booking_is_unplanned_and_annual_booking_is_planned`, `::test_booking_without_dates_only_changes_the_balance`, `::test_overlap_with_an_existing_absence_is_not_counted_twice` and the leave flow above. No mutation check was run for this fix.

## Mutation checks

A green test proves nothing if it stays green after the code is broken. On 2026-11-28 the documentation agent copied `backend/app` and `backend/tests` into a throwaway folder and broke the code on purpose, one change at a time. It ran the tests that guard each rule and then restored the code. Each test file ran green before the change. The original files were not touched.

| Change made to the copy | Tests that failed |
|---|---|
| The first tax bracket limit moved from 158,000 to 158,001 (`payroll/calc.py`) | 8 in `core_hr/test_payroll_calc.py`, including `test_bracket_boundaries` |
| Four eyes switched off: the payroll approval check always passes (`payroll/domain.py: approval_block`) | 2: `core_hr/test_payroll_api.py::test_calculator_cannot_approve_own_run` and `core_hr/test_payroll_domain.py::test_four_eyes_rule` |
| Reading a personnel file allowed for everyone (`hris/domain.py: read_denial`), an IDOR | 4 in `core_hr/test_hris_api.py`, including `test_employee_reads_own_contract_not_others` |
| The attrition AUC floor lowered from 0.60 to 0 (`attrition/ml.py`) | 3: `test_activation_refused_below_auc_floor` in `test_ml.py` and in `test_attrition_api.py`, and `test_shuffled_labels_give_a_model_that_cannot_be_activated` |
| `gender` removed from the protected attributes (`analytics/domain.py`) | 3: `test_protected_attributes_cover_the_plan_list`, `test_guard_rejects_any_protected_attribute[gender]` and `test_protected_list_covers_the_plan` |
| Complementary suppression switched off (`analytics/domain.py: suppress_cells`), a difference attack | 11 across `test_dashboard_privacy.py`, `test_dashboard_api.py` and `test_skills_api.py` |

Six of six changes were caught. The slice authors ran other mutation checks. They are recorded only in commit messages, for example `b90dad3`. The agent did not repeat those.

## Performance measurements (2026-11-28)

All numbers come from one Windows laptop, SQLite, with the load generator absent. They are measurements, not benchmarks.

| What | How measured | Result |
|---|---|---|
| Forecast and scenario computing on about 5,000 employees | `PEOPLEOS_PERF=1 uv run python -m pytest tests/analytics/test_forecast_perf.py -s`, two runs, p95 of 10 calls each. Synthetic fakes. No HTTP, no database. | Company headcount 217 and 237 ms. Company labour cost 265 and 268 ms. Department labour cost 551 and 492 ms. Scenario with all levers 215 and 250 ms. The test limit is 1,500 ms. An earlier report gave 148 ms and 383 ms for two of these jobs. The documentation agent did not reproduce those two values. |
| Attrition model training on about 5,000 employees | `tests/analytics/test_ml.py::test_training_time_on_5000_employees`, two runs | The whole test took 5.64 s and 5.57 s. It builds more than 20,000 rows, caps training at 8,000 rows and asserts the fit takes under 20 s. The fit time alone is not printed. |
| Demo seed on SQLite (`time_seed.py`, one run each) | `seed_database(...)` on a file database | 240 employees 2.6 s. 5,000 employees 62.8 s. 5,000 employees with history 76.2 s. Earlier agent reports gave 2.4 s, 57.5 s and 70.3 s. The runs differ by about 10 %. On PostgreSQL 16.2 (lead, one run each): `--history` took 9.1 s, and the 5,000-employee mode took 133 s. |
| Dashboard `/indicators` at 5,000 employees | none | **Not measured.** The target in ADR-012 is p95 under 500 ms. |

## Defects found by testing (and fixed)

| Found by | Defect | Fix | Regression test |
|---|---|---|---|
| Architecture test | Package cycle `identity ↔ audit` | Audit router moved to `platform/audit_api.py` | `test_no_cycles_between_packages` |
| PostgreSQL run | Audit hash mismatch: PostgreSQL returned timestamps in +03:00 | Normalise to UTC before hashing/verifying | `test_audit_chain.py` on PostgreSQL |
| Concurrency test | Two first writers both inserted the chain head | `INSERT … ON CONFLICT DO NOTHING` + `FOR UPDATE` | `test_audit_concurrency.py` |
| Playwright | Sign-out sometimes left the user signed in (stale identity after cache clear) | Set identity to null on the live query | `auth.spec.ts` (3 consecutive green runs) |
| Benchmark | 401 straight after successful login: commit ran after response | `scope="function"` DB dependency | `test_commit_before_response.py` (fails without fix) |
| Score test (Module 4) | Per-skill maxima rounded separately summed to 100.1 | Largest-remainder allocation of tenths | `test_allocation_always_sums_to_100` |
| Concurrency test (Module 4) | Without the instance row lock, four parallel approvals all returned 200 (3/3 runs) | `SELECT … FOR UPDATE` on the request | `test_workflow_concurrency.py` |
| Browser check (Module 4) | Ask HR page crashed: newer Chromium returns a Promise from `scrollIntoView`, which React treated as an effect cleanup | Effect bodies use braces | manual + `e2e/module4.spec.ts` |
| Manual answer review (Module 4) | "every employee's salary" was not refused (no data leaked); "work from Spain" retrieved the payroll policy | Wider bulk pattern; query synonyms | `test_questions_about_other_people_are_refused_and_audited`, `test_prompt_injection_cannot_widen_scope` |
| Independent audit | Forgeable client IP, lockout race, enumeration via 423, 500s without headers | See [AUDIT_FINDINGS.md](AUDIT_FINDINGS.md) | `test_client_ip.py`, `test_lockout_concurrency.py` (failed 3/3 without fix), `test_lockout_after_failures`, `test_unhandled_error_is_sanitized` |
| First run on Windows (2026-11-27) | The pay date used `%-d`, which only works with glibc. On Windows it raises `ValueError`, so the payroll answer failed. | The day is built from `pay.day` | `test_payroll_question_shows_only_own_pay` reaches this line. No separate test. |
| Fix session 2026-11-27 | The scope guard missed "my manager", possessives such as "x's salary", names in lower case and CV-numbers | Wider patterns in `copilot/intents.py` | `test_other_person_questions_are_refused` (15 cases), `test_questions_about_own_data_are_not_refused` (10 cases) |
| Fix session 2026-11-27 | A person could accept or dismiss the recommendation they created | 403 and `access.denied` with reason `self_review` | `test_proposer_cannot_review_their_own_recommendation`, `test_hr_proposer_cannot_review_own_recommendation_either` |
| Fix session 2026-11-27 | Role matching scored employees one by one | Batched scorer with `heapq`. The results are equal. | `test_scorer_equals_score_for_random_inputs`, `test_match_ranking_equals_reference_ranking`. **The 300 ms target is still not met** (see Not covered). |
| Fix session 2026-11-27 | A step went to a manager who had no account or no approval permission, so the request waited for nobody. An HR administrator could be the only approver of their own request. | The step goes to the People team. If nobody else can approve, submit returns 409 `no_approver`. | `test_manager_without_account_routes_leave_to_people_team`, `test_inactive_manager_account_routes_to_people_team`, `test_hr_admin_leave_goes_to_another_hr_member_never_to_self`, `test_submit_fails_clearly_when_nobody_can_approve` |
| Fix session 2026-11-27 | A leave request type with wrong field types could be saved. A submit against it gave a 500. | The builder and the submit both return 422. | `test_builder_rejects_leave_types_with_unusable_fields`, `test_submit_against_a_broken_leave_definition_is_422_not_500` |
| Fix session 2026-11-27 | The same idempotency key with a different request body returned the first request | The body hash is stored in `request_hash`. A different body gives 422 `idempotency_key_reused`. Migration `e0cb7010ca5e`. | `test_reused_idempotency_key_with_different_content_is_rejected` |
| Fix session 2026-11-27 | Survey anonymity leaks: subtraction of group totals, two looks at live results, drafts read through results, the audit log naming a respondent, one query per account on open | Pooled "Other departments" group, results for managers only after close, 404 for drafts, no audit event for anonymous answers, constant query count | `tests/module4/test_engagement_privacy.py` (8 tests) |
| CI run (2026-11-24) | The end-to-end job failed. `wait-on` used a HEAD request and `/health/ready` returned 405. | `wait-on http-get://127.0.0.1:8000/health/ready`, and uvicorn binds to 127.0.0.1 | The CI runs of 2026-11-27 passed the e2e job. |
| Dashboard slice (2026-11-28) | One small hidden cell left the company total visible. Total minus the other cells then revealed a group of fewer than 5 people | The total is hidden when no partner cell can cover the hidden group (commit `0806d85`) | `analytics/test_dashboard_privacy.py::test_total_is_hidden_when_no_partner_cell_is_left` |
| Cross-module flow (2026-11-28) | Approved Module 4 leave never reached the absence data, so Module 3 absenteeism ignored it | `LeaveLedger.book` takes optional dates and writes `hr_absence` (commit `bf47742`) | `core_hr/test_leave_ledger_absence.py` (3 tests) and the leave flow in `integration/test_cross_module_flows.py` |
| Career slice (2026-11-28) | Readiness unit tests did not depend on the weights, so a change of weights left them green (found by a mutation check) | New unit test where the weights decide the result (commit `b90dad3`) | `unit/test_talent_career.py::test_readiness_is_weighted_share_of_met_skills` |
| Analytics tests (2026-11-28) | 12 analytics API tests read the rows that the demo seed had written | The fixture clears the seeded `pa_` rows and the tests run on fakes only (commits `03ae12d`, `6a3211c`) | `tests/analytics/` (396 tests) |
| Security audit (2026-11-28) | 360 feedback: a requester who names themself, the subject's manager and a friend as respondents could isolate one answer in the summary, and could read the summary while answers were still coming in | The asker and the managers above the subject cannot answer. Nobody reads the summary until the phase closes. The summary needs 5 answers. | `talent/test_performance_api.py::test_360_audit_attack_manager_and_colluder_cannot_isolate_an_answer` (written first and red, commit `3b5441f`), `::test_360_respondents_exclude_the_requester_and_the_subjects_managers`, `::test_360_summary_hidden_from_everyone_while_feedback_is_open` |
| Security audit (2026-11-28) | HR could enrol themself in a benefit plan or end their own enrolment | The `_not_self` check covers enrolment (403) | `core_hr/test_payroll_hardening.py::test_hr_cannot_enrol_self_in_a_benefit_plan`, `::test_hr_cannot_end_own_enrolment` |
| Security audit (2026-11-28) | A pay change dated inside an approved payroll period was accepted | 409 `period_locked` | `core_hr/test_payroll_hardening.py::test_pay_change_reaching_an_approved_period_is_refused` |
| Security audit (2026-11-28) | The same bonus or deduction could be entered twice. An entry could not be removed. | 409 `duplicate`. `DELETE` routes that stop at an approved run. | `core_hr/test_payroll_hardening.py::test_same_bonus_twice_is_a_conflict`, `::test_same_deduction_twice_is_a_conflict`, `::test_bonus_can_be_deleted_until_the_run_is_approved`, `::test_deduction_can_be_deleted_until_the_run_is_approved` |
| Security audit (2026-11-28) | A document title over 160 characters gave a 500. There was no limit on files per employee. | 422 for the title. Quota of 25 files and 25 MB (409). | `core_hr/test_document_limits.py::test_document_title_over_160_characters_is_a_422_not_a_500`, `::test_employee_cannot_keep_more_than_the_file_limit`, `::test_employee_cannot_keep_more_than_the_byte_limit` |
| Security audit (2026-11-28) | Two hire decisions at once could exceed the requisition headcount | The decision locks the requisition and counts under the lock (409 `requisition_full`) | `talent/test_recruiting_api.py::test_hire_beyond_headcount_is_refused_even_if_the_requisition_still_looks_open` (SQLite), `::test_two_concurrent_hires_do_not_exceed_headcount` (PostgreSQL) |
| Security audit (2026-11-28) | Reading the internal openings (GET) ran a company-wide scan that wrote notifications | The scan runs only in the worker job and in HR's sync | `talent/test_career_api.py::test_reading_openings_and_my_applications_never_runs_the_scan` |
| Security audit (2026-11-28) | `%` and `_` in the course search matched every course | The wildcards are escaped | `talent/test_learning_api.py::test_catalogue_search_treats_percent_and_underscore_as_text` |
| Documentation review (2026-11-28) | The org headcount counted a contractor as 1 FTE and the HRIS spells counted 0 | One rule: a contractor counts 1.0 (commit `d107647`) | `core_hr/test_fte_rule.py` (4 tests) |
| Full backend run (2026-12-10) | `seed --history` ended with "Net pay ... would be negative": a person hired on 30 June had a 5,000 advance, and the pay run cuts the base pay of a part month (FR-PAY-009). It broke 4 tests (3 in `test_seed_cli.py`, 1 in `test_attrition_seed_auc.py`) and the demo seed command. | The seed gives an advance only for months a person works in full (`_advance_window`, commit `b52bda7`) | `core_hr/test_payroll_seed_history.py` (3 tests; all 3 fail with the fix switched off) |
| Full backend run (2026-12-10) | The pinned base seed digest failed after the new request type `equipment_purchase` was added (a test out of date, not a behaviour defect) | Digests re-pinned after checking that without that one row they equal the old pins (commit `7aa6591`) | `integration/test_seed_stability.py` (2 cases) |
| PostgreSQL run (2026-11-28) | 16 tests failed on PostgreSQL. The seed inserts rows with explicit ids, so the id sequences stayed at 1 and inserts through the API collided (for example `pk_ta_goal`). The payroll log test compared a `Numeric` value with the wrong type. | `sync_id_sequences` runs once at the end of `seed()` (`backend/app/seed.py`). The log test compares with `Decimal`. Commit `5798bf9`. | `integration/test_seed_sequences.py` (5 tests, two need PostgreSQL). The 16 tests passed on PostgreSQL afterwards. |

Three groups of tests were committed before their fixes. Commit `c68dc2a` is marked as failing workflow tests. Commit `3a87dd3` is marked as red survey tests. Commit `3b5441f` is marked as red 360 anonymity tests. The fixes came in later commits. The tests of the other audit fixes were committed together with their fixes (for example `b28022f` and `04348ce`), so the red state was not recorded. No mutation check was run for the audit fixes. I did not run a mutation check for the Copilot scope fix, the self-review rule or the `%-d` fix. Mutation checks of 2026-11-28 are in their own section above.

## Requirement traceability

| Requirement | Architecture element | Implementation | Tests | Status |
|---|---|---|---|---|
| FR-PLAT-001 | Identity & Access | `identity/service.py`, `api.py`, `LoginPage.tsx` | `test_auth_api.py`, `LoginPage.test.tsx`, `auth.spec.ts` | Pass |
| FR-PLAT-002 | Session store | `identity/service.py: resolve, logout` | `test_sessions.py`, `test_logout_revokes_session`, `auth.spec.ts` | Pass |
| FR-PLAT-003 | Policy layer + role-aware UI | `permissions.py`, `deps.py: require`, `navigation.ts` | `test_authorization_api.py`, `AppShell.test.tsx`, `navigation.spec.ts` | Pass |
| FR-PLAT-004 | Audit | `audit/service.py`, `audit_api.py`, `AuditPage.tsx` | `test_audit_chain.py`, `test_audit_api.py`, `navigation.spec.ts` (auditor) | Pass |
| FR-PLAT-005 | Catalogue | `catalogue/catalogue.py`, `ModulePage.tsx` | `test_modules_api.py`, `navigation.spec.ts` | Pass |
| FR-PLAT-006 | Core HR port + adapter | `core_hr/*`, `DirectoryPage.tsx` | `test_directory_api.py`, `navigation.spec.ts` | Pass |
| FR-PLAT-007 | Health | `system_api.py` | `test_health.py` | Pass |
| QA-SEC-001…009 | see REQUIREMENTS.md | | security/, unit/, integration/ | Pass |
| QA-PRIV-001, 002 | Policy, logging | `policy.py`, `core/logging.py`, `core/db.py` | `test_field_level_minimisation`, `test_logging_privacy.py` | Pass |
| QA-PERF-001, 002 | Pagination, indexes | `core_hr/api.py` | `test_page_size_capped`; Locust | Pass / measured |
| QA-REL-001, 005 | Health, transactions | `system_api.py`, `deps.py: DB` | `test_health.py`, `test_commit_before_response.py` | Pass |
| QA-MOD-001, 002 | Module boundaries | `tests/architecture` | `test_module_boundaries.py` | Pass |
| QA-OBS-001, 002 | Middleware | `core/middleware.py`, `core/metrics.py` | `test_observability.py`, `test_headers.py` | Pass |
| FR-AI-001…006, QA-SEC-010, QA-PRIV-004, QA-REL-004 | Copilot, policy KB, LLMProvider | `experience/copilot/*`, `providers/*`, `CopilotPage.tsx` | `module4/test_copilot_api.py`, `module4/test_copilot_scope.py`, `unit/test_copilot_domain.py`, `module4.spec.ts` | Pass |
| FR-WORKFLOW-001…011, QA-REL-002/003 | Workflow engine, outbox, worker | `experience/workflows/*`, `platform/notifications/*`, `worker.py`, `features/requests/*`, `features/admin/*` | `module4/test_workflows_api.py`, `module4/test_workflow_routing_and_validation.py`, `unit/test_workflow_domain.py`, `reliability/test_outbox_relay.py`, `reliability/test_workflow_concurrency.py` (PostgreSQL), `module4.spec.ts` | Pass. The concurrency test is skipped on SQLite and passed on PostgreSQL on 2026-11-27 and again on 2026-11-28. FR-WORKFLOW-010 has one branch without a direct test. |
| FR-WORKFLOW-012, 013 | Not built | — | — | Not implemented |
| FR-DECISION-001…006 | Decision support, SkillsDirectory port | `experience/decision/*`, `modules/talent/*`, `features/growth/*`, `features/talent/*` | `module4/test_decision_api.py`, `module4/test_decision_match_equivalence.py`, `unit/test_decision_engagement_domain.py`, `module4.spec.ts` | Pass |
| FR-DECISION-007, 008 | Not built | — | — | Not implemented |
| QA-PERF-004 | Role matching | `decision/scoring.py: make_scorer`, `decision/service.py` | `module4/test_decision_match_equivalence.py` (correctness only) | **Not met** (about 1.1 to 1.4 s at 5,000 employees) |
| FR-ENGAGE-001…007, QA-PRIV-003 | Engagement | `experience/engagement/*`, `features/engagement/*` | `module4/test_engagement_api.py`, `module4/test_engagement_privacy.py`, `module4.spec.ts` | Pass, with known limits (see REQUIREMENTS.md) |
| QA-PERF-003 | Benchmark scenario `ExperienceUser` | `benchmarks/locustfile.py` | Locust | Measured (deterministic provider only) |
| FR-HRIS-*, FR-ORG-*, FR-TIME-*, FR-PAY-*, FR-ESS-* (Module 1) | Core HR slices | `core_hr/hris`, `org`, `attendance`, `payroll`, `ess`, `adapters.py`, `features/people`, `org`, `time`, `payroll`, `me` | `tests/core_hr/*`, `security/test_payroll_log_privacy.py`, `reliability/test_leave_ledger_concurrency.py` (PostgreSQL), `module1-*.spec.ts` | Pass on SQLite. FR-TIME-006 is partial: the proof ran once, in the full PostgreSQL run of 28 Nov 2026 on an embedded PostgreSQL 16.2; it is skipped on SQLite and has not run in CI. FR-PAY-009 and FR-ESS-009 are not built. e2e: 78 of 78 passed on SQLite (see the end-to-end row). |
| FR-ATS-*, FR-LIFE-*, FR-PERF-*, FR-LEARN-*, FR-CAREER-* (Module 2) | Talent slices | `talent/recruiting`, `lifecycle`, `performance`, `learning`, `career`, `adapters.py`, `hooks.py`, `features/recruiting`, `lifecycle`, `performance`, `learning`, `careers` | `tests/talent/*`, `unit/test_talent_*`, `architecture/test_skills_port_contract.py`, `integration/test_worker_jobs.py`, `recruiting.spec.ts`, `lifecycle.spec.ts`, `performance.spec.ts`, `learning.spec.ts`, `career.spec.ts` | Pass on SQLite. FR-ATS-009 and FR-CAREER-005 are partial. FR-LEARN-009 has a PostgreSQL-only test (see the PostgreSQL row). e2e: 78 of 78 passed on SQLite (see the end-to-end row). |
| FR-DASH-*, FR-FORECAST-*, FR-ATTR-*, FR-SKILL-*, FR-SCEN-* (Module 3) | Analytics slices | `analytics/dashboard`, `planning`, `attrition`, `skills`, `features/analytics` | `tests/analytics/*`, `integration/test_cross_module_flows.py`, `integration/test_seed_cli.py`, `analytics.spec.ts` | Pass on SQLite. FR-FORECAST-009 is not built. FR-ATTR-009 is partial. e2e: 78 of 78 passed on SQLite (see the end-to-end row). |
| T45 to T50 (audit fixes) | Per-resource policy, locks, escaped input | see THREAT_MODEL.md | `core_hr/test_payroll_hardening.py`, `core_hr/test_document_limits.py`, `talent/test_performance_api.py`, `talent/test_recruiting_api.py`, `talent/test_career_api.py` | Pass on SQLite. The hire race test needs PostgreSQL and passed in the full PostgreSQL run of 2026-11-28. |
| QA-SEC-011, QA-PRIV-005 to 009, QA-REL-006 to 008, QA-MOD-003, QA-PERF-005 to 008 | Four eyes, privacy of Modules 1–3, ledger, jobs, flows, module rules, performance | see REQUIREMENTS.md | see REQUIREMENTS.md | Pass or measured. QA-PERF-008 is not measured. QA-PRIV-008 and QA-REL-006 are partial. QA-REL-006: the proof ran once, in the full PostgreSQL run of 28 Nov 2026 on an embedded PostgreSQL 16.2; it is skipped on SQLite and has not run in CI. |

## Not covered

- **PostgreSQL:** the full backend package ran once on embedded PostgreSQL 16.2 (not the Docker image): 2,030 passed, 2 skipped, 0 failed. It has no pytest summary line, and the numbers come from counting progress characters. The 164-minute run was not repeated, and its duration may be inflated by a parallel Alembic run on the same server. Coverage was not measured on PostgreSQL. This run is from 28 Nov 2026 and was **not renewed** on 2026-12-10: the code has 134 more tests and four new Alembic revisions since, and none of them ran on PostgreSQL. Coverage was not measured at all on 2026-12-10.
- **End-to-end:** SQLite passed 78 of 78 twice on 2026-12-10 (main `88accf5`, with a seed wrapper) and twice more on main `2ece105` with the plain seed command (6.3 and 6.6 minutes); see the end-to-end row. PostgreSQL passed 78 of 78 twice with the permanent fixes.
- **CI:** no run exists after 2026-11-27 20:46 UTC, so no CI job has seen Modules 1–3.
- **Docker:** `docker compose up --build` was never run on this machine. The CI Docker job passed on 2026-11-27 without Modules 1–3. The compose `seed` job now runs `python -m app.seed --employees 240 --history`.
- **Coverage:** the 97.7 % figure (21,548 statements, 502 missed) was measured on 2026-11-28 on SQLite with scope `backend/app`. Coverage was not measured on PostgreSQL.
- **Audits:** `pip-audit` and `npm audit` were not re-run on 2026-11-28. `npm run lint` has no recorded result for 2026-11-28.
- **Analytics tests use fakes:** most dashboard, forecast, attrition and skills API tests run on synthetic port fakes. Only the six cross-module flows and the seed test use the real adapters.
- **Attrition model quality:** the model learns from synthetic data. The API tests use a data set with a planted signal. The AUC values prove the pipeline, not model quality. No test checks that the seeded model reaches AUC 0.60.
- **Dashboard speed:** not measured. No benchmark task covers the analytics routes.
- **Role matching over 5,000 employees** takes about 1.1 to 1.4 s (one measurement by the lead on 2026-11-27). The 300 ms target is not met. No repeatable benchmark covers it.
- **Retention of candidate data** is stored and never enforced, so no test covers deletion.
- **Mutation checks** were not repeated for the Copilot scope fix, the self-review rule and the `%-d` fix. The six checks of 2026-11-28 are listed above.
- No automated accessibility audit (axe). Manual review only. FR-ESS-008 (390 px) is proven by one unit test and an e2e spec (the e2e suite passed 78 of 78 on SQLite).
- No real language model was called. The OpenAI-compatible adapter is tested only with a fake transport.
- The e-mail notification channel is an interface (`ExternalSender`) without an implementation.
- Load tests run on one laptop with the load generator on the same machine. They cover Module 4 and the platform only.
