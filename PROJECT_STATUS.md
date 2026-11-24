# PeopleOS — Project Status

_Last updated: 2026-11-24 (development session 1, Module 4 added). Deadlines (PDF p.4): report + code **11 Dec 23:59**, presentation slides **12 Dec 23:59**._

## Current phase

Phases 0–8 complete. **Module 4 is implemented** (RC-001 resolved 2026-11-24). Phases 9 (report/presentation) and 10 (final audit) pending.

## Blocker

None. RC-001 is resolved; attach the instructor's original confirmation (e-mail or forum post) to [REQUIREMENT_CLARIFICATIONS.md](docs/requirements/REQUIREMENT_CLARIFICATIONS.md) for the report.

## Done

- Assignment read; Project #1 login design (scrypt, lockout, timing equalisation, hash-chained audit) reviewed and ported.
- Requirements: clarifications, stakeholders + traceability, FR/QA catalogue with acceptance criteria, quality attribute scenarios, lightweight ATAM-style trade-off analysis.
- Architecture: alternatives and rationale, patterns with evidence, module catalogue (all four modules), Module views (decomposition, uses + DSM, layered, data model), C&C (full + prototype), Allocation (deployment prod/prototype, install, work-assignment template), 8 sequence diagrams, 11 ADRs, data dictionary, threat model, permission matrix. 9 Graphviz diagrams (source + SVG + PNG).
- Backend (Python 3.12/FastAPI/SQLAlchemy/Alembic/PostgreSQL): identity, sessions, RBAC + resource policy, audit chain, catalogue, Core HR port + synthetic adapter, directory, health, metrics, structured logging, fictional seed (5,000-employee capable).
- Frontend (React/TS/Tailwind/Radix/TanStack Query): brand assets, design system, app shell (collapsible rail, ⌘K palette, breadcrumbs, menus, mobile drawer), login, overview, directory with profile sheet, audit log, system health, module pages, 403/404.
- Tests: 97 backend (PostgreSQL), 9 frontend unit, 12 e2e; 97 % backend line coverage; architecture conformance tests.
- Independent audit by a separate reviewer agent; all high/medium findings fixed or documented ([AUDIT_FINDINGS.md](docs/testing/AUDIT_FINDINGS.md)).
- Benchmarks (Locust, 10/50/100 users, login), market comparison with sources.
- Docker Compose, Dockerfiles, nginx with CSP, CI workflow, README, CLAUDE.md, three project skills.
- **Module 4 (2026-11-24):**
  - Workflow engine: state machine as data, multi-step approvals, assignee-only decisions, no self-approval, leave booked through a Core HR write port, idempotency keys, row-lock concurrency control, history.
  - Request-type builder; transactional outbox, relay worker and in-app notification inbox.
  - HR Copilot ("Ask HR"): deterministic intents, own-data facts, role-filtered BM25 retrieval over a versioned policy handbook, citation guard, refusals for other people's data, rate limit, private history.
  - Optional OpenAI-compatible adapter with fallback.
  - Decision support: weighted, explainable skill scoring, training suggestions, role matching, human review. Skills come from a synthetic Module 2 fixture.
  - Engagement: anonymous surveys with k = 5 suppression, feedback inbox, recognition, lexicon sentiment.
  - 13 new frontend screens and a notification bell.
- **Tests:**
  - Backend: 331 tests on PostgreSQL, 97% coverage.
  - Frontend: 15 unit tests and 22 end-to-end tests (three consecutive green runs).
  - 23 screenshots.
  - Two new concurrency/crash tests, both shown to fail without their fixes.
- **Benchmark:** a Module 4 scenario was added, with Copilot latency reported separately.
- **Docs:** 10 diagrams, including the new Module 4 ERD; the documents were updated to match the code.


## Pending

1. Run `docker compose up --build` once with Docker Desktop running (written, **not verified**; now includes the `worker` service).
2. Push to GitHub and get a real CI result (workflow **never executed**; the e2e job now also starts the worker).
3. Report (≤ 30 pages) and slides (≤ 15 min) — `docs/report/`, `docs/presentation/` are empty. Material ready: diagrams, 23 screenshots, test/benchmark reports, ADRs.
4. Fill the work-assignment table with real team members (ALLOCATION_VIEWS §3). Not invented.
5. Automated accessibility audit (axe) — not done.
6. Optional: try the OpenAI-compatible adapter against a real or local model (needs a decision on provider and data agreement); only a fake transport has been tested.

## Assumptions

- Python backend + TypeScript browser client satisfies "Code should be Python or Go" (RC-002).
- "Marketing Automation Module" means Module 4 (RC-001, confirmed by the team on 2026-11-24).
- Synthetic skills data is acceptable input for decision support.
- Synthetic Core HR data is acceptable to support the implemented module.
- Benchmark on a developer laptop is acceptable as "benchmark"; competitor performance is not public.

## Known limitations

- Login rate limiter and metrics are in-process (per worker); production needs Redis/OTel.
- No MFA (Project #1 had TOTP; recommended for production).
- Account lockout can be triggered by others (accepted trade-off, T24).
- CSRF token not bound to session (T25); no login CSRF protection beyond SameSite=Strict.
- Expired sessions are not purged; limiter key map is unbounded under many distinct IPs.
- Audit chain detects but cannot prevent tampering; no external anchoring.
- Main JS chunk 574 kB (182 kB gzip); Module 4 pages load as separate chunks.
- Docker path and CI unverified (see Pending).
- Module 4:
  - The Copilot is rule-based by default; no real LLM has been evaluated.
  - No circuit breaker on the optional provider.
  - The Copilot rate limit is per process.
  - Notifications are in-app only (no e-mail sender) and need the worker process; there is no alert on outbox age.
  - The workflow builder is form-based, not drag-and-drop; there is no `failed` workflow state.
  - Survey anonymity does not protect against a database insider (T27).
  - Policy retrieval is lexical (BM25), not semantic.


## Skills / tools

Available and used: `frontend-design` skill (its guidance was applied to the Module 4 screens), built-in browser, Playwright, Graphviz, PostgreSQL, Locust, web search, one independent reviewer subagent. Available but not installed: `feature-dev`, `security-guidance`, `code-review` plugins (user must install). Details: [docs/DEVELOPMENT_CAPABILITIES.md](docs/DEVELOPMENT_CAPABILITIES.md).

## Test status

See [docs/testing/TEST_REPORT.md](docs/testing/TEST_REPORT.md). All suites green locally on 2026-11-24.

## Next actions

1. Store the instructor's RC-001 confirmation in the repository.
2. Start Docker Desktop, run `docker compose up --build`, record the result here.
3. Create the GitHub repository and push; confirm CI.
4. Draft the report and slides from `docs/` (use the `peopleos-release-audit` skill before submitting).
