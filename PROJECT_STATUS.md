# PeopleOS — Project Status

_Last updated: 2026-12-11. Deadlines (PDF p.4): report + code **11 Dec 23:59**, presentation slides **12 Dec 23:59**._

## Current phase

All four HRM modules are implemented. Module 4 was built on 2026-11-24. On 2026-11-27 the instructor wrote that all four modules should be implemented (RC-001 superseded, see [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md)). The updated handout (PDF creation date 2026-12-01) now says "Implement the whole HRM.", which matches this scope. On 2026-11-28 Modules 1, 2 and 3 were built in 15 slices, one for each PDF item (1.2.1–1.2.5, 2.2.1–2.2.5, 3.2.1–3.2.5). A security audit of the same day found problems in Modules 1 and 2. They are fixed, each with a test (T45–T50 in the threat model, and changes to T12, T32 and T35). The plans are in `docs/architecture/plans/`. File ownership of the work packages is in `plans/OWNERSHIP.md`. The design decision for Module 3 is [ADR-012](docs/adr/ADR-012-analytics-reads-through-ports.md).

Between 2 and 11 December the open gaps in the four modules were closed (see "Work of 2026-12-10" and "Work of 2026-12-11" under Done). No functional requirement row is Partial any more. The few quality targets that are not met are in "Known limitations" and in the quality rows of REQUIREMENTS.md. A pre-submission compliance audit of 9 December listed stale and contradicting documents. The documents were corrected against the code and against fresh counts on 2026-12-10 and again on 2026-12-11.

- Phase 9, report and presentation:
  - **Report:** `docs/report/PeopleOS_Report.pdf` (LaTeX, sources in `docs/report/`). This documentation pass does not change it. The authoritative counts are in "Counts on 2026-12-11" below.
  - **Slides:** `docs/presentation/` holds `slides.pdf` and `slides.tex` (15-minute talk), `DEMO_SCRIPT.md` (timing table; the speaking split is a proposal that the team must approve) and `QA_CHEATSHEET.md`, all in Turkish. The team has to rehearse.
- Phase 10, final audit: the pre-submission audit of 9 December is done and its document findings are fixed. The release audit (`peopleos-release-audit` skill) before submitting has not been run on the state of 11 December.

## Blocker

There is no blocker now. The scope question of 2026-11-27 (all four modules) is answered in code: all four are built. One risk stays: the instructor gave no depth or grading detail in writing, and the written confirmation of scope and language (item 3 under Pending) is still missing.

## Pending

Only what is still open. Each item needs a person, a machine or a decision that this repository does not have.

1. **Team confirmations.** Student numbers, e-mail addresses and the Section TA address. The names and numbers on the report cover come from `docs/report/main.tex`; this repository cannot prove them and holds no e-mail address. The team fills in [docs/submission/EMAIL_TEMPLATE.md](docs/submission/EMAIL_TEMPLATE.md).
2. **Written confirmation from the instructor** of the scope and of the language (Python backend, React/TypeScript client, RC-002). The message of 2026-11-27 is not stored in the repository.
3. **Repository visibility and push.** The report links to the code. The origin is a team member's account. Whether the instructor can see it is the user's decision; the code zip is the safer path.
4. **A CI run.** The last known runs are from 2026-11-27, before Modules 1–3. After a push, read the run for the work of 2026-12-10 and 2026-12-11, including the PostgreSQL job.
5. **Rehearsal of the demo commands** in `docs/presentation/DEMO_SCRIPT.md`, by the team, on the machine used for the talk.
6. **Full PostgreSQL run and a new coverage measurement.** The last full run and the last coverage run are from 2026-11-28. On 2026-12-11 only a subset ran on PostgreSQL (the leave ledger and its concurrency proof).
7. **The dashboard at 5,000 employees.** It was measured at 1,218 employees only. The target is p95 under 500 ms (QA-PERF-008, ADR-012).
8. **Performance targets that are not met or not measured:** Modules 2 and 3 at p95 under 300 ms with 100 concurrent users (QA-PERF-001; Module 1 is partly met), role matching p95 at 5,000 employees (QA-PERF-004: met only on a quiet machine) and QA-PERF-008.
9. **Language models.** Only a local LM Studio model (gemma-4-26b-a4b) was tried with the optional Copilot adapter, once. No other model and no external provider (that needs a decision on provider and data agreement).
10. **Turkish Copilot answers.** Turkish questions are understood since 2026-12-11 (FR-AI-008), but the policy handbook is English, the keyword rules are conservative, and the live check with a language model was not repeated with Turkish questions.
11. **Access to other systems.** By default (`recorded`) company e-mail, VPN and similar are records that a person confirms by hand. An optional signed webhook exists since 2026-12-11 (FR-LIFE-014) but is off by default, no real target system was ever connected, and the Compose stack neither sets it nor can reach an outside URL.

## Done

- Assignment read. The Project #1 login design (scrypt, lockout, timing equalisation, hash-chained audit) was reviewed and ported.
- Requirements: clarifications, stakeholders and traceability, FR/QA catalogue with acceptance criteria, quality attribute scenarios, a light ATAM-style trade-off analysis. [REQUIREMENTS.md](docs/requirements/REQUIREMENTS.md) now lists every one of the 15 PDF items of Modules 1–3 as rows, each with real test names.
- Architecture: alternatives and rationale, patterns with evidence, and a module catalogue for all four modules. Views: module, C&C and allocation. Also 8 sequence diagrams (platform and Module 4 only) and 12 ADRs. The data dictionary covers 109 tables. The threat model has T1–T63. The permission matrix has 52 permissions, and a test checks all of them against the code.
- 18 Graphviz diagrams (source, SVG and PNG). They include data models for Modules 1–4 and were redrawn on 2026-11-28. On 2026-12-11 the sources of the data models, the C&C views, the uses view and the prototype deployment were updated for the new tables, port and jobs and re-rendered with the WebAssembly build of Graphviz (no Graphviz binary on this machine), so the layout of those 12 diagrams can differ a little from the others.
- Backend: Python 3.12, FastAPI, SQLAlchemy, Alembic and PostgreSQL. 308 REST operations. 28 Alembic revisions, one head, `merge_wave3_heads`.
- Frontend: React, TypeScript, Tailwind, Radix and TanStack Query. Screens for every slice of the four modules, with menu groups and breadcrumbs.
- Independent audit by a separate reviewer agent. All high and medium findings are fixed or documented in [AUDIT_FINDINGS.md](docs/testing/AUDIT_FINDINGS.md).
- Benchmarks (Locust, 10, 50 and 100 users, login) for the platform and Module 4, and a market comparison with sources that now covers all four modules (`docs/benchmarking/MARKET_COMPARISON.md`). A load test for Modules 1–3 (runs 5, 6 and 7 of 10 December: SQLite, then PostgreSQL with four workers, then Module 3 again after its speed-up) is in `benchmarks/results/SUMMARY.md` and `docs/benchmarking/PERFORMANCE_RESULTS.md`. The p95 target at 100 users is not met for Modules 2 and 3 (Pending item 8).
- Docker Compose, Dockerfiles, nginx with CSP, CI workflow, README, CLAUDE.md, three project skills.

- Full backend package on PostgreSQL 16.2 and the end-to-end suite on SQLite and on PostgreSQL ran on 2026-11-28. A PostgreSQL subset run (leave ledger and its concurrency proof) ran on 2026-12-11. Results are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md).

### Counts on 2026-12-11, after the five wave-3 features (counted from the code)

| Item | Count | How it was counted |
|---|---|---|
| Database tables | 109 (`hr_` 26, `ta_` 49, `pa_` 8, `xp_` 19, platform 7: `identity_` 3, `audit_` 2, `ntf_` 2) | distinct `__tablename__` lines in `backend/app`; the metadata of the running app gives the same number |
| REST operations | 308: Module 1 81, Module 2 126, Module 3 33, Module 4 48, platform and directory 20 | operations (get, post, put, patch, delete) in `backend/openapi.json` (the running app's `openapi()` gives the same paths as the committed file), grouped by path prefix `/api/v1/hr`, `/talent`, `/analytics`; Module 4 is `/workflows`, `/decision`, `/engagement`, `/copilot`, `/policies`, `/experience`; the rest is `/auth`, `/me`, `/accounts`, `/modules`, `/directory`, `/audit`, `/system`, `/notifications` and `/health` |
| Permissions | 52 | members of the `Permission` enum in `platform/identity/permissions.py` |
| Cross-module ports | 25 | fields of the `Ports` class in `app/container.py`, without the in-module hook `HireListener` (the new one is `BenefitsDirectory`; `AccessProvisioner` is a port inside Module 2 and is not a field of `Ports`) |
| ADRs | 12 | files in `docs/adr` |
| Alembic revisions | 28, one head (`merge_wave3_heads`) | `backend/migrations/versions` (the task brief expected 25; the four new files are `lifecycle_access_files`, `ta_application_cv`, `pa_output_entry` and the merge `merge_wave3_heads`, on top of the 24 before); a test checks the single head |
| Threat model rows | T1–T63 | rows of `docs/security/THREAT_MODEL.md` (T57 to T63 are new) |
| Requirement rows | 201 `FR-` rows and 43 `QA-` rows | table rows that start with `\| FR-` or `\| QA-` in `docs/requirements/REQUIREMENTS.md` (parent rows included; seven new: FR-ATS-002a, FR-AI-007, FR-AI-008, FR-ESS-010, FR-LIFE-014, FR-LIFE-015, FR-DASH-010) |
| Screenshots | 66 | files in `docs/screenshots` |

Earlier on 2026-12-11 (before the wave-3 features) the counts were 105 tables, 294 operations, 24 ports, 24 revisions and T1–T56. Before the activation links they were 104 tables, 290 operations, 24 ports, 23 revisions and T1–T55. The test counts in TEST_REPORT.md are not renewed: no full run has been made since the wave-3 tests were added. On 2026-12-10 they were 103 tables, 284 operations (76, 116, 28, 48 and 16), 22 ports, 20 revisions and T1–T53. On 2026-11-28 they were 99 tables, 265 operations (71, 113, 28 and 37 for the four modules), 19 ports and 15 revisions. A report, slides or test report that still shows an older number is out of date; the table above is the reference.

### Work of 2026-12-10 (in the code, with tests; the test names are in REQUIREMENTS.md)

- **Payroll:** overtime, part-month and unpaid-day pay (FR-PAY-009), with fictional rates.
- **Module 1 Leave screen:** an employee starts a leave request from the screen. An approved flexible arrangement can be ended. (On 2026-12-11 the leave request got its own Module 1 API, see below.)
- **Self-service:** a request to change the name or the work e-mail, approved by HR (FR-ESS-009). The web app is installable, with a manifest and icons (a service worker for the app shell came on 2026-12-11, see below). (On 2026-12-11 the sign-in e-mail started to follow the change, and the phone proof was added, see below.)
- **Candidates and internal moves:** HR erases candidate data by hand after the retention date (FR-ATS-009). HR applies an internal hire to the Module 1 record, once (FR-CAREER-005).
- **Workflows:** document processing for .txt and .csv files (PDF came on 2026-12-11), rule-based, "suggested, not verified" until an approver confirms (FR-WORKFLOW-012). Steps can go to a department queue (FR-WORKFLOW-013). The seed has an "Equipment purchase" example and, with demo activity, two department approver accounts.
- **Decision support:** a hiring shortlist for an open requisition and team allocation proposals, both reviewed by a second person (FR-DECISION-007/008). All 19 sub-features of the module catalogue are now `implemented`.
- **Analytics:** a group check by department and tenure band on the attrition model detail (the age band audit came on 2026-12-11), and a test that the seeded model passes the AUC floor.
- **Security test:** a wrong CSRF token is refused on every Module 4 mutation route (T25).
- **Benchmarking:** the market comparison covers Modules 1–3. The load test for Modules 1–3 ran later the same day (runs 5 to 7, see below).
- **Presentation material:** `docs/presentation/` holds `slides.pdf` and `slides.tex`, `DEMO_SCRIPT.md` and `QA_CHEATSHEET.md`.
- **Documents:** stakeholders (named team, Modules 1–3 traceability), 14 quality attribute scenarios, the work assignment table of 12 units, data dictionary, module catalogue, views, threat model rows T52 and T53, README and the e-mail template in `docs/submission/EMAIL_TEMPLATE.md`.

### Work of 2026-12-11 (11 jobs merged into main; in the code, with tests; the test names are in REQUIREMENTS.md)

- **Sign-in accounts:** ending a job in Module 1 closes the person's PeopleOS sign-in and revokes its sessions in the same transaction (FR-LIFE-010, T54). An HR administrator can close a leaver's sign-in at once (`POST /accounts/by-employee/{id}/deactivate`). An approved work e-mail change moves the sign-in e-mail and the display name, and revokes the person's sessions (FR-ESS-009, T55). The identity write port `AccountAdmin` carries this.
- **Joiner sign-in and reopening:** HR creates a joiner's PeopleOS sign-in from an approved onboarding case (`POST /talent/lifecycle/cases/{id}/sign-in`). The account starts without a password. The answer holds a one-time activation link (32 random bytes, only the SHA-256 stored, valid 72 hours, shown once). The person opens `/activate`, sets their own password (`POST /auth/activate`) and then signs in. An HR administrator can look at the status (`GET /accounts/by-employee/{id}`) and reopen a closed sign-in with a new link (`POST /accounts/by-employee/{id}/reactivate`); old sessions stay revoked and a leaver cannot be reopened (FR-LIFE-011 to FR-LIFE-013, T54, T56). New table `identity_activation` (migration `identity_activation`). There is no e-mail delivery: HR hands the link over.
- **Leave API in Module 1:** leave requests, cancel, approvals and decide have their own endpoints under `/api/v1/hr/leave`. Module 1 owns the port `LeaveRequests` and Module 4's workflow engine implements it, so there is one approval path and one ledger booking (FR-TIME-009).
- **Forecasts and fairness:** saving the same forecast twice returns the first run (FR-FORECAST-009; new columns on `pa_forecast_run`). The attrition model detail has an audit by age band, read for the audit only and never a model input (FR-ATTR-009).
- **PostgreSQL proof:** the leave ledger concurrency test passed on embedded PostgreSQL 16.2 in a subset run (FR-TIME-006, QA-REL-006).
- **Phone and installable app:** an end-to-end spec runs the employee pages at 390 px, with 44 px touch targets and the manifest (FR-ESS-008).
- **Accessibility:** an axe scan, keyboard tests and reduced-motion tests (`frontend/e2e/a11y.spec.ts`) and fixes found by them (QA-USE-001).
- **PDF documents:** a text-based PDF attached to a workflow request is read by the same rules as .txt and .csv, with refusals for scans, encrypted files and active content (FR-WORKFLOW-012, T51).
- **Payroll carry:** overtime of a week approved after its month's run is paid once, in the next open run, up to 12 months back (FR-PAY-009; new table `hr_overtime_paid_week`).
- **Copilot live check:** the optional language-model adapter was tried once against a local model (FR-AI-005). It rejects an answer that cites none of the retrieved excerpts, and it makes no model call when nothing was found.
- **Speed:** role matching, the dashboard and the Module 3 lists read less data for the same answers, checked by equivalence tests (QA-PERF-004, QA-PERF-008). The API database pool now fits PostgreSQL's connection limit, and `WEB_CONCURRENCY` sets the number of workers (ADR-009).
- **Load test:** the Module 1–3 load test results (runs 5 to 7) are in `benchmarks/results/SUMMARY.md` and `docs/benchmarking/PERFORMANCE_RESULTS.md`.

### Work of 2026-12-11, wave 3 (5 features merged into main `c1e7c91`; in the code, with tests; the test names are in REQUIREMENTS.md)

- **CV file upload (2.2.1, FR-ATS-002a):** HR or the hiring manager uploads a .txt or text-based .pdf CV to an application (2 MB, 20 pages); its text is extracted and screened. Encrypted, active-content, scanned, broken and .docx files are refused (422), more than 2 MB is 413. Table `ta_application_cv`; five audit events without content; erasing a candidate deletes the file (T59). There is no OCR and no .docx.
- **Access adapter and case files (2.2.2, FR-LIFE-014, FR-LIFE-015):** the port `AccessProvisioner` with a `recorded` default and an optional signed webhook (HMAC-SHA256, `Idempotency-Key`, one operator-set URL, no redirects, secret of at least 32 characters from the environment). Tables `ta_access_request` and `ta_lifecycle_file`; HR can retry a failed request; worker jobs `lifecycle_access` and `lifecycle_file_retention` (five jobs in all); files on tasks and documents (PDF, TXT, PNG, JPG, 2 MB). Threats T57, T58, T60.
- **Output per FTE (3.2.1, FR-DASH-010):** HR enters work output by hand (`pa_output_entry`, five new operations); the indicator "Output per FTE (month)" divides it by the FTE, with a breakdown by department. Goal attainment and the average review rating are now labelled "indicator of effort and results". The seed values are fictional (T63).
- **Copilot (4.2.1, FR-AI-007, FR-AI-008):** the 25th port `BenefitsDirectory` lets the Copilot list the asker's own active benefits. Turkish questions are understood and answered in Turkish. A fake OpenAI-compatible server in the test suite proves the optional model adapter on every run (T62).
- **Service worker (1.2.5, FR-ESS-010):** `frontend/public/sw.js` keeps the app shell only, never an API answer; offline screen, a connection banner and an "Update available" notice (`PwaDock`); production build only (T61). No offline reading or writing.
- **Migrations:** three revisions in parallel after `identity_activation` and the merge `merge_wave3_heads` (28 revisions, one head).

### Module 1: Core HR (built 2026-11-28, 5 slices)

- HRIS: hire, edit with job history, contracts, qualifications, personnel documents, termination. Contracts and documents are self or HR only.
- Organisation: department tree, positions with budgeted FTE, reporting lines, headcount. Module 4 approval routing follows a changed reporting line.
- Time and leave: clock and manual time, timesheets with overtime, absences, flexible work, an append-only leave ledger, yearly entitlement, and leave requests with their own API (the approval engine is Module 4's, shared through a port).
- Payroll: pay changes, bonuses, deductions (create and delete, with a duplicate guard), benefits, monthly runs with ten fixed steps, four-eyes approval, payslips, statutory report. The Pay tab shows pay history and has the change pay, bonus, deduction and remove dialogs. Rates are fictional. Overtime, part months and unpaid days are paid since 2026-12-10; late overtime is carried to the next open run since 2026-12-11.
- Self-service: "My HR", own time, payslips, documents, bank change request with HR approval, team view for managers.
- 81 REST operations under `/api/v1/hr`. 26 `hr_` tables.

### Module 2: Talent (built 2026-11-28, 5 slices)

- Recruiting: requisitions, candidates, CV screening with an explained score, interviews, pipeline, hire decision.
- Onboarding and offboarding: checklist templates, cases, tasks, document status, access grants. Approval creates or ends the employee in Module 1.
- Performance: review cycles, goal tree, reviews, calibration, anonymous 360 feedback, notes.
- Learning: course catalogue, programs, enrolments, skill assessments, certifications with reminders. The `SkillsDirectory` port that Module 4 reads keeps its shape.
- Career: paths, targets, internal openings, potential suggestions, succession plans.
- 126 REST operations under `/api/v1/talent`. 49 `ta_` tables. Five scheduled worker jobs.

### Module 3: People analytics (built 2026-11-28, 5 slices)

- Dashboard with 12 indicators, small-group suppression and snapshots.
- Forecasts with two methods, staffing gap and capacity.
- Attrition model: logistic regression in pure Python, trained on synthetic data, human review of every score.
- Skills supply, gaps and role coverage. Role matching comes from Module 4 through the `RoleMatcher` port.
- Scenarios for hiring, restructuring and pay raises.
- 33 REST operations under `/api/v1/analytics`. 8 `pa_` tables. The module reads the others through ports at request time.

### Cross-module work (2026-11-28)

- 25 cross-module ports, wired in `app/container.py` (19 on 2026-11-28; `JobMoves`, `RecruitmentShortlist` and `StaffingSignals` came on 2026-12-10; `LeaveRequests`, `AccountAdmin` and `BenefitsDirectory` on 2026-12-11).
- Six flow tests with the real adapters: hire, offboarding, leave, payroll, performance review and (since 2026-12-10) internal promotion.
- An integration defect was found and fixed: approved Module 4 leave never reached the absence data that Module 3 reads.
- The demo seed creates data for all modules. `--history` adds 24 months of leavers and trains the attrition model.

### Module 4 (built 2026-11-24)

- Workflow engine, request-type builder, transactional outbox, relay worker and in-app notifications.
- HR Copilot ("Ask HR") with a scope guard, a citation guard, a rate limit and private history. Optional OpenAI-compatible adapter with fallback, tried once against a local model and, since 2026-12-11, proved on every test run against a fake server. Own benefits and Turkish questions since 2026-12-11.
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

Counts, dates, commands and the traceability to requirements are in [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). This file gives no test counts, no coverage value and no timings. The test report is written in a separate task, and figures from 2026-11-28 (before the work of 2–11 December) are not repeated here, so that no stale number is left.

What exists:

- Backend tests by folder: `unit`, `integration`, `module4`, `core_hr`, `talent`, `analytics`, `security`, `reliability`, `architecture`. They run on SQLite. Tests that need PostgreSQL are skipped there.
- Frontend unit tests (Vitest), `tsc` and `vite build`; Playwright end-to-end specs.
- `ruff check`, `ruff format`, `mypy`, `alembic upgrade head` and `alembic check`.
- A full backend run on PostgreSQL 16.2, an end-to-end run on SQLite and on PostgreSQL, a coverage run and mutation checks of key controls were done on 2026-11-28. On 2026-12-11 a subset ran on PostgreSQL (the leave ledger and its concurrency proof), and the phone, accessibility and PDF specs and tests were added. The full PostgreSQL run, the coverage run and the mutation checks have not been repeated for the work of 2 to 11 December (Pending item 6).
- **CI:** five runs on 2026-11-27 are recorded as successful, with the Docker smoke test passing in the last one (run 46065953231). We could not re-check this on 2026-12-11. No run exists after it, and this machine has no Docker, so `docker compose up --build` was never run here.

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
- API workers: `WEB_CONCURRENCY` sets their number and each has its own database pool. The app checks the product against a connection budget (ADR-009). The login limiter, the activation limiter (`/auth/activate`) and the Copilot limiter live inside one process (risk R-2), so they count per worker.
- **SQLite savepoint edge case (development and test option only).** The `pysqlite` driver starts the outer transaction at the first SAVEPOINT, and RELEASE can commit it, so a later error in the same request cannot roll that row back. The helpers affected are the talent recruiting and career repository `_insert` and the other `begin_nested` uses. PostgreSQL, the production target, is not affected. One fix is `isolation_level=None` plus a BEGIN event for `pysqlite` in `db.py`. It would touch every test, so it was not done in this version. Details: the note in [ADR-004](docs/adr/ADR-004-persistence-and-data-ownership.md).

### Module 1: Core HR

- Payroll pays overtime, a part month and unpaid days with fictional constants (FR-PAY-009). Only `unpaid` absence cuts pay. A week approved after its month's run is approved is paid once by the next open run, up to 12 months back; older weeks are listed as not paid and payroll staff settle them by hand.
- Payroll rates and brackets are fictional constants. This is not a legal payroll engine.
- Bonuses and deductions can be created and deleted, not edited. A delete is refused once an approved run used the entry.
- There is no public holiday calendar. Working days are Monday to Friday.
- A name or work e-mail change approved by HR moves the sign-in e-mail and ends the person's other sessions. Only the PeopleOS sign-in follows: other systems are not called (FR-ESS-009).
- The installable web app has a service worker that keeps the app shell only (FR-ESS-010). There is no offline reading or writing of HR data and no native mobile app. This is by design: a stored signed-in answer would stay on a shared device (T61). The worker is registered in the production build only, so the dev server never shows the offline screen.
- Personnel documents are stored in the database: 2 MB per file, 25 files and 25 MB per employee. There is no virus scan. Personnel documents are not read. Only the files attached to a workflow request are read (.txt, .csv and text-based PDF, FR-WORKFLOW-012).
- Leave requests have Module 1 endpoints, but the approval engine behind them is Module 4's, shared on purpose (FR-TIME-009). The overlap check is in Module 1 only: a request sent from the Module 4 form is not checked for overlap, and two requests sent at the same moment are not serialised against each other.
- The concurrency test for the leave ledger needs PostgreSQL. It passed on embedded PostgreSQL 16.2 in the full run of 2026-11-28 and in the subset run of 2026-12-11. It is skipped on SQLite and has not run in CI (FR-TIME-006).

### Module 2: Talent

- HR erases candidate data by hand from a list of candidates past their retention date (FR-ATS-009). No scheduled job does it, and an erasure cannot be undone (T52).
- A CV can be uploaded as a .txt or a text-based .pdf and is read as text (FR-ATS-002a). **There is no OCR, so a scanned PDF is refused, and no .docx.** Screening is keyword matching. Uploaded files sit in the database and are not scanned for malware (T59).
- **Access management is a record by default, plus the PeopleOS sign-in.** Access grants for other systems (company e-mail, VPN and so on) go through the `AccessProvisioner` port. The default `recorded` adapter calls nothing and a person confirms by hand. The signed webhook adapter is off until an operator sets `PEOPLEOS_ACCESS_PROVISIONER=webhook`, a URL and a secret; no real system was connected, the tests use a local receiver, and the Compose stack neither sets it nor can reach an outside URL (T57, T58). The PeopleOS sign-in is opened and closed by the code: HR creates a joiner's sign-in and the person sets their own password with a one-time link (FR-LIFE-011, FR-LIFE-012), the sign-in closes when the job ends (FR-LIFE-010), and HR can reopen a closed one (FR-LIFE-013). HR hands the activation link over by hand, because there is no e-mail infrastructure.
- Onboarding and offboarding documents have a status. Files can be attached to tasks and documents (PDF, TXT, PNG, JPG, 2 MB, at most 10 per item), are fictional demo files, are not scanned for malware and are deleted by a daily job after a completed case's retention period (365 days by default) (FR-LIFE-015, T60).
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
- The fairness check has two parts: the main check by department and tenure band, and a separate audit by age band (FR-ATTR-009). The age band is read for the audit only and never enters a score. Gender is not audited because the HR data has no gender field. Tenure can still relate to age, and the groups are small in the demo company, so the gaps are noisy.
- The attrition model uses class weights and caps training at 8,000 rows. The model card text does not say that rows were sampled.
- "One training at a time" is a lock inside one process.
- A forecast saved before 2026-12-11 has no content digest, so it is never merged with a later identical one (FR-FORECAST-009).
- A pay-grade raise in a scenario does not cover hires made by the plan.
- Public holidays are not modelled in the absenteeism indicator.
- Output per FTE depends on output that HR types in; PeopleOS cannot check it, one HR user can change a value alone, and the seeded values are fictional (FR-DASH-010, T63).
- The dashboard was measured at 1,218 employees, not 5,000. The target in ADR-012 is p95 under 500 ms at 5,000 employees (QA-PERF-008, not measured at that size). With Locust the p95 was 2,100 ms at one user (run 7).
- The p95 target of 300 ms at 100 users (QA-PERF-001) is met for the platform and Module 4, partly for Module 1 and **not met for Modules 2 and 3** (runs 6 and 7, PostgreSQL, four workers, same laptop as the load generator).

### Module 4

- **The Copilot is rule-based.** It is not a language model by default. The optional adapter was tried once on 2026-12-11 against a local LM Studio model (gemma-4-26b-a4b, 12 to 57 s per answer); no other model and no external provider was tried. Since 2026-12-11 the rules also understand Turkish questions, but the policy handbook stays English.
- The Copilot helps with leave and benefits in a limited way. For leave it reads the asker's balances. For benefits it lists the asker's own active enrolments (port `BenefitsDirectory`, FR-AI-007) and quotes the policy text; it does not read payslips. It cannot book leave or enrol anyone (FR-AI-001).
- There is no circuit breaker on the optional provider.
- The Copilot rate limit works in one process only.
- The workflow builder is form-based, not drag and drop. There is no `failed` workflow state.
- Document processing (FR-WORKFLOW-012) is keyword and pattern matching on .txt, .csv and text-based PDF files. There is no OCR, so a scanned PDF is refused. The rules know English and Turkish keywords only. A reading is a suggestion that an approver confirms.
- The hiring shortlist and the allocation proposals are suggestions. Accepting one records a decision only: no application changes stage and nobody moves team (FR-DECISION-007/008).
- Policy retrieval is lexical (BM25), not semantic.
- **Role matching is too slow at 5,000 employees for p95 under 300 ms on a busy machine** (QA-PERF-004). After the speed-up of 2026-12-11 the median was 158 to 705 ms and the p95 238 to 1,234 ms for HR with limit 10, depending on the load on the laptop; the target was met only in the quietest run. SQLite and an in-process call were measured, not PostgreSQL or HTTP, and there is no latency test.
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
2. Copy the numbers of "Counts on 2026-12-11" into anything that still shows older ones, and rebuild the code zip after the documents are final.
3. Push, and read the CI result for Modules 1–3 and the work of 2026-12-10 and 2026-12-11.
4. Run the `peopleos-release-audit` skill before submitting.
5. Ask the instructor to confirm the scope and the language in writing. Store the message in the repository.
6. Decide the visibility of the repository.
