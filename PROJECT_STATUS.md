# PeopleOS — Project Status

_Last updated: 2026-12-10. Deadlines (PDF p.4): report + code **11 Dec 23:59**, presentation slides **12 Dec 23:59**._

## Current phase

All four HRM modules are implemented. Module 4 was built on 2026-11-24. On 2026-11-27 the instructor wrote that all four modules should be implemented (RC-001 superseded, see [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md)). The updated handout (PDF creation date 2026-12-01) now says "Implement the whole HRM.", which matches this scope. On 2026-11-28 Modules 1, 2 and 3 were built in 15 slices, one for each PDF item (1.2.1–1.2.5, 2.2.1–2.2.5, 3.2.1–3.2.5). A security audit of the same day found problems in Modules 1 and 2. They are fixed, each with a test (T45–T50 in the threat model, and changes to T12, T32 and T35). The plans are in `docs/architecture/plans/`. File ownership of the work packages is in `plans/OWNERSHIP.md`. The design decision for Module 3 is [ADR-012](docs/adr/ADR-012-analytics-reads-through-ports.md).

Between 2 and 10 December the open gaps in the four modules were closed (see "Work of 2026-12-10" under Done). A pre-submission compliance audit of 9 December listed stale and contradicting documents. The documents were corrected against the code and against fresh counts on 2026-12-10.

- Phase 9, report and presentation:
  - **Report:** `docs/report/PeopleOS_Report.pdf` (LaTeX) was built for four modules on 2026-12-02. It is updated again in a separate task for the work of 2026-12-10 and the new counts (see Pending).
  - **Slides:** they exist. `docs/presentation/` holds `slides.pdf` and `slides.tex` (15-minute talk), `DEMO_SCRIPT.md` (timing table; the speaking split is a proposal that the team must approve) and `QA_CHEATSHEET.md`, all in Turkish. The slides still show the counts of 2026-11-28 and need the new ones. The team has to rehearse.
- Phase 10, final audit: the pre-submission audit of 9 December is done and its document findings are fixed. The release audit (`peopleos-release-audit` skill) before submitting is pending.

## Blocker

There is no blocker now. The scope question of 2026-11-27 (all four modules) is answered in code: all four are built. One risk stays: the instructor gave no depth or grading detail in writing, and the written confirmation of scope and language (item 3 under Pending) is still missing.

## Pending

1. **Student numbers and e-mails.** The names and numbers on the report cover come from `docs/report/main.tex`. This repository cannot prove them, and it holds no e-mail address. The team confirms the numbers and writes the e-mail addresses before sending (see [docs/submission/EMAIL_TEMPLATE.md](docs/submission/EMAIL_TEMPLATE.md)).
2. **Section TA address.** It is not in the repository. The team fills it in the e-mail template.
3. **Written confirmation from the instructor** of the scope and of the language (Python backend, React/TypeScript client, RC-002). The message of 2026-11-27 is not stored in the repository.
4. **Repository visibility.** The report links to the code. The origin is a team member's account. Whether the instructor can see the repository is the user's decision; the code zip is the safer path.
5. **Push and read a CI run.** The last known runs are from 2026-11-27, before Modules 1–3. No run covers Modules 1–3 or the work of 2026-12-10.
6. **Load test for Modules 1–3.** It is running in a separate task. The PostgreSQL measurement with 4 workers is not finished, so no result is stated here. Results will be in `benchmarks/results/SUMMARY.md` (and in `docs/benchmarking/PERFORMANCE_RESULTS.md` when updated). QA-PERF-001 and QA-PERF-008 in REQUIREMENTS.md say the same.
7. **Test report.** [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md) is updated in a separate task. This file gives no test counts: see the report.
8. **Report and slides.** Update the report (`docs/report/`) and the slides (`docs/presentation/`) with the counts under "Counts on 2026-12-10" and the closed gaps. Separate tasks.
9. **Code zip.** Rebuild it after the documents are final, so that it matches the repository. Send the report as PDF only, named `CS411_Project2_Report.pdf`.
10. Automated accessibility audit (axe). Not done.
11. Optional: try the OpenAI-compatible adapter against a real or local model. This needs a decision on provider and data agreement. Only a fake transport has been tested.
12. Optional: run the Docker path (`docker compose up --build`). This machine has no Docker.

## Done

- Assignment read. The Project #1 login design (scrypt, lockout, timing equalisation, hash-chained audit) was reviewed and ported.
- Requirements: clarifications, stakeholders and traceability, FR/QA catalogue with acceptance criteria, quality attribute scenarios, a light ATAM-style trade-off analysis. [REQUIREMENTS.md](docs/requirements/REQUIREMENTS.md) now lists every one of the 15 PDF items of Modules 1–3 as rows, each with real test names.
- Architecture: alternatives and rationale, patterns with evidence, and a module catalogue for all four modules. Views: module, C&C and allocation. Also 8 sequence diagrams (platform and Module 4 only) and 12 ADRs. The data dictionary covers 103 tables. The threat model has T1–T53. The permission matrix has 52 permissions, and a test checks all of them against the code.
- 18 Graphviz diagrams (source, SVG and PNG). They include data models for Modules 1–4 and were redrawn on 2026-11-28.
- Backend: Python 3.12, FastAPI, SQLAlchemy, Alembic and PostgreSQL. 284 REST operations. 20 Alembic revisions, one head, `merge_wave_heads`.
- Frontend: React, TypeScript, Tailwind, Radix and TanStack Query. Screens for every slice of the four modules, with menu groups and breadcrumbs.
- Independent audit by a separate reviewer agent. All high and medium findings are fixed or documented in [AUDIT_FINDINGS.md](docs/testing/AUDIT_FINDINGS.md).
- Benchmarks (Locust, 10, 50 and 100 users, login) for the platform and Module 4, and a market comparison with sources that now covers all four modules (`docs/benchmarking/MARKET_COMPARISON.md`). A load test for Modules 1–3 is running in a separate task and is not finished: see Pending item 6 and `benchmarks/results/SUMMARY.md`.
- Docker Compose, Dockerfiles, nginx with CSP, CI workflow, README, CLAUDE.md, three project skills.

- Full backend package on PostgreSQL 16.2 and the end-to-end suite on SQLite and on PostgreSQL ran on 2026-11-28. Results are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md).

### Counts on 2026-12-10 (counted from the code)

| Item | Count | How it was counted |
|---|---|---|
| Database tables | 103 (`hr_` 25, `ta_` 46, `pa_` 7, `xp_` 19, platform 6) | distinct `__tablename__` lines in `backend/app` |
| REST operations | 284: Module 1 76, Module 2 116, Module 3 28, Module 4 48, platform and directory 16 | operations (get, post, put, patch, delete) in `backend/openapi.json`, grouped by path prefix `/api/v1/hr`, `/talent`, `/analytics`; Module 4 is `/workflows`, `/decision`, `/engagement`, `/copilot`, `/policies`, `/experience`; the rest is `/auth`, `/me`, `/modules`, `/directory`, `/audit`, `/system`, `/notifications` and `/health` |
| Permissions | 52 | members of the `Permission` enum in `platform/identity/permissions.py` |
| Cross-module ports | 22 | fields of the `Ports` class in `app/container.py`, without the in-module hook `HireListener` |
| ADRs | 12 | files in `docs/adr` |
| Alembic revisions | 20, one head (`merge_wave_heads`) | `backend/migrations/versions` |
| Screenshots | 66 | files in `docs/screenshots` |

On 2026-11-28 the counts were 99 tables, 265 operations (71, 113, 28 and 37 for the four modules), 19 ports and 15 revisions. The report and the slides still show those numbers (see Pending).

### Work of 2026-12-10 (in the code, with tests; the test names are in REQUIREMENTS.md)

- **Payroll:** overtime, part-month and unpaid-day pay (FR-PAY-009), with fictional rates.
- **Module 1 Leave screen:** an employee starts a leave request from the screen. It calls the Module 4 endpoint, so creating, routing and approving stay in Module 4 (FR-TIME-009 stays Partial). An approved flexible arrangement can be ended.
- **Self-service:** a request to change the name or the work e-mail, approved by HR (FR-ESS-009). The sign-in e-mail does not change (limit below). The web app is installable, with a manifest and icons and no service worker (FR-ESS-008 stays Partial).
- **Candidates and internal moves:** HR erases candidate data by hand after the retention date (FR-ATS-009). HR applies an internal hire to the Module 1 record, once (FR-CAREER-005).
- **Workflows:** document processing for .txt and .csv files, rule-based, "suggested, not verified" until an approver confirms (FR-WORKFLOW-012). Steps can go to a department queue (FR-WORKFLOW-013). The seed has an "Equipment purchase" example and, with demo activity, two department approver accounts.
- **Decision support:** a hiring shortlist for an open requisition and team allocation proposals, both reviewed by a second person (FR-DECISION-007/008). All 19 sub-features of the module catalogue are now `implemented`.
- **Analytics:** a group check by department and tenure band on the attrition model detail (FR-ATTR-009 stays Partial), and a test that the seeded model passes the AUC floor.
- **Security test:** a wrong CSRF token is refused on every Module 4 mutation route (T25).
- **Benchmarking:** the market comparison covers Modules 1–3. The load test for Modules 1–3 is still running in a separate task; no result is stated here.
- **Presentation material:** `docs/presentation/` holds `slides.pdf` and `slides.tex`, `DEMO_SCRIPT.md` and `QA_CHEATSHEET.md`.
- **Documents:** stakeholders (named team, Modules 1–3 traceability), 14 quality attribute scenarios, the work assignment table of 12 units, data dictionary, module catalogue, views, threat model rows T52 and T53, README and the e-mail template in `docs/submission/EMAIL_TEMPLATE.md`.

### Module 1: Core HR (built 2026-11-28, 5 slices)

- HRIS: hire, edit with job history, contracts, qualifications, personnel documents, termination. Contracts and documents are self or HR only.
- Organisation: department tree, positions with budgeted FTE, reporting lines, headcount. Module 4 approval routing follows a changed reporting line.
- Time and leave: clock and manual time, timesheets with overtime, absences, flexible work, an append-only leave ledger, yearly entitlement.
- Payroll: pay changes, bonuses, deductions (create and delete, with a duplicate guard), benefits, monthly runs with ten fixed steps, four-eyes approval, payslips, statutory report. The Pay tab shows pay history and has the change pay, bonus, deduction and remove dialogs. Rates are fictional. Overtime, part months and unpaid days are paid since 2026-12-10.
- Self-service: "My HR", own time, payslips, documents, bank change request with HR approval, team view for managers.
- 76 REST operations under `/api/v1/hr`. 25 `hr_` tables.

### Module 2: Talent (built 2026-11-28, 5 slices)

- Recruiting: requisitions, candidates, CV screening with an explained score, interviews, pipeline, hire decision.
- Onboarding and offboarding: checklist templates, cases, tasks, document status, access grants. Approval creates or ends the employee in Module 1.
- Performance: review cycles, goal tree, reviews, calibration, anonymous 360 feedback, notes.
- Learning: course catalogue, programs, enrolments, skill assessments, certifications with reminders. The `SkillsDirectory` port that Module 4 reads keeps its shape.
- Career: paths, targets, internal openings, potential suggestions, succession plans.
- 116 REST operations under `/api/v1/talent`. 46 `ta_` tables. Three scheduled worker jobs.

### Module 3: People analytics (built 2026-11-28, 5 slices)

- Dashboard with 12 indicators, small-group suppression and snapshots.
- Forecasts with two methods, staffing gap and capacity.
- Attrition model: logistic regression in pure Python, trained on synthetic data, human review of every score.
- Skills supply, gaps and role coverage. Role matching comes from Module 4 through the `RoleMatcher` port.
- Scenarios for hiring, restructuring and pay raises.
- 28 REST operations under `/api/v1/analytics`. 7 `pa_` tables. The module reads the others through ports at request time.

### Cross-module work (2026-11-28)

- 22 cross-module ports, wired in `app/container.py` (19 on 2026-11-28; `JobMoves`, `RecruitmentShortlist` and `StaffingSignals` came on 2026-12-10).
- Six flow tests with the real adapters: hire, offboarding, leave, payroll, performance review and (since 2026-12-10) internal promotion.
- An integration defect was found and fixed: approved Module 4 leave never reached the absence data that Module 3 reads.
- The demo seed creates data for all modules. `--history` adds 24 months of leavers and trains the attrition model.

### Module 4 (built 2026-11-24)

- Workflow engine, request-type builder, transactional outbox, relay worker and in-app notifications.
- HR Copilot ("Ask HR") with a scope guard, a citation guard, a rate limit and private history. Optional OpenAI-compatible adapter with fallback.
- Decision support: skill scoring, training suggestions, role matching, human review. Skills now come from the real Module 2 data. Since 2026-12-10 also a hiring shortlist and team allocation proposals (FR-DECISION-007/008).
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

Counts, dates, commands and the traceability to requirements are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). This file gives no test counts, no coverage value and no timings. The report is updated in a separate task, and figures from 2026-11-28 (before the work of 2–10 December) are not repeated here, so that no stale number is left.

What exists:

- Backend tests by folder: `unit`, `integration`, `module4`, `core_hr`, `talent`, `analytics`, `security`, `reliability`, `architecture`. They run on SQLite. Tests that need PostgreSQL are skipped there.
- Frontend unit tests (Vitest), `tsc` and `vite build`; Playwright end-to-end specs.
- `ruff check`, `ruff format`, `mypy`, `alembic upgrade head` and `alembic check`.
- A full backend run on PostgreSQL 16.2, an end-to-end run on SQLite and on PostgreSQL, a coverage run and mutation checks of key controls were done on 2026-11-28. The work of 2–10 December has had no full PostgreSQL run, no coverage run and no mutation check yet.
- **CI:** five runs on 2026-11-27 are recorded as successful, with the Docker smoke test passing in the last one (run 46065953231). We could not re-check this on 2026-12-10. No run exists after it, and this machine has no Docker, so `docker compose up --build` was never run here.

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
- The CSRF token is not bound to the session (T25). There is no login CSRF protection beyond SameSite=Strict. A test now checks that a wrong token is refused on every Module 4 mutation route.
- Expired sessions are not purged. The limiter key map has no bound when many distinct IPs appear.
- The audit chain detects tampering but cannot prevent it. There is no external anchor.
- Notifications are in-app only. There is no e-mail sender, and the worker process must run. There is no alert on outbox age.
- The Docker path was not run on the development machine. The `seed` job in `docker-compose.yml` passes `--history`.
- **SQLite savepoint edge case (development and test option only).** The `pysqlite` driver starts the outer transaction at the first SAVEPOINT, and RELEASE can commit it, so a later error in the same request cannot roll that row back. The helpers affected are the talent recruiting and career repository `_insert` and the other `begin_nested` uses. PostgreSQL, the production target, is not affected. One fix is `isolation_level=None` plus a BEGIN event for `pysqlite` in `db.py`. It would touch every test, so it was not done in this version. Details: the note in [ADR-004](docs/adr/ADR-004-persistence-and-data-ownership.md).

### Module 1: Core HR

- Payroll pays overtime, a part month and unpaid days with fictional constants (FR-PAY-009). Only `unpaid` absence cuts pay. A week approved after its month's run is approved is not paid in a later month.
- Payroll rates and brackets are fictional constants. This is not a legal payroll engine.
- Bonuses and deductions can be created and deleted, not edited. A delete is refused once an approved run used the entry.
- There is no public holiday calendar. Working days are Monday to Friday.
- **The sign-in e-mail does not change.** HR can approve a change of name or work e-mail (FR-ESS-009), but only the HR record is updated. The sign-in e-mail and display name in the identity package stay as they were, and the old login keeps working.
- The installable web app has no service worker and no offline mode, and there is no native mobile app (FR-ESS-008 is Partial).
- Personnel documents are stored in the database: 2 MB per file, 25 files and 25 MB per employee. There is no virus scan. **PDF and other documents are not read.**
- Leave requests start on the Module 1 Leave screen, but they are created, routed and approved in Module 4 (FR-TIME-009 is Partial).
- The concurrency test for the leave ledger needs PostgreSQL. FR-TIME-006 stays partial: the proof ran once, in the full PostgreSQL run of 28 Nov 2026 on an embedded PostgreSQL 16.2; it is skipped on SQLite and has not run in CI.

### Module 2: Talent

- HR erases candidate data by hand from a list of candidates past their retention date (FR-ATS-009). No scheduled job does it, and an erasure cannot be undone (T52).
- CVs are plain text. There is no file upload and no parsing, so **a PDF CV is not read**. Screening is keyword matching.
- **Access management is a record only.** Access grants are records. No IT system is called when access is granted or revoked.
- Onboarding and offboarding documents have a status, not a file.
- Approval of onboarding and offboarding is a step inside Module 2. It does not use the Module 4 workflow engine.
- 360 feedback has limits. The request row says who answered, so a database administrator can see it. Comments can reveal their writer.
- No job reminds people of late reviews.
- A course is a catalogue entry. It has no content and no link to a learning platform.
- An internal hire changes the Module 1 employee record only when HR applies it (FR-CAREER-005). The requisition's position is set without the position budget check.
- The tests for high-potential suggestions use stand-in ports for performance and learning.
- The two-worker reminder test needs PostgreSQL. It passed in the full PostgreSQL run of 2026-11-28 (FR-LEARN-009).

### Module 3: People analytics

- Most API tests run on synthetic port fakes. Only the cross-module flows and the seed tests use the real adapters.
- The attrition model learns from synthetic data and makes no accuracy claim. Test AUC values prove the pipeline, not model quality. A test checks that the seeded model passes the 0.60 activation floor.
- The fairness check groups people by department and tenure band only. No metric by protected group (age, gender) is computed, because protected data is never read (FR-ATTR-009 is Partial). Tenure can still relate to age.
- The attrition model uses class weights and caps training at 8,000 rows. The model card text does not say that rows were sampled.
- "One training at a time" is a lock inside one process.
- Saving the same forecast twice creates two runs (FR-FORECAST-009).
- A pay-grade raise in a scenario does not cover hires made by the plan.
- Public holidays are not modelled in the absenteeism indicator.
- The speed of the dashboard is not measured. The target in ADR-012 is p95 under 500 ms at 5,000 employees (QA-PERF-008).
- The load test for Modules 1–3 is not finished (Pending item 6). QA-PERF-001 says "met" only for the platform and Module 4.

### Module 4

- **The Copilot is rule-based.** It is not a language model by default. No real language model has been evaluated.
- The Copilot helps with leave and benefits in a limited way. For leave it reads the asker's balances. For benefits it answers from the policy text only and does not read the asker's enrolments or payslips. It cannot book leave or enrol anyone (FR-AI-001).
- There is no circuit breaker on the optional provider.
- The Copilot rate limit works in one process only.
- The workflow builder is form-based, not drag and drop. There is no `failed` workflow state.
- Document processing (FR-WORKFLOW-012) is keyword and pattern matching on .txt and .csv files. There is no PDF reader and no OCR, and the rules know English and Turkish keywords only. A reading is a suggestion that an approver confirms.
- The hiring shortlist and the allocation proposals are suggestions. Accepting one records a decision only: no application changes stage and nobody moves team (FR-DECISION-007/008).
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
  - The "Equipment purchase" example needs the two department approver accounts, which the seed creates only with demo activity.

## Skills / tools

Used: the `frontend-design` skill, the built-in browser, Playwright, Graphviz, Locust, web search and one independent reviewer subagent. PostgreSQL ran on macOS on 2026-11-24 and as an embedded build on Windows on 2026-11-27. Modules 1–3 were built by parallel Claude Code agents in 15 work packages with separate file ownership and one lead. Available but not installed: the `feature-dev`, `security-guidance` and `code-review` plugins. The user must install them. Details: [docs/DEVELOPMENT_CAPABILITIES.md](docs/DEVELOPMENT_CAPABILITIES.md).

## Next actions

1. Team: confirm the student numbers, write the e-mail addresses and the Section TA address in the template, and send the e-mail with the report PDF and the code zip (or the repository link) by 11 Dec 23:59. Slides by 12 Dec 23:59.
2. When the separate tasks finish (report, test report, load test), copy their numbers into the slides and rebuild the code zip.
3. Push, and read the CI result for Modules 1–3 and the work of 2026-12-10.
4. Run the `peopleos-release-audit` skill before submitting.
5. Ask the instructor to confirm the scope and the language in writing. Store the message in the repository.
6. Decide the visibility of the repository.
