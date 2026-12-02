# PeopleOS — Project Status

_Last updated: 2026-11-28. Deadlines (PDF p.4): report + code **11 Dec 23:59**, presentation slides **12 Dec 23:59**._

## Current phase

All four HRM modules are implemented. Module 4 was built on 2026-11-24. On 2026-11-27 the instructor wrote that all four modules should be implemented (RC-001 superseded, see [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md)). The updated handout (PDF creation date 2026-12-01) now says "Implement the whole HRM.", which matches this scope. On 2026-11-28 Modules 1, 2 and 3 were built in 15 slices, one for each PDF item (1.2.1–1.2.5, 2.2.1–2.2.5, 3.2.1–3.2.5). A security audit of the same day found problems in Modules 1 and 2. They are fixed, each with a test (T45–T50 in the threat model, and changes to T12, T32 and T35). The payroll screens for pay history, change pay, bonus, deduction and delete were added. The plans are in `docs/architecture/plans/`. File ownership of the work packages is in `plans/OWNERSHIP.md`. The design decision for Module 3 is [ADR-012](docs/adr/ADR-012-analytics-reads-through-ports.md).

- Phase 9, report and presentation:
  - **Report: exists but is out of date.** `docs/report/PeopleOS_Report.pdf` (LaTeX, 30 pages) still says that Modules 1–3 are architecture only. It is rewritten for four modules in a separate task.
  - **Slides: not started.** `docs/presentation/` does not exist. The user writes them.
- Phase 10, final audit: pending.

## Blocker

There is no blocker now. The scope question of 2026-11-27 (all four modules) is answered in code: all four are built. One risk stays: the instructor gave no depth or grading detail, and the confirmation e-mail is pending (item 5 below).

## Pending

Both items below were open until 2026-11-28 and are now closed. They stay here with their results.

1. **PostgreSQL, full backend package.** On 2026-11-28 the whole package ran on PostgreSQL 16.2 (embedded `pgserver`, port 54329). Result: 2,032 collected, 2,030 passed, 2 skipped, 0 failed, in 164 minutes. The numbers come from counting progress characters, because pytest printed no summary line (see the test report). The run was not repeated. Migrations are verified on PostgreSQL (see Test status).
2. **End-to-end suite.** 78 `test(...)` blocks in 15 spec files. Result: SQLite: 78 of 78 passed twice on the main branch (commit a88fb82), with `alembic upgrade head` and `seed --reset --history` before each run. One run takes about 5.5 minutes. PostgreSQL 16.2: 78 of 78 passed in each of two runs (7.1 and 7.6 minutes) with the permanent fixes, after `seed --reset --history`. An earlier PostgreSQL run had used a temporary fix.
3. **Report** (`docs/report/`): rewrite for four modules. Use the numbers in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). Separate task.
4. **Slides** (15 minutes at most) in `docs/presentation/`. The user writes them. Deadline 12 Dec 23:59.
5. **Repository visibility.** The report links to the code. Whether the repository is visible to the instructor is the user's decision.
6. **Get the instructor's confirmation by e-mail** of the four-module scope and the depth we chose. The 2026-11-27 message gave no depth or grading detail. The original message is not stored in the repository.
7. **Push and read a CI run.** No CI run exists after 2026-11-27 20:46 UTC (checked on 2026-11-28), so none has seen Modules 1–3.
8. **Repeat the backend coverage run** after every change with `cd backend && uv run python -m pytest --cov=app` (about 50 minutes). The last value (97.7 %) was measured on 2026-11-28 on the main branch.
9. Automated accessibility audit (axe). Not done.
10. Optional: try the OpenAI-compatible adapter against a real or local model. This needs a decision on provider and data agreement. Only a fake transport has been tested.
11. Optional: run the Docker path (`docker compose up --build`). This machine has no Docker.

## Done

- Assignment read. The Project #1 login design (scrypt, lockout, timing equalisation, hash-chained audit) was reviewed and ported.
- Requirements: clarifications, stakeholders and traceability, FR/QA catalogue with acceptance criteria, quality attribute scenarios, a light ATAM-style trade-off analysis. [REQUIREMENTS.md](docs/requirements/REQUIREMENTS.md) now lists every one of the 15 PDF items of Modules 1–3 as rows, each with real test names.
- Architecture: alternatives and rationale, patterns with evidence, and a module catalogue for all four modules. Views: module, C&C and allocation. Also 8 sequence diagrams and 12 ADRs. The data dictionary covers 99 tables. The threat model has T1–T50. The permission matrix has 52 permissions, and a test checks all of them against the code.
- 18 Graphviz diagrams (source, SVG and PNG). They include data models for Modules 1–4 and were redrawn on 2026-11-28.
- Backend: Python 3.12, FastAPI, SQLAlchemy, Alembic and PostgreSQL. 265 REST operations. 15 Alembic revisions, head `m2_career`.
- Frontend: React, TypeScript, Tailwind, Radix and TanStack Query. Screens for every slice of the four modules, with menu groups and breadcrumbs.
- Independent audit by a separate reviewer agent. All high and medium findings are fixed or documented in [AUDIT_FINDINGS.md](docs/testing/AUDIT_FINDINGS.md).
- Benchmarks (Locust, 10, 50 and 100 users, login) and a market comparison with sources. They cover the platform and Module 4 only.
- Docker Compose, Dockerfiles, nginx with CSP, CI workflow, README, CLAUDE.md, three project skills.

### Module 1: Core HR (built 2026-11-28, 5 slices)

- HRIS: hire, edit with job history, contracts, qualifications, personnel documents, termination. Contracts and documents are self or HR only.
- Organisation: department tree, positions with budgeted FTE, reporting lines, headcount. Module 4 approval routing follows a changed reporting line.
- Time and leave: clock and manual time, timesheets with overtime, absences, flexible work, an append-only leave ledger, yearly entitlement.
- Payroll: pay changes, bonuses, deductions (create and delete, with a duplicate guard), benefits, monthly runs with ten fixed steps, four-eyes approval, payslips, statutory report. The Pay tab shows pay history and has the change pay, bonus, deduction and remove dialogs. Rates are fictional.
- Self-service: "My HR", own time, payslips, documents, bank change request with HR approval, team view for managers.
- 71 REST operations under `/api/v1/hr`. 20 new tables.

### Module 2: Talent (built 2026-11-28, 5 slices)

- Recruiting: requisitions, candidates, CV screening with an explained score, interviews, pipeline, hire decision.
- Onboarding and offboarding: checklist templates, cases, tasks, document status, access grants. Approval creates or ends the employee in Module 1.
- Performance: review cycles, goal tree, reviews, calibration, anonymous 360 feedback, notes.
- Learning: course catalogue, programs, enrolments, skill assessments, certifications with reminders. The `SkillsDirectory` port that Module 4 reads keeps its shape.
- Career: paths, targets, internal openings, potential suggestions, succession plans.
- 113 REST operations under `/api/v1/talent`. 42 new tables. Three scheduled worker jobs.

### Module 3: People analytics (built 2026-11-28, 5 slices)

- Dashboard with 12 indicators, small-group suppression and snapshots.
- Forecasts with two methods, staffing gap and capacity.
- Attrition model: logistic regression in pure Python, trained on synthetic data, human review of every score.
- Skills supply, gaps and role coverage. Role matching comes from Module 4 through the `RoleMatcher` port.
- Scenarios for hiring, restructuring and pay raises.
- 28 REST operations under `/api/v1/analytics`. 6 new tables. The module reads the others through ports at request time.

### Cross-module work (2026-11-28)

- 19 cross-module ports, wired in `app/container.py`.
- Five flow tests with the real adapters: hire, offboarding, leave, payroll, performance review.
- An integration defect was found and fixed: approved Module 4 leave never reached the absence data that Module 3 reads.
- The demo seed creates data for all modules. `--history` adds 24 months of leavers and trains the attrition model.

### Module 4 (built 2026-11-24)

- Workflow engine, request-type builder, transactional outbox, relay worker and in-app notifications.
- HR Copilot ("Ask HR") with a scope guard, a citation guard, a rate limit and private history. Optional OpenAI-compatible adapter with fallback.
- Decision support: skill scoring, training suggestions, role matching, human review. Skills now come from the real Module 2 data.
- Engagement: anonymous surveys with k = 5 suppression, feedback inbox, recognition, lexicon sentiment.
- 13 frontend screens and a notification bell.
- `docs/screenshots` holds 66 PNG files for the platform and all four modules (counted with `ls docs/screenshots | wc -l`). Screenshots 27–66 were added for Modules 1–3.

### Fixes of 2026-11-27 (in the code, with tests)

- **Copilot:** the pay date no longer uses `%-d`, which fails on Windows. The scope guard now refuses questions about "my manager", possessives such as "x's salary", names in lower case and CV-numbers.
- **Decision support:** the person who created a recommendation cannot accept or dismiss it. The result is 403 and an `access.denied` audit event. Role matching is scored in one batch.
- **Workflows:** a step goes to the line manager only if that manager has an active account and the `workflow:approve` permission. If not, it goes to the People team. If nobody else can approve, submit returns 409 `no_approver`. Leave request types are checked when they are created and when a request is submitted (422). The same idempotency key with different content returns 422 `idempotency_key_reused`. The content hash is in the new column `xp_workflow_instance.request_hash` (migration `20261127_e0cb7010ca5e`).
- **Surveys:** departments with fewer than 5 respondents are pooled in "Other departments". The smallest visible department joins the pool when the pool is still too small. A manager without `engagement:manage` sees results only after the survey closes. A draft survey's results return 404 for that role. Anonymous answers write no `survey.responded` audit event. Opening a survey for one department uses a constant number of queries.
- **CI end-to-end job:** `wait-on` now polls `http-get://127.0.0.1:8000/health/ready`, and uvicorn binds to 127.0.0.1.
- **Frontend:** accessible heading links, paging, empty and error states, a Talent "Employee analysis" tab and a mobile Copilot history page.

### Fixes of 2026-11-28 (security audit, in the code, with tests)

Each item has its tests in the [threat model](docs/security/THREAT_MODEL.md) (T45–T50) and the [requirements](docs/requirements/REQUIREMENTS.md).

- **360 feedback anonymity:** the person who asks and the managers above the subject cannot answer. Nobody, HR included, reads the summary until the feedback phase closes. A summary needs at least 5 answers (it was 3).
- **Benefits:** HR cannot enrol themself in a plan or end their own enrolment (403).
- **Payroll:** a pay change that reaches an approved period returns 409 `period_locked`. The same bonus or deduction twice returns 409 `duplicate`. A bonus or deduction can be deleted until an approved run used it.
- **Documents:** a title over 160 characters returns 422. An employee keeps at most 25 files and 25 MB.
- **Recruiting:** a hire decision locks the requisition, so two parallel hires cannot exceed the headcount (409 `requisition_full`).
- **Careers:** reading the openings or my applications (GET) no longer runs the mobility scan. The worker and HR's sync run it.
- **Learning:** `%`, `_` and `\` in the course search are plain text.
- **FTE:** one rule for the org headcount, the HRIS spells and Module 3. A full-time person counts 1.0, a part-time person 0.5 and a contractor 1.0 (`core_hr/test_fte_rule.py`).
- **Compose and CI:** the demo seed and the e2e job use `--history`.

## Test status

Details and commands are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). The sources are named there.

- Backend on SQLite, 2026-11-28 (lead, main branch): **2,032 collected, 2,023 passed, 9 skipped**, 0 failed. The skipped tests need PostgreSQL or are a timing test that runs only with `PEOPLEOS_PERF=1`.
- Backend by folder (collected, 2,032): `unit` 489, `integration` 61, `module4` 110, `core_hr` 455, `talent` 372, `analytics` 396, `security` 13, `reliability` 10, `architecture` 126.
- Lint and types, 2026-11-28 (lead, main branch): `ruff check` clean, `ruff format` clean (349 files), `mypy` clean (228 source files).
- Migrations: one head, `m2_career`. `alembic check` says "No new upgrade operations detected" on SQLite. On PostgreSQL 16.2, `upgrade head`, `check`, `downgrade` and `upgrade` again ran clean, and the schema dump equals the SQLite one. On 28 Nov, database `peopleos_dev`: `upgrade head` clean, `current` is `m2_career`, `alembic check` finds no new operations.
- **Backend on PostgreSQL 16.2** (embedded `pgserver`, port 54329), 2026-11-28: the full package ran on main commit `aa54813` (later commits are documents only). Result: 2,032 collected, **2,030 passed, 2 skipped**, 0 failed, in 9,889 s (164 minutes), which a parallel Alembic run on the same server may have lengthened. pytest printed no summary line (`-q` in `addopts` plus `-q` on the command line gave `-qq`). We counted 2,030 dots, 2 `s` and no `F` or `E`; `--collect-only` gave 2,032. The two skips are the timing test (`PEOPLEOS_PERF=1`) and the SQLite-only `test_sqlite_is_a_no_op`. PostgreSQL passed 7 more tests than SQLite, because the PostgreSQL-only tests ran. An earlier run had 16 failures from seed id sequences. They are fixed (`sync_id_sequences` in `backend/app/seed.py`) and pass. The seed with `--history` took 9.1 s on PostgreSQL and the 5,000-employee mode took 133 s. The worker ran its three jobs without errors.
- Backend coverage: **97.7 %** (97.67 %) of 21,548 statements (502 missed). Measured on 2026-11-28 with `pytest --cov=app` (scope `backend/app`, SQLite, full package, main branch).
- Frontend (lead, main branch, 2026-11-28): **649 Vitest tests passed** in 52 files. `tsc` 0 errors. `vite build` clean.
- End-to-end: 78 tests in 15 spec files. SQLite: 78 of 78 passed twice on the main branch, about 5.5 minutes per run, after `alembic upgrade head` and `seed --reset --history`. An older run passed 77 of 77 twice; the 78th test (pay change, bonus and deduction, commit 7ee28e5) came later. PostgreSQL 16.2: 78 of 78 passed in each of two runs (428 s and 460 s), with the permanent fixes in the code and `seed --reset --history` before each run. An earlier PostgreSQL run had used a temporary fix for three outdated expectations.
- Mutation checks: six deliberate code changes (tax bracket, four eyes, IDOR on personnel files, AUC floor, protected attribute list, difference-attack suppression). Every one made tests fail. See the test report. The audit fixes of 2026-11-28 had no mutation check.
- Performance, measured 2026-11-28 on a laptop: forecasts and scenarios on 5,000 employees took 215 to 551 ms (fakes only). Attrition training on 5,000 employees: the test takes 5.6 s. The demo seed for 5,000 employees took 62.8 s, and 76.2 s with `--history` (SQLite). Dashboard speed is not measured.
- **CI:** five runs on 2026-11-27 succeeded. The Docker smoke test passed in the last one (run 46065953231). No run exists after that. This machine has no Docker, so `docker compose up --build` was never run here.

## Assumptions

- A Python backend with a TypeScript browser client satisfies "Code should be Python or Go" (RC-002).
- ~~"Marketing Automation Module" means Module 4 (RC-001, 2026-11-24).~~ **Superseded 2026-11-27:** the instructor asked for all four modules. The updated handout (2026-12-01) says "Implement the whole HRM." We read this as: all four modules are implemented, each PDF item at the depth of one vertical slice.
- Synthetic data is acceptable. All data is fictional (company "Corvane Industries") and comes from the seed.
- Payroll uses fictional rates and fictional brackets. It is not a legal payroll engine.
- The attrition model learns from synthetic data, so its numbers say nothing about real people.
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
- Notifications are in-app only. There is no e-mail sender, and the worker process must run. There is no alert on outbox age.
- The Docker path was not run on the development machine. The `seed` job in `docker-compose.yml` passes `--history`.

### Module 1: Core HR

- Pay for part of a month is not calculated. A person who joins or leaves mid-month gets a full month (FR-PAY-009).
- Payroll reads no time data. Overtime and unpaid absence do not change pay.
- Payroll rates and brackets are fictional constants.
- Bonuses and deductions can be created and deleted, not edited. A delete is refused once an approved run used the entry.
- There is no public holiday calendar. Working days are Monday to Friday.
- There is no HR-approved change of name or work e-mail (FR-ESS-009).
- Personnel documents are stored in the database: 2 MB per file, 25 files and 25 MB per employee. There is no virus scan.
- Leave requests and approval stay in Module 4 on purpose (FR-TIME-009).
- The concurrency test for the leave ledger needs PostgreSQL. FR-TIME-006 stays partial: the proof ran once, in the full PostgreSQL run of 28 Nov 2026 on an embedded PostgreSQL 16.2; it is skipped on SQLite and has not run in CI.

### Module 2: Talent

- Candidate retention dates are stored and nothing deletes data (FR-ATS-009).
- CVs are plain text. There is no file upload and no parsing. Screening is keyword matching.
- Access grants are records. No IT system is called when access is granted or revoked.
- Onboarding and offboarding documents have a status, not a file.
- Approval of onboarding and offboarding is a step inside Module 2. It does not use the Module 4 workflow engine.
- 360 feedback has limits. The request row says who answered, so a database administrator can see it. Comments can reveal their writer.
- No job reminds people of late reviews.
- A course is a catalogue entry. It has no content and no link to a learning platform.
- An internal hire sends `employee.moved` but does not change the employee record in Module 1 (FR-CAREER-005).
- The tests for high-potential suggestions use stand-in ports for performance and learning.
- The two-worker reminder test needs PostgreSQL. It passed in the full PostgreSQL run of 2026-11-28 (FR-LEARN-009).

### Module 3: People analytics

- Most API tests run on synthetic port fakes. Only the cross-module flows and the seed test use the real adapters.
- The attrition model learns from synthetic data and makes no accuracy claim. Test AUC values prove the pipeline, not model quality.
- No test checks that the seeded model reaches AUC 0.60.
- No group fairness metric is computed for the attrition model (FR-ATTR-009).
- The attrition model uses class weights and caps training at 8,000 rows. The model card text does not say that rows were sampled.
- "One training at a time" is a lock inside one process.
- Saving the same forecast twice creates two runs (FR-FORECAST-009).
- A pay-grade raise in a scenario does not cover hires made by the plan.
- Public holidays are not modelled in the absenteeism indicator.
- The speed of the dashboard is not measured. The target in ADR-012 is p95 under 500 ms at 5,000 employees.

### Module 4

- The Copilot is rule-based by default. No real language model has been evaluated.
- The Copilot helps with leave and benefits in a limited way. For leave it reads the asker's balances. For benefits it answers from the policy text only and does not read the asker's enrolments or payslips. It cannot book leave or enrol anyone (FR-AI-001).
- There is no circuit breaker on the optional provider.
- The Copilot rate limit works in one process only.
- The workflow builder is form-based, not drag and drop. There is no `failed` workflow state.
- Policy retrieval is lexical (BM25), not semantic.
- **Role matching is too slow at 5,000 employees.** It takes about 1.1 to 1.4 s. The target is 300 ms and it is **not met**. The lead measured this once on 2026-11-27. No repeatable benchmark covers it.
- **Surveys:**
  - Survey anonymity does not protect against a database insider (T27).
  - HR results and the feedback inbox are live while a survey is open. HR can look twice and subtract the two views.
  - A visible group with written answers can have fewer than 5 people.
  - A manager can read the title and questions of an open survey that is not aimed at their department.
- **Workflows:**
  - An approved leave request cannot be cancelled, and the days are not given back.
  - In a request with several steps, the next step may have no approver. Then the previous approver gets 409 and the request stays on that step.
  - Tasks assigned earlier to a person without an account were not moved.
- **PDF items not built** (see REQUIREMENTS.md): document processing (FR-WORKFLOW-012), cross-departmental processes (FR-WORKFLOW-013), recruitment recommendations (FR-DECISION-007) and workforce allocation (FR-DECISION-008).

## Skills / tools

Used: the `frontend-design` skill, the built-in browser, Playwright, Graphviz, Locust, web search and one independent reviewer subagent. PostgreSQL ran on macOS on 2026-11-24 and as an embedded build on Windows on 2026-11-27. Modules 1–3 were built by parallel Claude Code agents in 15 work packages with separate file ownership and one lead. Available but not installed: the `feature-dev`, `security-guidance` and `code-review` plugins. The user must install them. Details: [docs/DEVELOPMENT_CAPABILITIES.md](docs/DEVELOPMENT_CAPABILITIES.md).

## Next actions

1. Optional: repeat the PostgreSQL full package once with a summary line (`-q` only), to confirm the counted result.
2. Push, and read the CI result for Modules 1–3.
3. Rewrite the report for four modules. Write the slides. Use the `peopleos-release-audit` skill before submitting.
4. Ask the instructor to confirm the scope in writing. Store the message in the repository.
5. Decide the visibility of the repository.
