# ADR-001: Modular monolith with ports & adapters and asynchronous workers

- **Status:** Accepted (worker part: designed, introduced with Module 4)
- **Related:** QA-SEC-*, QA-PERF-001, QA-REL-*, QA-MOD-001; [ARCHITECTURE.md §3](../architecture/ARCHITECTURE.md)

## Context
Four large HRM modules, one small student team, one semester. Primary drivers: security, privacy, performance, reliability (PDF p.3); the brief also asks for a "modular, API-first architecture".

## Decision
One backend deployable with explicit module packages (`app/platform/*`, `app/modules/*`), each exposing public interfaces (REST + in-process ports) and owning its tables. Asynchronous work runs in a worker process of the same image, fed by a transactional outbox.

## Alternatives
Layered monolith (no module boundaries), microservices, SOA with ESB — compared in ARCHITECTURE.md §3.

## Rationale
In-process calls avoid partial network failures and distributed transactions for approvals (reliability), avoid per-hop latency (performance), and keep one authentication/authorization enforcement point (security). Boundaries are still explicit and enforced, keeping modifiability and later extraction possible.

## Consequences
+ Simple deployment and debugging; one CI pipeline. + Strong consistency inside a request.
− Modules cannot scale or deploy independently. − Discipline needed to keep boundaries → mitigated by executable architecture tests.

## Evidence
`backend/tests/architecture/test_module_boundaries.py` (8 checks, passing); package cycle found and fixed during development.
