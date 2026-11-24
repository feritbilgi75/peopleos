---
name: peopleos-documentation-sync
description: Bring PeopleOS requirements status, traceability, test report and project status in line with the code and the latest real test runs.
---

# Documentation sync

1. Run all suites (backend SQLite + PostgreSQL, frontend unit, e2e if servers are up). Record exact counts and commands.
2. Update `docs/testing/TEST_REPORT.md` with the real output only. Never estimate counts or coverage.
3. For every requirement in `docs/requirements/REQUIREMENTS.md`, confirm each listed test exists (`pytest --collect-only -q | grep <name>`). Mark Implemented only with a passing test.
4. Update `PROJECT_STATUS.md` (phase, done, pending, blockers, known defects, next actions).
5. Regenerate API types if schemas changed: `scripts/export_openapi.sh`.
