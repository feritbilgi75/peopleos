# ADR-002: Python 3.12 + FastAPI + Pydantic + SQLAlchemy 2 + Alembic

- **Status:** Accepted · **Related:** RC-002, QA-PERF-001, QA-TEST-001

## Context
PDF p.3: "Code should be Python or Go." Project #1 used Flask with server-rendered templates.

## Decision
FastAPI (typed routes, dependency injection, generated OpenAPI), Pydantic v2 for validation, SQLAlchemy 2 ORM (sync sessions in the threadpool), Alembic migrations, PostgreSQL 16.

## Alternatives
Flask (reuse from Project #1, but no built-in schema/OpenAPI); Django (batteries included, but ORM/app layout fights our module boundaries); Go (fast, but slower development and the team's Project #1 code is Python).

## Consequences
+ OpenAPI drives the frontend's generated types (`scripts/export_openapi.sh`) → contract cannot drift. + `Depends` gives request-scoped DI.
− Sync SQLAlchemy uses a threadpool (default 40 threads) — adequate for HR load; async drivers are a future optimisation.

## Evidence
`backend/app/main.py`, `backend/openapi.json`, `frontend/src/types/api.gen.ts`.
