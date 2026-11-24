# ADR-009: Docker images + Compose for the prototype; Kubernetes-style topology proposed for production

- **Status:** Accepted · **Related:** ALLOCATION_VIEWS.md

## Decision
Two images (backend, web). Compose runs db, migrate, seed, backend, web with an internal data network. Production proposal: managed PostgreSQL/Redis, 3+ API and 2+ worker pods, TLS everywhere, secrets manager, OpenTelemetry. No deployment to external infrastructure is performed by this project.

## Consequences
+ One command for evaluators. − Docker Desktop must be running; native PostgreSQL path documented as fallback.
