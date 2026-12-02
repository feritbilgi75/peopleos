# PeopleOS

An HR operating system for medium and large organisations. It is CS411 Software Architecture Design, Project #2 (Bilkent University, Fall 2026–2027).

PeopleOS is a modular monolith: one application split into separate modules. It has four HRM modules (Core HR, Talent, People Analytics, AI-Powered HR Experience & Automation) on a shared platform (identity, audit, events, notification, integration). This repository contains the full architecture, the shared platform and a working implementation of all four modules.

> Scope notice. The first handout said "Implement only Marketing Automation Module". None of its four modules has that name. On 24 November 2026 the team read this as Module 4 and built it (RC-001, [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md)). On 27 November 2026 the instructor wrote that all four modules should be implemented. The updated handout (PDF creation date 1 December 2026) now says "Implement the whole HRM." On 28 November 2026 Modules 1, 2 and 3 were built, one slice for each PDF item. All data is fictional and comes from the seed. The attrition model learns from synthetic data.

## What is implemented

| Area | Status |
|---|---|
| Sign-in (adapted from Project #1: scrypt, lockout, timing equalisation), server-side sessions, CSRF protection, sign-out | Implemented |
| Role-based + relationship-based access control (self / reporting line / HR) with audited denials | Implemented |
| Hash-chained, verifiable security audit log with auditor UI | Implemented |
| People directory over the Core HR tables (fictional company "Corvane Industries") | Implemented |
| Module catalogue, health/readiness, request metrics, structured logging | Implemented |
| Web client: design system, app shell, login, overview, directory, audit, system, module pages | Implemented |
| **4.2.1 HR Copilot ("Ask HR")**: answers about leave, pay, benefits and policies from the asker's own record and a versioned policy handbook, with cited sources; refuses questions about other people; deterministic by default, optional OpenAI-compatible adapter | Implemented |
| **4.2.2 Workflow automation**: leave, document, onboarding and general requests; multi-step approvals with a state machine, history, approval inbox, idempotent submission, outbox-delivered notifications, request-type builder for HR administrators | Partial (FR-WORKFLOW-012/013 not built: document processing and cross-department processes) |
| **4.2.3 Decision support**: skill-gap analysis, training suggestions and role matching with a visible score breakdown; every recommendation needs a human review | Partial (FR-DECISION-007/008 not built: recruitment recommendations and workforce allocation; skills come from Module 2) |
| **4.2.4 Engagement**: anonymous surveys with a minimum group size of 5, feedback inbox, recognition, lexicon-based sentiment estimates | Implemented |
| **Module 1, Core HR**: employee file, organisation and positions, time and leave, payroll and benefits (pay history, change pay, bonuses, deductions), self-service | Implemented (payroll rates are fictional; no pay for part of a month) |
| **Module 2, Talent**: recruiting, onboarding and offboarding, performance and goals, learning, career and succession | Implemented (candidate data is not deleted yet; internal hires do not change the Module 1 record) |
| **Module 3, People analytics**: dashboard, forecasts, attrition model, skills, scenarios | Implemented (the attrition model learns from synthetic data and claims no real accuracy) |

## Repository map

| Path | Contents |
|---|---|
| `backend/app/core` | Kernel: config, DB, errors, logging, middleware, metrics, rate limiting |
| `backend/app/platform` | Identity & access, audit, catalogue, notifications (outbox, relay, inbox), system endpoints |
| `backend/app/modules/core_hr` | **Module 1**: `hris/`, `org/`, `attendance/`, `payroll/`, `ess/`, plus the Core HR ports, access policy, SQL adapters and directory API |
| `backend/app/modules/experience` | **Module 4**: `workflows/`, `copilot/`, `providers/`, `decision/`, `engagement/` |
| `backend/app/modules/talent` | **Module 2**: `recruiting/`, `lifecycle/`, `performance/`, `learning/`, `career/`, plus the skills catalogue behind the `SkillsDirectory` port |
| `backend/app/modules/analytics` | **Module 3**: `dashboard/`, `planning/`, `attrition/`, `skills/` |
| `backend/app/worker.py` | Worker process (`python -m app.worker`): outbox relay and three scheduled jobs |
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

Open http://localhost:8080. Migrations, the fictional seed data and the worker start automatically. The seed job runs `python -m app.seed --employees 240 --history`. The history adds 24 months of leavers, which Module 3 needs for the attrition model and the forecasts. The Docker smoke test of our GitHub CI passed on 27 November 2026 (before Modules 1–3 were added). We have not run this path on our own machines; see PROJECT_STATUS.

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

In a second terminal, start the worker. It delivers notifications and runs three daily jobs (certification expiry reminders, overdue onboarding and offboarding tasks, internal mobility sync). Set `PEOPLEOS_JOBS_INTERVAL_SECONDS` to run the jobs more often:

```bash
cd backend && uv run python -m app.worker
```

In a third terminal, start the frontend:

```bash
cd frontend && npm ci && npm run dev
```

Open http://localhost:5173. API docs: http://localhost:8000/api/docs.

### Demo accounts (fictional)

All accounts use the password `PeopleOS-demo-2026`. To change it, set `PEOPLEOS_DEMO_PASSWORD` before seeding.

| E-mail | Role | Try |
|---|---|---|
| ayla.demir@corvane.example | Employee | Ask HR about leave or pay; request leave; answer the pulse survey; ask about a colleague's salary → refused |
| mert.kaya@corvane.example | Manager | Approve Ayla's leave in Approvals; talent decisions for the team; team leave but not pay |
| selin.aydin@corvane.example | HR specialist | People-team approvals, policy versions, survey results and feedback inbox, all compensation (audited) |
| deniz.arslan@corvane.example | HR administrator | As HR specialist, plus the request-type builder and role profiles |
| ops.admin@corvane.example | System administrator | System health; no HR data |
| audit@corvane.example | Auditor | Audit log, integrity verification; no HR data |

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

For end-to-end tests, the backend, worker and frontend must be running. For repeated runs, raise the login rate limit with `PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=300`:

```bash
cd frontend && npx playwright install chromium && npx playwright test
```

On 28 November 2026 the lead's run on SQLite collected 2,032 backend tests: 2,023 passed, 9 skipped and none failed. 649 Vitest tests passed in the frontend. The full backend package also ran on PostgreSQL 16.2: 2,032 collected, 2,030 passed, 2 skipped and none failed. pytest printed no summary line, so the test report explains how we counted. The 78 end-to-end tests passed twice on SQLite and twice on PostgreSQL 16.2. Latest results and traceability: [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md).

## Benchmark

```bash
createdb peopleos_bench && BENCH_DB_URL=postgresql+psycopg://$USER@localhost:5432/peopleos_bench benchmarks/run_benchmarks.sh 60
```

Results: [docs/benchmarking/PERFORMANCE_RESULTS.md](docs/benchmarking/PERFORMANCE_RESULTS.md). Market comparison: [docs/benchmarking/MARKET_COMPARISON.md](docs/benchmarking/MARKET_COMPARISON.md).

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
