# Test Report

This report has two groups of results.

- Rows marked **2026-11-27** were run in the latest session. That machine runs Windows 11, Python 3.12.10, Node 26.13.0 and pytest 9.2.0. It has **no system PostgreSQL and no Docker**. For the PostgreSQL runs it used an embedded PostgreSQL 16.2 build (PyPI package `pgserver` 0.1.4, Windows binaries, local port 54329).
- All other rows come from the runs of **2026-11-24**. That machine ran macOS 26.3.1, Python 3.12.13, Node 24.10 and PostgreSQL 16.16.

On 2026-11-27 we ran the full backend suite and the end-to-end suite on that embedded PostgreSQL 16.2. This is not the Docker image of the Compose file. **Docker was not run.**

CI ran once on 2026-11-24 (`.github/workflows/ci.yml`). The backend, frontend and API-contract jobs passed. The end-to-end job failed. The cause was the health check. `wait-on` sent a HEAD request, and `/health/ready` answers only GET, so it returned 405. The fix is in the workflow now. **No CI run exists after the fix.**

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend, SQLite | `cd backend && uv run pytest` | **2026-11-27:** 390 collected; **387 passed, 3 skipped, 0 failed**. The three skipped tests need PostgreSQL. They passed on PostgreSQL (next row). |
| Backend, PostgreSQL 16 | `PEOPLEOS_TEST_DATABASE_URL=… uv run pytest` | **2026-11-27, embedded PostgreSQL 16.2 on Windows:** 390 collected; **390 passed, 0 skipped, 0 failed** (266 s). `tests/reliability` gave 9 passed here, against 6 passed and 3 skipped on SQLite. On 2026-11-24 the macOS run gave 331 passed, before the new tests existed. |
| Backend coverage (SQLite run) | `--cov=app` | **2026-11-27:** **97 %** of 4,199 statements (131 missed). Line coverage, measured. `app/worker.py` is at 0 %. |
| Backend lint / format / types | `ruff check`, `ruff format --check`, `mypy` | **2026-11-27:** clean / 131 files formatted / no issues in 89 files |
| Migrations vs. models | `alembic upgrade head`, `alembic check` | **2026-11-27:** three revisions apply, head is `e0cb7010ca5e`, no drift. This held on SQLite and on the embedded PostgreSQL 16.2. On 2026-11-24 the first two revisions were checked on PostgreSQL, including the downgrade. |
| Backend dependencies | `pip-audit` | 2026-11-24: no known vulnerabilities. Not re-run. |
| Frontend unit | `npm test` (Vitest) | **2026-11-27:** **35 passed** in 6 files |
| Frontend lint / types / build | `npm run lint`, `npm run typecheck`, `npm run build` | **2026-11-27:** clean / clean / built. Main chunk 582.37 kB, 184.73 kB gzip. Module 4 pages are lazy-loaded chunks. |
| Frontend dependencies | `npm audit --omit=dev --audit-level=high` | 2026-11-24: 0 vulnerabilities (after upgrading zod 3 → 4, which had a high-severity advisory). Not re-run. |
| End-to-end | `npx playwright test` against the running stack (API, outbox worker, Vite, PostgreSQL) | **2026-11-27:** 26 tests (12 platform + 14 Module 4), **6 consecutive green runs on SQLite** (Chromium, UTC): 4 runs first, then 2 runs on the final merged code (commit `bb7b1cf`, with the Talent Review button fix). **Then 2 consecutive green runs on the embedded PostgreSQL 16.2** (26 of 26 each, 1.5 and 1.4 min, API and outbox worker on PostgreSQL, Vite dev server, Chromium; the database was reset with `app.seed --reset` before the second run). |

## Backend tests by category

The counts are tests that pytest collects on 2026-11-27. Each case of a parametrised test counts once.

| Category | Folder | Tests | What they prove |
|---|---|---|---|
| Unit | `tests/unit/` | 198 | Password hashing, sessions, audit chain, access policy, rate limiter, client IP. **Module 4:** every state × action × guard of the workflow state machine, form validation, working days, assignment policy, intents and scope rules, chunking/BM25/citation guard, both LLM providers incl. fallback, scoring (breakdown sums to total, protected attributes absent), sentiment, aggregation. |
| Integration | `tests/integration/` | 36 | HTTP behaviour of login/logout/lockout/rate limit, role matrix, audit API, catalogue honesty, directory, health, request ids and metrics |
| Module 4 | `tests/module4/` | 110 | Workflows (leave end-to-end with balance booking, validation, reject, assignee-only decisions, no self-approval, two-step approval, fulfilment, idempotency, cancel, privacy, builder versions, approver routing, leave-form validation, idempotency-key reuse). Copilot (own data, 15 refused and 10 allowed phrasings, injection prompts, restricted policies, private history, no logging of questions, rate limit, versions). Decision support (scope, review, no self-review, batched ranking equals one-by-one scoring, schema without protected attributes). Engagement (anonymity, one response, suppression, difference attacks, feedback inbox, recognition, notifications). Demo seed. |
| Security | `tests/security/` | 12 | Every OpenAPI route requires auth (enumerated automatically, so all Module 4 routes are covered), peer pay denied, CSRF, role escalation, headers, log privacy |
| Reliability | `tests/reliability/` | 9 | Commit before response; parallel audit appends; parallel wrong passwords; **outbox crash/redelivery/give-up**; **parallel approvals decide once**. Three of these tests need PostgreSQL. They were skipped on SQLite and passed on PostgreSQL on 2026-11-27. They are guarded by `skipif` on the test URL. The `postgres` pytest marker is defined in `pyproject.toml` but no test uses it. |
| Architecture | `tests/architecture/` | 25 | Layer and module-boundary rules, data ownership, no package cycles |
| **Total** | | **390** | 387 passed, 3 skipped |

An earlier version of this table counted test functions, not cases. Its numbers do not match this table.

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
| CI run (2026-11-24) | The end-to-end job failed. `wait-on` used a HEAD request and `/health/ready` returned 405. | `wait-on http-get://127.0.0.1:8000/health/ready`, and uvicorn binds to 127.0.0.1 | None yet. A CI run after the fix is still needed. |

Two groups of tests were committed before their fixes. Commit `c68dc2a` is marked as failing workflow tests. Commit `3a87dd3` is marked as red survey tests. The fixes came in later commits. I did not run a mutation check for the Copilot scope fix, the self-review rule or the `%-d` fix. Backend code was not changed for this report.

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

## Not covered

- PostgreSQL ran on 2026-11-27 only as an embedded build (16.2, Windows, started from a PyPI package). It is not the PostgreSQL image of the Compose file. The 2026-11-24 PostgreSQL run used 16.16 on macOS.
- No CI run exists after the fix of the end-to-end job.
- Backend coverage was measured on SQLite on 2026-11-27. The 2026-11-24 value (97 %) came from a PostgreSQL run. Both round to 97 %. We did not measure coverage on the PostgreSQL run.
- Role matching over 5,000 employees takes about 1.1 to 1.4 s. The lead measured this once. No repeatable benchmark or test covers it. The 300 ms target is not met.
- The end-to-end suite ran six times on SQLite and twice on PostgreSQL. All eight runs passed 26 of 26. The last two SQLite runs used the final merged code, including the Talent Review button fix (the proposer no longer sees a Review button). The PostgreSQL runs used the code at commit `685ce73`.
- `npm audit` and `pip-audit` were not re-run on 2026-11-27.
- No automated accessibility audit (axe). Manual review only.
- `docker compose up --build` was not executed. Docker was unavailable on 2026-11-24 and is not installed now. The `worker` service is unverified in Compose.
- No real language model was called. The OpenAI-compatible adapter is tested only with a fake transport.
- The e-mail notification channel is an interface (`ExternalSender`) without an implementation.
- Load tests run on one laptop with the load generator on the same machine.
- The mutation check was not repeated for the Copilot scope fix, the self-review rule and the `%-d` fix.
