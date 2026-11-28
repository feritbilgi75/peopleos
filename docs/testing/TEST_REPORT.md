# Test Report

This report mixes runs from three days. Each row says which day it comes from.

- **2026-11-24:** macOS 26.3.1, Python 3.12.13, Node 24.10, PostgreSQL 16.16.
- **2026-11-27:** Windows 11, Python 3.12.10, Node 26.13.0, pytest 9.2.0. The machine had no system PostgreSQL and no Docker. For the PostgreSQL runs it used an embedded PostgreSQL 16.2 build (PyPI package `pgserver` 0.1.4, local port 54329). All 390 tests of that day were Module 4 and platform tests.
- **2026-11-28:** Modules 1, 2 and 3 were built. The documentation agent counted tests and re-ran some suites on the same Windows machine. Rows say who ran what.

What this report does not claim:

- The tests of Modules 1–3 have **not been run on PostgreSQL**. The last PostgreSQL run (2026-11-27) was before they existed.
- The end-to-end specs of Modules 1–3 have no result in this report: [e2e sonucu şef tarafından eklenecek].
- Backend coverage and the full-suite pass count of 2026-11-28 come from the lead's runs on the main branch. The documentation agent did not repeat them.
- Docker was **not run on this machine**. The Docker smoke test passed in GitHub CI on 2026-11-27 (see below).

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend, SQLite | `cd backend && uv run python -m pytest` | **2026-11-28 (lead, main branch):** 1,999 tests; **1,993 passed, 6 skipped, 0 failed**. The documentation agent counted 1,999 with `--collect-only`, which matches. Five of the six skipped tests need PostgreSQL. The sixth is the timing test `test_forecast_perf.py`, which runs only with `PEOPLEOS_PERF=1`. |
| Backend, selected files | `uv run python -m pytest <files>` | **2026-11-28 (documentation agent, SQLite):** the files cited in the Module 1, 2 and 3 requirement rows all passed. Module 1 files: 396 passed, 1 skipped. Module 2 files: 575 passed, 1 skipped. Module 3 files: 414 passed, 1 skipped. The sets overlap. Output of the agents. |
| Backend, PostgreSQL 16 | `PEOPLEOS_TEST_DATABASE_URL=… uv run python -m pytest` | **Last run 2026-11-27, embedded PostgreSQL 16.2:** 390 of 390 passed. That was before Modules 1–3. **The 1,609 newer tests have not run on PostgreSQL.** The five PostgreSQL-only tests are listed below. |
| Backend coverage (SQLite run) | `uv run python -m pytest --cov=app` | **2026-11-28, from the agent report:** 21,446 statements, 513 missed, so 97.6 %, which rounds to 98 %. Line coverage. **To re-measure: run the command above (about 50 minutes).** [YENİDEN ÖLÇME] |
| Backend lint / format / types | `ruff check`, `ruff format --check`, `mypy` | 2026-11-27: clean. **Not re-run on 2026-11-28 by the documentation agent.** |
| Migrations vs. models | `alembic upgrade head`, `alembic check` | **2026-11-28 (documentation agent, SQLite):** 15 revisions apply, head is `m2_career`, `alembic check` finds no difference, and all 99 tables have the same column names as the models. `test_alembic_has_a_single_head` guards the single head. Not run on PostgreSQL. |
| Backend dependencies | `pip-audit` | 2026-11-24: no known vulnerabilities. Not re-run. |
| Frontend unit | `npm test` (Vitest) | **2026-11-28 (documentation agent):** **593 passed** in 50 files, 21 s. |
| Frontend lint / types / build | `npm run lint`, `npm run typecheck`, `npm run build` | 2026-11-27: clean. Not re-run on 2026-11-28. |
| Frontend dependencies | `npm audit --omit=dev --audit-level=high` | 2026-11-24: 0 vulnerabilities. Not re-run. |
| End-to-end, platform and Module 4 | `npx playwright test` (3 spec files: `auth`, `navigation`, `module4`) | **2026-11-27:** 26 tests. 6 consecutive green runs on SQLite and 2 on the embedded PostgreSQL 16.2. These specs were not re-run on 2026-11-28 by the documentation agent. |
| End-to-end, Modules 1–3 | `npx playwright test` (12 new spec files) | 51 `test(...)` blocks in 12 files: `module1-hris`, `module1-org`, `module1-time`, `module1-payroll`, `module1-ess`, `recruiting`, `lifecycle`, `performance`, `learning`, `career`, `analytics`, `integration`. **Result: [e2e sonucu şef tarafından eklenecek]** |
| Docker Compose | `docker compose up --build` | Not run on this machine. The CI job "Docker compose smoke test" **passed on 2026-11-27**: run 46065953231 on commit `fd3404f`. It builds the images, starts the stack, signs in through nginx and checks that the worker runs. The job did not run on Modules 1–3 code. |
| CI (GitHub Actions) | `.github/workflows/ci.yml` | **Checked with `gh run list` on 2026-11-28:** the five runs of 2026-11-27 (12:39 to 20:46 UTC) all have the result success. I read the job list of two runs. Backend, frontend, API contract and e2e passed in both. Docker passed in the last one. The run of 2026-11-24 failed in the e2e job, and that was fixed. **No CI run exists after 2026-11-27 20:46 UTC**, so none covers Modules 1–3. |

## Backend tests by category

The counts come from `uv run python -m pytest --collect-only -q` on 2026-11-28. Each case of a parametrised test counts once.

| Category | Folder | Tests | What they prove |
|---|---|---|---|
| Unit | `tests/unit/` | 487 | Passwords, sessions, audit chain, access policy (every role and relationship, and the 37 new permissions), rate limiter, client IP, worker scheduler. Module 4: workflow state machine, copilot, scoring, sentiment. Module 2 pure rules: screening, pipeline, lifecycle checklists, performance cycle, goals and 360 feedback, learning, career. |
| Integration | `tests/integration/` | 56 | Login, role matrix, audit API, catalogue, directory, health, metrics, seed command, worker jobs, and the **5 cross-module flows** |
| Module 4 | `tests/module4/` | 110 | Workflows, Copilot, decision support, engagement (unchanged since 2026-11-27) |
| Core HR (Module 1) | `tests/core_hr/` | 437 | HRIS, organisation, time and leave, payroll, self-service, the leave ledger, seed |
| Talent (Module 2) | `tests/talent/` | 364 | Recruiting, lifecycle, performance, learning, career and succession, port adapters, seed |
| Analytics (Module 3) | `tests/analytics/` | 396 | Dashboard, forecasts and scenarios, attrition model, skills. Most API tests use synthetic port fakes (`tests/analytics/fakes.py`). |
| Security | `tests/security/` | 13 | Every route requires auth, peer pay denied, CSRF, role escalation, headers, log privacy, payroll log privacy |
| Reliability | `tests/reliability/` | 10 | Commit before response, audit appends, lockout, outbox, approvals, leave ledger. **Four need PostgreSQL** and were skipped on SQLite. |
| Architecture | `tests/architecture/` | 126 | Layer and module rules, dependency matrix, table prefixes, single Alembic head, pure domain files, permission matrix against code, frozen skills port |
| **Total** | | **1,999** | 1,993 passed, 6 skipped (lead's run) |

The five PostgreSQL-only tests, found with `-rs` on SQLite on 2026-11-28: `reliability/test_audit_concurrency.py`, `reliability/test_lockout_concurrency.py`, `reliability/test_workflow_concurrency.py`, `reliability/test_leave_ledger_concurrency.py` and `talent/test_learning_api.py::test_two_workers_do_not_duplicate_reminders`. The first three passed on PostgreSQL on 2026-11-27. The last two are new and have never run there.

### Tests by slice (Modules 1–3)

A script counted the collected tests per file and added them up by slice on 2026-11-28. A few unit and architecture files belong to a slice and are counted there.

| Module | Slice | Tests |
|---|---|---|
| 1 | HRIS | 138 |
| 1 | Organisation and positions | 59 |
| 1 | Time, attendance and leave (with the ledger concurrency test) | 103 |
| 1 | Payroll and benefits (with the payroll log privacy test) | 83 |
| 1 | Employee self-service | 56 |
| 2 | Recruiting and ATS | 134 |
| 2 | Onboarding and offboarding | 114 |
| 2 | Performance and goals | 96 |
| 2 | Learning and development (with the skills port contract) | 76 |
| 2 | Career and succession | 133 |
| 2 | Foundation (tables, columns) | 14 |
| 3 | Dashboard | 67 |
| 3 | Planning (forecasts and scenarios) | 171 |
| 3 | Attrition | 73 |
| 3 | Skills | 85 |
| | Sum of the slices | 1,402 |
| | Platform, Module 4, cross-module, seed, architecture and the rest | 597 |
| | **Total** | **1,999** |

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
| Demo seed on SQLite (`time_seed.py`, one run each) | `seed_database(...)` on a file database | 240 employees 2.6 s. 5,000 employees 62.8 s. 5,000 employees with history 76.2 s. Earlier agent reports gave 2.4 s, 57.5 s and 70.3 s. The runs differ by about 10 %. PostgreSQL time was not measured. |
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

Two groups of tests were committed before their fixes. Commit `c68dc2a` is marked as failing workflow tests. Commit `3a87dd3` is marked as red survey tests. The fixes came in later commits. I did not run a mutation check for the Copilot scope fix, the self-review rule or the `%-d` fix. Mutation checks of 2026-11-28 are in their own section above.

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
| FR-WORKFLOW-001…011, QA-REL-002/003 | Workflow engine, outbox, worker | `experience/workflows/*`, `platform/notifications/*`, `worker.py`, `features/requests/*`, `features/admin/*` | `module4/test_workflows_api.py`, `module4/test_workflow_routing_and_validation.py`, `unit/test_workflow_domain.py`, `reliability/test_outbox_relay.py`, `reliability/test_workflow_concurrency.py` (PostgreSQL), `module4.spec.ts` | Pass. The concurrency test is skipped on SQLite and passed on PostgreSQL on 2026-11-27. FR-WORKFLOW-010 has one branch without a direct test. |
| FR-WORKFLOW-012, 013 | Not built | — | — | Not implemented |
| FR-DECISION-001…006 | Decision support, SkillsDirectory port | `experience/decision/*`, `modules/talent/*`, `features/growth/*`, `features/talent/*` | `module4/test_decision_api.py`, `module4/test_decision_match_equivalence.py`, `unit/test_decision_engagement_domain.py`, `module4.spec.ts` | Pass |
| FR-DECISION-007, 008 | Not built | — | — | Not implemented |
| QA-PERF-004 | Role matching | `decision/scoring.py: make_scorer`, `decision/service.py` | `module4/test_decision_match_equivalence.py` (correctness only) | **Not met** (about 1.1 to 1.4 s at 5,000 employees) |
| FR-ENGAGE-001…007, QA-PRIV-003 | Engagement | `experience/engagement/*`, `features/engagement/*` | `module4/test_engagement_api.py`, `module4/test_engagement_privacy.py`, `module4.spec.ts` | Pass, with known limits (see REQUIREMENTS.md) |
| QA-PERF-003 | Benchmark scenario `ExperienceUser` | `benchmarks/locustfile.py` | Locust | Measured (deterministic provider only) |
| FR-HRIS-*, FR-ORG-*, FR-TIME-*, FR-PAY-*, FR-ESS-* (Module 1) | Core HR slices | `core_hr/hris`, `org`, `attendance`, `payroll`, `ess`, `adapters.py`, `features/people`, `org`, `time`, `payroll`, `me` | `tests/core_hr/*`, `security/test_payroll_log_privacy.py`, `reliability/test_leave_ledger_concurrency.py` (PostgreSQL), `module1-*.spec.ts` | Pass on SQLite. FR-TIME-006 awaits a PostgreSQL run. FR-PAY-009 and FR-ESS-009 are not built. e2e: [e2e sonucu şef tarafından eklenecek] |
| FR-ATS-*, FR-LIFE-*, FR-PERF-*, FR-LEARN-*, FR-CAREER-* (Module 2) | Talent slices | `talent/recruiting`, `lifecycle`, `performance`, `learning`, `career`, `adapters.py`, `hooks.py`, `features/recruiting`, `lifecycle`, `performance`, `learning`, `careers` | `tests/talent/*`, `unit/test_talent_*`, `architecture/test_skills_port_contract.py`, `integration/test_worker_jobs.py`, `recruiting.spec.ts`, `lifecycle.spec.ts`, `performance.spec.ts`, `learning.spec.ts`, `career.spec.ts` | Pass on SQLite. FR-ATS-009 and FR-CAREER-005 are partial. FR-LEARN-009 has a PostgreSQL-only test. e2e: [e2e sonucu şef tarafından eklenecek] |
| FR-DASH-*, FR-FORECAST-*, FR-ATTR-*, FR-SKILL-*, FR-SCEN-* (Module 3) | Analytics slices | `analytics/dashboard`, `planning`, `attrition`, `skills`, `features/analytics` | `tests/analytics/*`, `integration/test_cross_module_flows.py`, `integration/test_seed_cli.py`, `analytics.spec.ts` | Pass on SQLite. FR-FORECAST-009 is not built. FR-ATTR-009 is partial. e2e: [e2e sonucu şef tarafından eklenecek] |
| QA-SEC-011, QA-PRIV-005 to 009, QA-REL-006 to 008, QA-MOD-003, QA-PERF-005 to 008 | Four eyes, privacy of Modules 1–3, ledger, jobs, flows, module rules, performance | see REQUIREMENTS.md | see REQUIREMENTS.md | Pass or measured. QA-PERF-008 is not measured. QA-PRIV-008 and QA-REL-006 are partial. |

## Not covered

- **PostgreSQL:** the tests of Modules 1–3 (1,609 of the 1,999 tests) never ran on PostgreSQL. This covers the two new PostgreSQL-only tests and the new migrations. The last PostgreSQL run (2026-11-27, 390 tests) used an embedded 16.2 build on Windows, not the Docker image.
- **End-to-end:** the 51 tests of the 12 new specs have no recorded result in this report. The 26 older tests last ran on 2026-11-27.
- **CI:** no run exists after 2026-11-27 20:46 UTC, so no CI job has seen Modules 1–3.
- **Docker:** `docker compose up --build` was never run on this machine. The CI Docker job passed on 2026-11-27 without Modules 1–3. The compose `seed` job still runs `python -m app.seed --employees 240` without `--history`.
- **Coverage:** the 97.6 % figure comes from an agent run of 2026-11-28 and was not repeated here. Coverage was not measured on PostgreSQL.
- **Lint, types, build, audits:** `ruff`, `mypy`, `npm run lint`, `npm run build`, `pip-audit` and `npm audit` were not re-run on 2026-11-28.
- **Analytics tests use fakes:** most dashboard, forecast, attrition and skills API tests run on synthetic port fakes. Only the five cross-module flows and the seed test use the real adapters.
- **Attrition model quality:** the model learns from synthetic data. The API tests use a data set with a planted signal. The AUC values prove the pipeline, not model quality. No test checks that the seeded model reaches AUC 0.60.
- **Dashboard speed:** not measured. No benchmark task covers the analytics routes.
- **Role matching over 5,000 employees** takes about 1.1 to 1.4 s (one measurement by the lead on 2026-11-27). The 300 ms target is not met. No repeatable benchmark covers it.
- **Retention of candidate data** is stored and never enforced, so no test covers deletion.
- **Mutation checks** were not repeated for the Copilot scope fix, the self-review rule and the `%-d` fix. The six checks of 2026-11-28 are listed above.
- No automated accessibility audit (axe). Manual review only. FR-ESS-008 (390 px) is proven by one unit test and an e2e spec without a recorded result.
- No real language model was called. The OpenAI-compatible adapter is tested only with a fake transport.
- The e-mail notification channel is an interface (`ExternalSender`) without an implementation.
- Load tests run on one laptop with the load generator on the same machine. They cover Module 4 and the platform only.
