# PeopleOS — project instructions

CS411 Project #2. Source of truth: `docs/requirements/CS411-Project#2-2026.pdf`. Read `PROJECT_STATUS.md` first.

## Scope rule (RC-001)
The first handout (8 Nov 2026) said "Implement only Marketing Automation Module". No module has that name. On 2026-11-24 we read it as Module 4 (RC-001) and built it (`backend/app/modules/experience`). On 2026-11-27 the instructor wrote that all four HRM modules should be implemented. The updated handout (PDF creation date 1 Dec 2026) now says "Implement the whole HRM." Modules 1–3 are built too: `core_hr`, `talent` and `analytics`, in `backend/app/modules`. All four modules are implemented, which matches the updated handout. RC-001 is superseded; its record stays as history. The first handout is kept as `docs/requirements/CS411-Project#2-2026_v1-2026-11-08.pdf`. All data is fictional and comes from `app/seed.py` (seed data, not real HR records). Never describe more than the code does: the known limits are in `PROJECT_STATUS.md` (for example, payroll rates are fictional and the attrition model learns from synthetic data).

## Architecture constraints (enforced by `backend/tests/architecture`)
- Modular monolith: `app/core` (kernel) → `app/platform/*` → `app/modules/*`. Composition root: `app/main.py`, `app/api.py`, `app/container.py`.
- Layers per module: `api.py` (presentation) → `service.py` (application, no FastAPI imports) → domain files (`permissions.py`, `policy.py`, `ports.py`, `domain.py`; no FastAPI/SQLAlchemy/Pydantic) ← `models.py`/`repository.py`/`adapters.py` (infrastructure).
- Modules talk to each other only through `ports.py`. ORM models are imported only inside their owning package. No package cycles.
- Table prefixes per module (`identity_`, `audit_`, `hr_`, …). No FKs across modules.
- Authorization: role permission via `require(Permission.X)` **and** resource policy in the owning module. Never rely on hiding UI.
- Write `access.denied` audit events for denials and commit them before raising.

## Commands
- Run the outbox worker alongside the API for notifications: `cd backend && uv run python -m app.worker`.
- Backend: `cd backend && uv run pytest` · Postgres: set `PEOPLEOS_TEST_DATABASE_URL` · `uv run ruff check app tests && uv run ruff format app tests && uv run mypy`
- Frontend: `cd frontend && npm run lint && npm run typecheck && npm test && npm run build`
- E2E: servers running (`.claude/launch.json`), then `cd frontend && npx playwright test`
- After backend schema changes: `scripts/export_openapi.sh` (regenerates `frontend/src/types/api.gen.ts`); after model changes: `uv run alembic revision --autogenerate` and `uv run alembic check`.
- Local Postgres here: `LC_ALL=en_US.UTF-8 pg_ctl -D .local/pgdata -o "-p 54329 -k /tmp" start`

## Frontend principles
Tokens only (`frontend/src/styles/tokens.css`; ESLint rejects raw hex). Follow `docs/design/DESIGN_SYSTEM.md`: Instrument Sans with width axis, navy rail, blue accent only for primary action/focus/current nav/links, sentence case, no uppercase eyebrows, no KPI-card grids, no fabricated metrics. Every status pill has text. Use the frontend-design skill for new screens and review in a browser at 1440, 1280, 768 and 390 px.

## Security rules
No real personal data; demo data only via `app/seed.py`. Never log passwords, tokens, pay values or request bodies (log formatter is allow-listed). Never commit `.env`. Never weaken a test to make it pass.

## Definition of done
Requirement understood → code in the right layer → authz + validation + failure handling → meaningful tests passing (both DBs where relevant) → UI verified in browser → `docs/requirements/REQUIREMENTS.md` status, `docs/testing/TEST_REPORT.md` and affected views/ADRs updated → `PROJECT_STATUS.md` updated.
