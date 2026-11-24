# ADR-006: Transactional outbox + worker process (no Celery in the prototype)

- **Status:** Accepted, implemented 2026-11-24 (outbox + relay worker; no broker yet) · **Related:** QA-REL-002/003, FR-WORKFLOW-005/007

## Decision
State changes and their events are written in the same DB transaction (outbox table). A worker process (same image, different command) polls with `FOR UPDATE SKIP LOCKED`, publishes/handles events, marks them sent. Consumers are idempotent by event id. Redis Streams is the production bus; the prototype can poll PostgreSQL directly.

## Alternatives
Celery + RabbitMQ/Redis (mature, but dual-write problem between DB commit and enqueue unless combined with an outbox anyway; extra infrastructure); FastAPI BackgroundTasks (lost on crash — violates QAS-REL-2).

## Consequences
+ No lost or duplicated side effects after crashes. − Polling latency (~1 s) and extra table.

## Evidence
Implemented: `backend/app/platform/notifications/` (publisher, relay) and `backend/app/worker.py`; tested in `tests/reliability/test_outbox_relay.py`. Sequence in BEHAVIOR_VIEWS §6. The event bus remains future work: the relay delivers in-app notifications directly.
