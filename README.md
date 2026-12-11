# PeopleOS

An HR operating system for medium and large organisations. It is CS411 Software Architecture Design, Project #2 (Bilkent University, Fall 2026–2027).

PeopleOS is a modular monolith: one application split into separate modules. It has four HRM modules (Core HR, Talent, People Analytics, AI-Powered HR Experience & Automation) on a shared platform (identity, audit, events, notification, integration). This repository contains the full architecture, the shared platform and a working implementation of all four modules.

> Scope notice. The first handout said "Implement only Marketing Automation Module". None of its four modules has that name. On 24 November 2026 the team read this as Module 4 and built it (RC-001, [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md)). On 27 November 2026 the instructor wrote that all four modules should be implemented. The updated handout (PDF creation date 1 December 2026) now says "Implement the whole HRM." On 28 November 2026 Modules 1, 2 and 3 were built, one slice for each PDF item. All data is fictional and comes from the seed. The attrition model learns from synthetic data.

## What is implemented

| Area | Status |
|---|---|
| Sign-in (adapted from Project #1: scrypt, lockout, timing equalisation), server-side sessions, CSRF protection, sign-out | Implemented |
| Sign-in account administration: HR creates a joiner's PeopleOS sign-in from an approved onboarding case and the person sets their own password with a one-time activation link; ending a job in Module 1 closes the sign-in and revokes its sessions; an HR administrator can close a leaver's sign-in at once or reopen it with a new link; an approved work e-mail change moves the sign-in e-mail | Implemented (HR hands the link over, there is no e-mail delivery; no MFA; the login and activation rate limiter lives inside one process; other systems such as company e-mail, VPN or badge are records only) |
| Role-based + relationship-based access control (self / reporting line / HR) with audited denials | Implemented |
| Hash-chained, verifiable security audit log with auditor UI | Implemented |
| People directory over the Core HR tables (fictional company "Corvane Industries") | Implemented |
| Module catalogue, health/readiness, request metrics, structured logging | Implemented |
| Web client: design system, app shell, login, overview, directory, audit, system, module pages | Implemented |
| **4.2.1 HR Copilot ("Ask HR")**: answers about leave, pay, benefits and policies from the asker's own record and a versioned policy handbook, with cited sources; refuses questions about other people; deterministic by default, optional OpenAI-compatible adapter; it reads the asker's own leave balances, pay grade and active benefit enrolments (port `BenefitsDirectory`), and a question in Turkish gets a Turkish answer | Implemented (rule-based by default; the optional adapter was tried once against a local model, on 11 December 2026, and rejects an answer that cites no retrieved excerpt; a fake OpenAI-compatible server in the test suite also proves its request, refusal and timeout paths; the Turkish keywords and answer texts cover leave, pay, benefits, requests and onboarding, while the policy handbook stays in English; it does not read payslips and cannot book leave) |
| **4.2.2 Workflow automation**: leave, document, onboarding and general requests; multi-step approvals with a state machine, history, approval inbox, idempotent submission, outbox-delivered notifications, request-type builder for HR administrators; attached .txt, .csv and text-based PDF files get a rule-based reading marked "suggested, not verified" until an approver confirms it (FR-WORKFLOW-012); steps can go to a department queue such as IT & Security or Finance (FR-WORKFLOW-013) | Implemented (document reading is rule-based, not AI; scanned PDFs are refused because there is no OCR) |
| **4.2.3 Decision support**: skill-gap analysis, training suggestions and role matching with a visible score breakdown; every recommendation needs a human review; a hiring shortlist for an open requisition and team allocation proposals, both rule-based and reviewed by a second person (FR-DECISION-007/008) | Implemented (skills come from Module 2; accepting a suggestion records a decision only, nobody is moved) |
| **4.2.4 Engagement**: anonymous surveys with a minimum group size of 5, feedback inbox, recognition, lexicon-based sentiment estimates | Implemented |
| **Module 1, Core HR**: employee file, organisation and positions, time and leave (leave requests and their approvals have their own API under `/hr/leave`), payroll and benefits (pay history, change pay, bonuses, deductions; overtime, part-month and unpaid-day pay, and a late overtime week paid once in the next open run), self-service (own file, payslips, bank change, name or work e-mail change approved by HR, an installable web app that is checked at 390 px; a service worker keeps the app shell only, so the app opens without a network and offers "Update available") | Implemented (payroll rates are fictional and it is not a legal payroll engine; the service worker never stores an API answer and is registered in the production build only, so HR data cannot be read or written offline, and there is no native app; the approval engine behind leave requests is Module 4's, shared on purpose through a port, FR-TIME-009; there is no public holiday calendar) |
| **Module 2, Talent**: recruiting, onboarding and offboarding, performance and goals, learning, career and succession; HR erases candidate data by hand after the retention date, and applies an internal hire to the Module 1 employee record; a CV can be uploaded as a .txt or text-based .pdf file (2 MB, 20 pages) and its text is screened; joiner and leaver tasks and documents take attached files; access grants and revokes go through the `AccessProvisioner` port | Implemented (no scheduled job erases candidate data; screening is keyword matching; there is no OCR, so a scanned PDF is refused, and no .docx; the access adapter is `recorded` by default and calls no outside system, an optional signed webhook to one operator-set URL must be switched on in the environment; uploaded files are fictional demo files, kept in the database) |
| **Module 3, People analytics**: dashboard (with output per FTE from output that HR enters by hand), forecasts, attrition model with a fairness check by department, tenure band and age band, skills, scenarios; saving the same forecast twice gives one run | Implemented (the attrition model learns from synthetic data and claims no real accuracy; the load target at 100 users is not met for Modules 2 and 3, see the benchmark results) |
| **Evidence and operations**: automated accessibility check with axe (`frontend/e2e/a11y.spec.ts`) and a phone-sized end-to-end spec (`frontend/e2e/ess-mobile.spec.ts`); a database connection budget that the API checks at start (`WEB_CONCURRENCY`, pool settings in `.env.example`, ADR-009) | Implemented (the axe check does not replace a manual review; no screen reader was used) |

## Repository map

| Path | Contents |
|---|---|
| `backend/app/core` | Kernel: config, DB, errors, logging, middleware, metrics, rate limiting |
| `backend/app/platform` | Identity & access, audit, catalogue, notifications (outbox, relay, inbox), system endpoints |
| `backend/app/modules/core_hr` | **Module 1**: `hris/`, `org/`, `attendance/`, `payroll/`, `ess/`, plus the Core HR ports, access policy, SQL adapters and directory API |
| `backend/app/modules/experience` | **Module 4**: `workflows/`, `copilot/`, `providers/`, `decision/`, `engagement/` |
| `backend/app/modules/talent` | **Module 2**: `recruiting/`, `lifecycle/`, `performance/`, `learning/`, `career/`, plus the skills catalogue behind the `SkillsDirectory` port |
| `backend/app/modules/analytics` | **Module 3**: `dashboard/`, `planning/`, `attrition/`, `skills/` |
| `backend/app/worker.py` | Worker process (`python -m app.worker`): outbox relay and five scheduled jobs |
| `backend/migrations` | Alembic migrations |
| `backend/tests` | **Backend tests**: `unit/`, `integration/`, `module4/`, `core_hr/`, `talent/`, `analytics/`, `security/`, `reliability/`, `architecture/` |
| `frontend/src` | React + TypeScript client (`features/`, `layouts/`, `components/ui/`, `services/`, `styles/`) |
| `frontend/src/**/*.test.tsx` | **Frontend unit tests** (Vitest) |
| `frontend/e2e` | **End-to-end tests** (Playwright) — also produce `docs/screenshots/` |
| `benchmarks/` | Locust workload and reproducible benchmark runner |
| `docs/` | Requirements, architecture views, ADRs, diagrams, design system, security, testing, benchmarking |
| `docker-compose.yml` | Prototype deployment |

## Run it

### Option A — Docker (one command)

```bash
docker compose up --build
```

Open http://localhost:8080. Migrations, the fictional seed data and the worker start automatically. The seed job runs `python -m app.seed --employees 240 --history`. The history adds 24 months of leavers, which Module 3 needs for the attrition model and the forecasts. The Compose files and a CI job "Docker compose smoke test" exist. This development machine has no Docker, so we never ran this path locally. An earlier project note records one passing CI run of that job on 27 November 2026, before Modules 1–3 were added; we could not re-check it on 11 December 2026, and no CI run covers Modules 1–3 yet. See PROJECT_STATUS.

### Option B — local development

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24 and PostgreSQL 16.

```bash
createdb peopleos
```

```bash
cd backend && uv sync && export PEOPLEOS_DATABASE_URL=postgresql+psycopg://$USER@localhost:5432/peopleos
```

```bash
uv run alembic upgrade head && uv run python -m app.seed
```

Other demo seed commands (all fictional data). A seeded database is left alone unless you pass `--reset`:

```bash
uv run python -m app.seed --history             # adds 24 months of leavers; trains the attrition model in Module 3
uv run python -m app.seed --reset --history     # start over with the history
uv run python -m app.seed --employees 5000 --history   # large demo; took 76 s on SQLite; the 5,000-employee mode took 133 s on PostgreSQL 16.2 (one run each, see the test report)
```

```bash
uv run uvicorn app.main:app_factory --factory --port 8000
```

In a second terminal, start the worker. It delivers notifications and runs five jobs: three daily (certification expiry reminders, overdue onboarding and offboarding tasks, internal mobility sync), `lifecycle_file_retention` (daily: deletes the files of a completed joiner or leaver case `PEOPLEOS_LIFECYCLE_FILE_RETENTION_DAYS` days after it closed, 365 by default) and `lifecycle_access` (every minute: sends due access requests; it sends nothing in the default `recorded` mode). Set `PEOPLEOS_JOBS_INTERVAL_SECONDS` to run the jobs more often:

```bash
cd backend && uv run python -m app.worker
```

In a third terminal, start the frontend:

```bash
cd frontend && npm ci && npm run dev
```

Open http://localhost:5173. API docs: http://localhost:8000/api/docs. The service worker is registered only by a production build (`npm run build`, then `npm run preview` or the nginx image); the dev server never registers it.

Access provisioning for joiners and leavers (Module 2): `PEOPLEOS_ACCESS_PROVISIONER` is `recorded` by default (nothing leaves PeopleOS; a person confirms each grant by hand). `webhook` posts a signed JSON request (HMAC-SHA256, headers `X-PeopleOS-Signature`, `X-PeopleOS-Timestamp`, `Idempotency-Key`) to the one URL in `PEOPLEOS_ACCESS_WEBHOOK_URL`. The URL and `PEOPLEOS_ACCESS_WEBHOOK_SECRET` (at least 32 characters) are read from the environment only; the app refuses to start in webhook mode with a missing secret or an http URL (except localhost outside production). Redirects are not followed. Related settings: `PEOPLEOS_ACCESS_WEBHOOK_TIMEOUT_SECONDS` (5), `PEOPLEOS_ACCESS_WEBHOOK_MAX_ATTEMPTS` (5), `PEOPLEOS_LIFECYCLE_FILE_RETENTION_DAYS` (365).

Number of API worker processes: uvicorn reads `WEB_CONCURRENCY` (set to 2 in `.env.example`, which Compose uses). Each worker has its own database pool, so the app refuses to start in production when `WEB_CONCURRENCY` x (`PEOPLEOS_DB_POOL_SIZE` + `PEOPLEOS_DB_MAX_OVERFLOW`) is above `PEOPLEOS_DB_CONNECTION_BUDGET` (80; PostgreSQL allows 100 by default). See ADR-009.

### Demo accounts (fictional)

There are 6 base accounts, and 8 when the demo activity is on (the default; `--no-demo-activity` turns it off), because two department approver accounts are added. All accounts use the password `PeopleOS-demo-2026`. To change it, set `PEOPLEOS_DEMO_PASSWORD` before seeding.

| E-mail | Role | Try |
|---|---|---|
| ayla.demir@corvane.example | Employee | Ask HR about leave or pay; request leave; answer the pulse survey; ask about a colleague's salary → refused |
| mert.kaya@corvane.example | Manager | Approve Ayla's leave in Approvals; talent decisions for the team; team leave but not pay |
| selin.aydin@corvane.example | HR specialist | People-team approvals, policy versions, survey results and feedback inbox, all compensation (audited) |
| deniz.arslan@corvane.example | HR administrator | As HR specialist, plus the request-type builder and role profiles |
| ops.admin@corvane.example | System administrator | System health; no HR data |
| audit@corvane.example | Auditor | Audit log, integrity verification; no HR data |
| it.approvals@corvane.example | Manager (head of IT & Security; only with demo activity) | Decide the IT step of the "Equipment purchase" request in Approvals |
| finance.approvals@corvane.example | Manager (head of Finance; only with demo activity) | Decide the Finance step of the "Equipment purchase" request in Approvals |

Five wrong passwords lock an account for 15 minutes. This is by design.

## Test

```bash
cd backend && uv run pytest
```

```bash
cd backend && PEOPLEOS_TEST_DATABASE_URL=postgresql+psycopg://$USER@localhost:5432/peopleos_test uv run pytest
```

```bash
cd backend && uv run ruff check app tests && uv run mypy
```

```bash
cd frontend && npm run lint && npm run typecheck && npm test
```

An optional live check of the Copilot language-model adapter against a local model is skipped unless `PEOPLEOS_LLM_LIVE=1` is set and an OpenAI-compatible server answers on a loopback address (`backend/tests/module4/test_copilot_llm_live.py`). No external service is called.

For end-to-end tests, the backend, worker and frontend must be running. For repeated runs, raise the login rate limit with `PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=300`:

```bash
cd frontend && npx playwright install chromium && npx playwright test
```

The end-to-end specs include `a11y.spec.ts` (axe, keyboard and reduced motion) and `ess-mobile.spec.ts` (phone profile at 390 px). Test counts, dates, the commands behind them and the traceability: see [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). This README gives no counts, so that it cannot drift from the report.

## Benchmark

```bash
createdb peopleos_bench && BENCH_DB_URL=postgresql+psycopg://$USER@localhost:5432/peopleos_bench benchmarks/run_benchmarks.sh 60
```

Modules 1-3 have their own runner, `benchmarks/run_benchmarks_m123.sh` (`BENCH_BACKEND=postgres` for four workers on PostgreSQL). Results: [docs/benchmarking/PERFORMANCE_RESULTS.md](docs/benchmarking/PERFORMANCE_RESULTS.md). Market comparison: [docs/benchmarking/MARKET_COMPARISON.md](docs/benchmarking/MARKET_COMPARISON.md).

## Architecture

Start at [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md). It covers drivers, alternatives, rationale and patterns. It also links to the Module, Component & Connector and Allocation views. Decisions are in [docs/adr/](docs/adr/).

## Troubleshooting

- `postmaster became multithreaded during startup` (macOS Homebrew PostgreSQL): start PostgreSQL with `LC_ALL=en_US.UTF-8`.
- Docker says "Cannot connect to the Docker daemon": start Docker Desktop, or use Option B.
- 429 on sign-in: the limit is 20 per minute per IP. Wait a minute, or raise `PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE` locally.
- Sign-in keeps failing with the right password: the account is locked for 15 minutes after five failures. The message is deliberately generic. To reset the demo data, re-seed with `uv run python -m app.seed --reset`.
- No notifications arrive: the worker (`python -m app.worker`) is not running. Requests still work. Notifications wait in the outbox.
- API types are out of date: run `scripts/export_openapi.sh` after you change backend schemas.

## Known limitations

See [PROJECT_STATUS.md](PROJECT_STATUS.md#known-limitations).
