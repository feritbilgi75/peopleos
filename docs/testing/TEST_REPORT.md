# Test Report

All results below are from real local runs on **2026-11-24** (Module 4 included) (Apple M2 Pro, macOS 26.3.1, Python 3.12.13, Node 24.10, PostgreSQL 16.16). **CI has not been executed** (the repository has not been pushed); the workflow in `.github/workflows/ci.yml` runs the same commands.

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend, SQLite | `cd backend && uv run pytest` | **328 passed, 3 skipped** (the three PostgreSQL-only concurrency tests) |
| Backend, PostgreSQL 16 | `PEOPLEOS_TEST_DATABASE_URL=… uv run pytest` | **331 passed** |
| Backend coverage (PostgreSQL run) | `--cov=app` | **97 %** of 4,123 statements (line coverage; measured, not estimated) |
| Backend lint / format / types | `ruff check`, `ruff format --check`, `mypy` | clean / 127 files formatted / no issues in 89 files |
| Migrations vs. models | `alembic upgrade head`, `alembic check`, downgrade −1 and upgrade again (PostgreSQL) | no drift; both revisions apply and the Module 4 revision reverses |
| Backend dependencies | `pip-audit` | no known vulnerabilities |
| Frontend unit | `npm test` (Vitest) | **15 passed** |
| Frontend lint / types / build | `npm run lint`, `npm run typecheck`, `npm run build` | clean / clean / built (main chunk 574 kB, 182 kB gzip; Module 4 pages are lazy-loaded chunks) |
| Frontend dependencies | `npm audit --omit=dev --audit-level=high` | 0 vulnerabilities (after upgrading zod 3 → 4, which had a high-severity advisory) |
| End-to-end | `npx playwright test` against the running stack (API, outbox worker, Vite, PostgreSQL) | **22 passed** (12 platform + 10 Module 4), three consecutive runs, then once more after a reseed to regenerate screenshots |

## Backend tests by category

| Category | Files | Test functions (parametrised cases count once) | What they prove |
|---|---|---|---|
| Unit | `tests/unit/` | 43 | Password hashing, sessions, audit chain, access policy, rate limiter, client IP; **Module 4:** every state × action × guard of the workflow state machine, form validation, working days, assignment policy, intents and scope rules, chunking/BM25/citation guard, both LLM providers incl. fallback, scoring (breakdown sums to total, protected attributes absent), sentiment, aggregation |
| Integration | `tests/integration/` | 28 | HTTP behaviour of login/logout/lockout/rate limit, role matrix, audit API, catalogue honesty, directory, health, request ids and metrics |
| Module 4 | `tests/module4/` | 44 | Workflows (leave end-to-end with balance booking, validation, reject, assignee-only decisions, no self-approval, two-step approval, fulfilment, idempotency, cancel, privacy, builder versions), Copilot (own data, refusals, injection prompts, restricted policies, private history, no logging of questions, rate limit, versions), decision support (scope, review, schema without protected attributes), engagement (anonymity, one response, suppression, feedback inbox, recognition, notifications), demo seed |
| Security | `tests/security/` | 12 | Every OpenAPI route requires auth (enumerated automatically, so all Module 4 routes are covered), peer pay denied, CSRF, role escalation, headers, log privacy |
| Reliability | `tests/reliability/` | 9 | Commit before response; parallel audit appends; parallel wrong passwords; **outbox crash/redelivery/give-up**; **parallel approvals decide once** (last three groups partly PostgreSQL only) |
| Architecture | `tests/architecture/` | 8 | Layer and module-boundary rules, data ownership, no package cycles |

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
| FR-AI-001…006, QA-SEC-010, QA-PRIV-004, QA-REL-004 | Copilot, policy KB, LLMProvider | `experience/copilot/*`, `providers/*`, `CopilotPage.tsx` | `module4/test_copilot_api.py`, `unit/test_copilot_domain.py`, `module4.spec.ts` | Pass |
| FR-WORKFLOW-001…009, QA-REL-002/003 | Workflow engine, outbox, worker | `experience/workflows/*`, `platform/notifications/*`, `worker.py`, `features/requests/*`, `features/admin/*` | `module4/test_workflows_api.py`, `unit/test_workflow_domain.py`, `reliability/test_outbox_relay.py`, `reliability/test_workflow_concurrency.py`, `module4.spec.ts` | Pass |
| FR-DECISION-001…005 | Decision support, SkillsDirectory port | `experience/decision/*`, `modules/talent/*`, `features/growth/*`, `features/talent/*` | `module4/test_decision_api.py`, `unit/test_decision_engagement_domain.py`, `module4.spec.ts` | Pass |
| FR-ENGAGE-001…006, QA-PRIV-003 | Engagement | `experience/engagement/*`, `features/engagement/*` | `module4/test_engagement_api.py`, `module4.spec.ts` | Pass |
| QA-PERF-003 | Benchmark scenario `ExperienceUser` | `benchmarks/locustfile.py` | Locust | Measured (deterministic provider only) |

## Not covered

- No automated accessibility audit (axe) — manual review only.
- `docker compose up --build` was not executed (Docker daemon unavailable in the session); the new `worker` service is therefore also unverified in Compose.
- No real language model was called; the OpenAI-compatible adapter is tested only with a fake transport.
- The e-mail notification channel is an interface (`ExternalSender`) without an implementation.
- Load tests run on one laptop with the load generator on the same machine.
