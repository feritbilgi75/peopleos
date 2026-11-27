# PeopleOS — Project Status

_Last updated: 2026-11-27. Deadlines (PDF p.4): report + code **11 Dec 23:59**, presentation slides **12 Dec 23:59**._

## Current phase

Phases 0–8 are complete. **Module 4 is implemented** (decision of 2026-11-24, see RC-001). **That decision is superseded.** On 2026-11-27 the instructor wrote that all four HRM modules should be implemented. Modules 1–3 are **not implemented**. They exist only as architecture documents and as fictional fixtures that feed Module 4. On 2026-11-27 the code also got a round of fixes and the documents were brought in line with it.

- Phase 9, report and presentation:
  - **Report: exists.** `docs/report/PeopleOS_Report.pdf`, LaTeX, 30 pages (the limit). It covers Module 4 and the shared platform and says that Modules 1–3 are architecture only.
  - **Slides: not started.** `docs/presentation/` does not exist. The user will write them later.
- Phase 10, final audit: pending.

## Blocker

**Scope risk: the instructor now asks for all four modules.** Message of 2026-11-27: "all four HRM modules should be implemented." The earlier reading of the PDF (implement only Module 4, RC-001) no longer holds. Modules 1–3 are not built. The team has not decided whether to build them or how much. The message gives no scope, depth or grading detail. Details: [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md). The original message is not stored in the repository; the quote is the team's copy.

Remaining work:

1. Decide what to do about Modules 1–3. Ask the instructor if the scope is unclear. Then update requirements, report and slides.
2. Write the slides.
3. Run Docker and CI (see Pending).

## Done

- Assignment read. The Project #1 login design (scrypt, lockout, timing equalisation, hash-chained audit) was reviewed and ported.
- Requirements: clarifications, stakeholders and traceability, FR/QA catalogue with acceptance criteria, quality attribute scenarios, a light ATAM-style trade-off analysis.
- Architecture: alternatives and rationale, patterns with evidence, and a module catalogue for all four modules. Views: module, C&C and allocation. Also 8 sequence diagrams, 11 ADRs, a data dictionary, a threat model and a permission matrix.
- **10 Graphviz diagrams** (source, SVG and PNG), including the Module 4 ERD.
- Backend: Python 3.12, FastAPI, SQLAlchemy, Alembic and PostgreSQL. It has identity, sessions, RBAC and resource policy, an audit chain and a catalogue. It also has a Core HR port with a synthetic adapter, a directory, health checks, metrics and structured logging. The fictional seed supports 5,000 employees.
- Frontend: React, TypeScript, Tailwind, Radix and TanStack Query. It has brand assets, a design system, an app shell, login, overview, directory, audit log, system health, module pages, and 403 and 404 pages.
- Independent audit by a separate reviewer agent. All high and medium findings are fixed or documented in [AUDIT_FINDINGS.md](docs/testing/AUDIT_FINDINGS.md).
- Benchmarks (Locust, 10, 50 and 100 users, login) and a market comparison with sources.
- Docker Compose, Dockerfiles, nginx with CSP, CI workflow, README, CLAUDE.md, three project skills.

### Module 4 (built 2026-11-24)

- Workflow engine: the state machine is data. It has multi-step approvals, assignee-only decisions, no self-approval, leave booked through a Core HR write port, idempotency keys, row-lock concurrency control and a history.
- Request-type builder, transactional outbox, relay worker and in-app notification inbox.
- HR Copilot ("Ask HR"): deterministic intents, own-data facts and role-filtered BM25 retrieval over a versioned policy handbook. It has a citation guard, refusals for other people's data, a rate limit and private history.
- Optional OpenAI-compatible adapter with fallback.
- Decision support: weighted and explainable skill scoring, training suggestions, role matching, human review. Skills come from a synthetic Module 2 fixture.
- Engagement: anonymous surveys with k = 5 suppression, feedback inbox, recognition, lexicon sentiment.
- 13 new frontend screens and a notification bell.
- 26 screenshots in `docs/screenshots`.

### Fixes of 2026-11-27 (in the code, with tests)

- **Copilot:** the pay date no longer uses `%-d`, which fails on Windows. The scope guard now refuses questions about "my manager", possessives such as "x's salary", names in lower case and CV-numbers.
- **Decision support:** the person who created a recommendation cannot accept or dismiss it. The result is 403 and an `access.denied` audit event. Role matching is scored in one batch.
- **Workflows:** a step goes to the line manager only if that manager has an active account and the `workflow:approve` permission. If not, it goes to the People team. If nobody else can approve, submit returns 409 `no_approver`. Leave request types are checked when they are created and when a request is submitted (422). The same idempotency key with different content returns 422 `idempotency_key_reused`. The content hash is in the new column `xp_workflow_instance.request_hash` (migration `20261127_e0cb7010ca5e`).
- **Surveys:** departments with fewer than 5 respondents are pooled in "Other departments". The smallest visible department joins the pool when the pool is still too small. A manager without `engagement:manage` sees results only after the survey closes. A draft survey's results return 404 for that role. Anonymous answers write no `survey.responded` audit event. Opening a survey for one department uses a constant number of queries.
- **CI end-to-end job:** `wait-on` now polls `http-get://127.0.0.1:8000/health/ready`, and uvicorn binds to 127.0.0.1.
- **Frontend:** accessible heading links, paging, empty and error states, a Talent "Employee analysis" tab and a mobile Copilot history page.

## Test status

Details and commands are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md).

- Backend on SQLite, run 2026-11-27: 390 tests collected, **387 passed, 3 skipped, 0 failed**. The three skipped tests need PostgreSQL.
- **Backend on PostgreSQL, run 2026-11-27:** the full suite on an embedded PostgreSQL 16.2 (Windows, from a PyPI package, not the Docker image): **390 passed, 0 skipped, 0 failed**. The three concurrency tests passed there. `alembic upgrade head` reached `e0cb7010ca5e` and `alembic check` was clean.
- Backend coverage, run 2026-11-27 on SQLite: **97 %** of 4,199 statements.
- Lint, format and type checks of the backend are clean (`ruff`, `mypy`). Frontend lint, typecheck and build are clean.
- Frontend unit tests: **35 passed** in 6 files.
- End-to-end: 26 end-to-end tests, six consecutive green runs on SQLite on 2026-11-27 (all 26 of 26). The last two runs used the final merged code, including the Talent Review button fix. On the same day the suite also ran twice in a row on the embedded PostgreSQL 16.2, and both runs passed 26 of 26.
- The three PostgreSQL-only tests are guarded by `skipif`. The `postgres` pytest marker is defined but no test uses it. This machine has no Docker, so the Compose stack and the PostgreSQL image were not run.
- **CI:** it ran on 2026-11-24. The backend, frontend and API-contract jobs were green. The end-to-end job was red because `wait-on` sent a HEAD request and the health endpoint returned 405. The fix is made. **No CI run after the fix exists yet.**

## Pending

1. Push to GitHub and get a CI run after the end-to-end fix. Confirm that all jobs are green.
2. Optional: repeat the PostgreSQL suite on a standard PostgreSQL 16 install or the Docker image. The embedded 16.2 build passed on 2026-11-27.
3. Run `docker compose up --build` once with Docker Desktop running. It is written but **not verified**. It includes the `worker` service.
4. Report (30 pages at most): done as a first full version, 30 pages (the limit) in `docs/report/`. It must change if the team builds Modules 1–3.
5. Write the slides (15 minutes at most) in `docs/presentation/`. Not started.
9. **Decide on Modules 1–3** (instructor message of 2026-11-27). Not implemented; see Blocker.
6. The work-assignment table is filled and the cover lists the team with all student IDs ([ALLOCATION_VIEWS.md](docs/architecture/ALLOCATION_VIEWS.md) §3). No placeholder is left.
7. Automated accessibility audit (axe). Not done.
8. Optional: try the OpenAI-compatible adapter against a real or local model. This needs a decision on provider and data agreement. Only a fake transport has been tested.

## Assumptions

- A Python backend with a TypeScript browser client satisfies "Code should be Python or Go" (RC-002).
- ~~"Marketing Automation Module" means Module 4 (RC-001, 2026-11-24).~~ **Superseded 2026-11-27:** the instructor asked for all four modules. Module 4 alone no longer meets the stated scope.
- Synthetic skills data is acceptable input for decision support.
- Synthetic Core HR data is acceptable to support the implemented module.
- A benchmark on a developer laptop is acceptable as a benchmark. Competitor performance is not public.

## Known limitations

These are open. None of them is fixed.

### Platform

- The login rate limiter and the metrics are in one process. Production needs Redis and OpenTelemetry.
- There is no MFA. Project #1 had TOTP, and it is recommended for production.
- Someone else can lock an account on purpose (accepted trade-off, T24).
- The CSRF token is not bound to the session (T25). There is no login CSRF protection beyond SameSite=Strict.
- Expired sessions are not purged. The limiter key map has no bound when many distinct IPs appear.
- The audit chain detects tampering but cannot prevent it. There is no external anchor.
- The main JavaScript chunk is 582 kB (185 kB gzip). Module 4 pages load as separate chunks.
- The Docker path and CI after the fix are unverified (see Pending).

### Module 4

- The Copilot is rule-based by default. No real language model has been evaluated.
- There is no circuit breaker on the optional provider.
- The Copilot rate limit works in one process only.
- Notifications are in-app only. There is no e-mail sender, and the worker process must run. There is no alert on outbox age.
- The workflow builder is form-based, not drag and drop. There is no `failed` workflow state.
- Policy retrieval is lexical (BM25), not semantic.
- **Role matching is too slow at 5,000 employees.** It takes about 1.1 to 1.4 s. The target is 300 ms and it is **not met**. The scoring is batched. The remaining time is in the `core_hr` and `talent` adapters. The lead measured this once. No repeatable benchmark covers it.
- **Surveys:**
  - Survey anonymity does not protect against a database insider (T27).
  - HR results and the feedback inbox are live while a survey is open. HR can look twice and subtract the two views. This is tracked with T27.
  - A visible group with written answers can have fewer than 5 people.
  - A manager can read the title and questions of an open survey that is not aimed at their department, through the results endpoint.
- **Workflows:**
  - An approved leave request cannot be cancelled, and the days are not given back. The state machine has no such move.
  - In a request with several steps, the next step may have no approver. Then the previous approver gets 409 and the request stays on that step.
  - Tasks assigned earlier to a person without an account were not moved.
- **PDF items not built** (see REQUIREMENTS.md). Modules 1–3 are also not built; see Blocker.
  - 4.2.2 document processing (FR-WORKFLOW-012) and cross-departmental processes (FR-WORKFLOW-013).
  - 4.2.3 recruitment recommendations (FR-DECISION-007) and workforce allocation (FR-DECISION-008).

## Skills / tools

Used: the `frontend-design` skill, the built-in browser, Playwright, Graphviz, PostgreSQL (2026-11-24 on macOS, 2026-11-27 an embedded build on Windows), Locust, web search and one independent reviewer subagent. The skill guided the Module 4 screens. Available but not installed: the `feature-dev`, `security-guidance` and `code-review` plugins. The user must install them. Details: [docs/DEVELOPMENT_CAPABILITIES.md](docs/DEVELOPMENT_CAPABILITIES.md).

## Next actions

1. Decide about Modules 1–3. Store the instructor's 2026-11-27 message in the repository if the original is available.
2. Push and read the CI result. Fix the end-to-end job again if it is still red.
3. On a machine with Docker, run `docker compose up --build`. Record the result here and in the test report.
4. Write the slides from `docs/`. Update the report if the scope changes. Use the `peopleos-release-audit` skill before submitting.
