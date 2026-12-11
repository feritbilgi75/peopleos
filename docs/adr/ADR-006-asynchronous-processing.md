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

## Note (2026-12-11): the same pattern for access requests, and five scheduled jobs
Module 2 writes one `ta_access_request` row (grant or revoke) in the same transaction as the case change that causes it, and delivers it after commit: right after an approval by the API, and later by the worker job `lifecycle_access` (every minute) for retries (back-off 30 s doubling, five attempts by default) and for a leaver's revoke on the last working day. Each request has a unique idempotency key that is sent on every attempt, and the rows are claimed with `FOR UPDATE SKIP LOCKED` on PostgreSQL. In the default `recorded` mode nothing is sent. `app/worker.py` now runs five scheduled jobs beside the relay: `certification_expiry`, `lifecycle_overdue`, `career_sync`, `lifecycle_access` and `lifecycle_file_retention`. See FR-LIFE-014, T57 and T58.
