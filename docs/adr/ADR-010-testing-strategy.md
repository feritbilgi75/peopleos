# ADR-010: Test pyramid tied to requirement IDs; the same backend suite on SQLite and PostgreSQL

- **Status:** Accepted · **Related:** all QA-*, TEST_REPORT.md

## Decision
- Backend: unit (pure rules), integration (HTTP through `TestClient`, real DB), security (auth bypass enumeration from OpenAPI, CSRF, leakage), reliability (concurrent audit appends, DB outage), architecture conformance.
- Fast default on in-memory SQLite; CI also runs on PostgreSQL (`PEOPLEOS_TEST_DATABASE_URL`) where concurrency tests are meaningful.
- Frontend: Vitest + Testing Library for forms and role-aware rendering.
- E2E: Playwright against the real running stack; also produces the report screenshots.
- Deterministic time (`FrozenClock`) and data (seeded RNG).
- Tests are named after requirement IDs in docstrings; traceability matrix maps them.

## Consequences
+ Evidence-based requirement status. − E2E requires running servers (documented; CI job provided).
