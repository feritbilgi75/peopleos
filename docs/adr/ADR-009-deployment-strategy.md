# ADR-009: Docker images + Compose for the prototype; Kubernetes-style topology proposed for production

- **Status:** Accepted · **Related:** ALLOCATION_VIEWS.md

## Decision
Two images (backend, web). Compose runs db, migrate, seed, backend, web with an internal data network. Production proposal: managed PostgreSQL/Redis, 3+ API and 2+ worker pods, TLS everywhere, secrets manager, OpenTelemetry. No deployment to external infrastructure is performed by this project.

## Consequences
+ One command for evaluators. − Docker Desktop must be running; native PostgreSQL path documented as fallback.

## Note (2026-12-11): database connection budget
Runs 6 and 7 (`docs/benchmarking/PERFORMANCE_RESULTS.md`) had HTTP 503 answers. Their count matched the PostgreSQL `too many clients already` errors. Four workers with the old pool of 20 + 20 could ask for 160 connections, and PostgreSQL allows 100 by default. That the pool size caused the errors is an inference from these numbers.

Each API worker process has its own pool. So the API can hold up to `WEB_CONCURRENCY × (PEOPLEOS_DB_POOL_SIZE + PEOPLEOS_DB_MAX_OVERFLOW)` connections. The new defaults are a pool of 10 plus an overflow of 5 for each worker.

| Setup | API connections | Outbox worker | Total | PostgreSQL limit |
|---|---|---|---|---|
| Compose (`WEB_CONCURRENCY=2`) | 2 × 15 = 30 | 4 + 2 = 6 | 36 | 100 |
| Benchmark runs (4 workers) | 4 × 15 = 60 | 6 | 66 | 100 |

`PEOPLEOS_DB_CONNECTION_BUDGET` (default 80) caps the API's share. With `environment=production`, the app does not start if the API can ask for more. The other 20 connections are left for migrations, the seed and admin sessions. Raise the budget only together with `max_connections`. uvicorn reads `WEB_CONCURRENCY`. Compose no longer passes `--workers`, so this variable sets the worker count.

When every pooled connection is busy, a request waits at most `PEOPLEOS_DB_POOL_TIMEOUT_SECONDS` (default 5). After that, SQLAlchemy raises its pool `TimeoutError`. The API now answers it the same way as a refused connection: 503 `service_unavailable`, logged as `database_unavailable`. Before this change, a pool timeout gave a 500. A SQLite file database uses the same wait.

Under heavy load, requests should now wait in the pool instead of failing at PostgreSQL. This was checked in-process only: with the pool full, a request got 503 after the wait. It has not been load tested.
