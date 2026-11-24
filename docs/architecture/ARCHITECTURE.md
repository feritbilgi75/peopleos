# PeopleOS — Software Architecture

> Status: architecture covers all four HRM modules; the implemented prototype covers the shared platform and a read-only Core HR fixture adapter. Module 4 implementation is on hold pending RC-001 ([clarifications](../requirements/REQUIREMENT_CLARIFICATIONS.md)).

## 1. Product

**PeopleOS** is an API-first HR platform for 1–20 k-employee organisations. It is the single source of truth for employee information and hosts HR processes, talent management, workforce intelligence and AI-assisted services as modules over one shared platform (identity, audit, events, notification, integration).

## 2. Architectural drivers

| Driver | Source | Why it drives the architecture |
|---|---|---|
| Security | PDF p.3 | Payroll, health and personal data; many roles with different reach (self / team / company). Authorization must depend on role **and** relationship. |
| Data privacy | PDF p.3 | Field-level minimisation; anonymous feedback; AI must not leak data across users. |
| High performance | PDF p.3 | Interactive HR screens; p95 < 300 ms proposed for ordinary reads (QAS-PERF-1). |
| Reliability | PDF p.3 | Approvals and notifications must not be lost or duplicated (QAS-REL-2/3). |
| Modifiability | PDF p.1 "modular, API-first" | Four large modules, built incrementally by a small team; adapters for external HRIS, payroll, LLMs. |
| Team & scope constraints | Course project | Small team, one semester, Python backend required (PDF p.3). |

## 3. Alternatives considered

| Criterion | Layered monolith | **Modular monolith + ports & adapters + async workers** | Microservices | SOA (ESB) |
|---|---|---|---|---|
| Fit for team size (3–5 devs) | Good | **Good** | Poor — one service per person, high ops load | Poor |
| Deployment complexity | Low | **Low** (one image, two process types) | High (N pipelines, service mesh) | High |
| Security | Single enforcement point, but rules leak across layers | **Single enforcement point; policies inside owning module** | Auth in every service; more attack surface (east-west traffic) | Central ESB = central risk |
| Reliability | No partial failures; but long tasks block requests | **In-process calls + outbox for async work** | Network partial failures everywhere; needs sagas | ESB single point of failure |
| Performance | In-process | **In-process; no serialization between modules** | Network hop per module call | ESB hop |
| Modifiability | Weak — features cut across layers | **Strong inside module boundaries; enforced by tests** | Strong, but contract changes need coordination | Medium |
| Scalability | Vertical / replicas | **Stateless replicas + worker pool; modules extractable later** | Independent per service | Medium |
| Data ownership | Shared tables | **Table prefixes per module; cross-module access via ports** | Database per service | Shared |

**Decision (ADR-001):** a **modular monolith** — one deployable backend whose modules have explicit public interfaces and private data — combined with **ports & adapters** at the edges and an **outbox + worker** process for asynchronous work. It gives microservice-like boundaries without distributed-system failure modes the reliability and performance drivers would otherwise have to pay for. Microservices were rejected because their main benefit (independent scaling and deployment per team) does not apply to one small team and HR's low-QPS workload, while their cost (network failures, distributed transactions for approvals, east-west authentication) works directly against reliability and security. Boundaries are enforced by `backend/tests/architecture/test_module_boundaries.py`, so a module can later be extracted into a service if load or organisational growth justifies it.

## 4. Styles and patterns

Terminology follows the course: an **architectural style** describes the element and relation types of a view (e.g. Layered, Client-Server); an **architectural pattern** is a reusable solution to a recurring architectural problem (e.g. Ports & Adapters, Transactional Outbox); a **design pattern** is a code-level solution (Repository, Strategy).

| Name | Kind | Problem | Where (evidence) | Status |
|---|---|---|---|---|
| Modular monolith | Style (module + deployment) | Boundaries without distribution cost | `backend/app/platform/*`, `backend/app/modules/*`, boundary tests | Implemented |
| Layered | Module style | Separate HTTP, use cases, rules, persistence | `api.py` → `service.py` → `policy.py`/`permissions.py` → `models.py`/`adapters.py`; [layered.svg](../diagrams/rendered/layered.svg) | Implemented, test-enforced |
| Client-Server (REST) | C&C style | Browser client, central server, many clients | `frontend/src/services/api.ts` ↔ `/api/v1/*` | Implemented |
| Shared Data (repository) | C&C style | Persistent, consistent HR records | PostgreSQL, transactional per request (`core/db.py: session_scope`) | Implemented |
| Ports & Adapters | Pattern | Replace data sources (synthetic → real HRIS; LLM providers) without touching consumers | `CoreHRDirectory`, `LeaveLedger`, `SkillsDirectory`, `LLMProvider`; adapters wired in `app/container.py: Ports` | Implemented |
| Repository | Design pattern | Isolate SQL from use cases | `platform/identity/repository.py` | Implemented |
| Dependency Injection / Composition root | Design pattern | Swap clock, hasher, DB in tests | `app/container.py`, FastAPI `Depends` in `identity/deps.py`; tests inject `FrozenClock` | Implemented |
| Policy (authorization) object | Design pattern | Resource-level rules testable in isolation | `modules/core_hr/policy.py` | Implemented |
| Hash chain (tamper-evident log) | Pattern (security tactic) | Detect audit tampering | `platform/audit/domain.py: canonical_hash`, `service.py: verify_chain` | Implemented |
| Publish-Subscribe | C&C style | Decouple producers (workflow transitions) from consumers (notifications, analytics) | Designed: [cc-full.svg](../diagrams/rendered/cc-full.svg). The prototype has one consumer (the relay) and no broker | Architecture only |
| Transactional Outbox | Pattern | Reliable event publication without 2-phase commit | `platform/notifications/service.py: EventPublisher`, `relay.py: OutboxRelay`, `tests/reliability/test_outbox_relay.py` | Implemented |
| State Machine | Pattern | Valid workflow transitions only | `modules/experience/workflows/state_machine.py` (transition table as data), exhaustive test | Implemented |
| Strategy | Design pattern | Interchangeable LLM providers | `providers/deterministic.py`, `providers/openai_compatible.py`, selected by `providers/factory.py` | Implemented |
| Idempotency key | Pattern (reliability tactic) | Safe retries of request submission | `Idempotency-Key` header, unique `(requester, key)` | Implemented |
| Pessimistic row lock | Concurrency tactic | One decision per approval step | `workflows/repository.py: instance(for_update=True)`, `tests/reliability/test_workflow_concurrency.py` | Implemented |
| Communicating Processes | C&C style | API vs. background workers | API and `app/worker.py` communicate through the outbox table | Implemented |

Patterns marked "architecture only" are **not** claimed as implemented anywhere in the report.

**Transactional Outbox + relay.** *Problem:* a workflow decision and its notification must not diverge (decision saved but no notification, or a notification for a rolled-back decision). *Implementation:* `EventPublisher.publish` inserts an outbox row in the same transaction as the transition, history and audit rows; the worker claims due rows (`FOR UPDATE SKIP LOCKED` on PostgreSQL), inserts notifications with `ON CONFLICT DO NOTHING` on `(event_id, recipient)`, and marks the row published; failures back off exponentially, up to 5 attempts. *Evidence:* crash-before-commit and lost-acknowledgement tests deliver exactly once. *Cost:* a second process to run and monitor; notifications are delayed by the poll interval (1 s).

**State Machine as data.** *Problem:* approval flows differ per request type, but illegal moves (approving a cancelled request) must be impossible. *Implementation:* `TRANSITIONS` lists every legal (state, action, guard) → state; definitions in the database change only the steps. *Evidence:* all 112 state × action × guard combinations are tested.

### Pattern details (implemented ones)

**Ports & Adapters — Core HR directory.** *Problem:* Module 4 and the platform need employee, leave and compensation data, but Module 1 is not implemented. *Participants:* port `CoreHRDirectory` (Protocol + DTOs), adapter `SqlCoreHRDirectory`, consumer `DirectoryService`. *Benefits:* consumers never import ORM models (test-enforced), so a real HRIS client replaces the synthetic adapter with no consumer change (QAS-MOD-1). *Cost:* DTO mapping code; one more indirection. *Alternative:* direct ORM queries from consumers — rejected, would couple every module to Module 1's schema. *Quality impact:* modifiability ↑, testability ↑, negligible performance cost.

**Layered with executable rules.** *Problem:* in small teams layering erodes quickly. *Implementation:* AST import graph tests reject domain → framework, application → HTTP, kernel → upper layers, platform → business modules, cross-module imports other than `ports`, foreign ORM model imports, and package cycles. *Evidence:* the cycle test caught a real `identity ↔ audit` cycle during development; the audit HTTP router was moved to `platform/audit_api.py` to resolve it.

**Hash-chained audit.** *Problem:* auditors must trust that the log was not edited by an insider with DB access. *Implementation:* each event stores `prev_hash` and `hash = SHA-256(canonical JSON + prev_hash)`; a single-row chain head is created race-free (`INSERT … ON CONFLICT DO NOTHING`) and locked `FOR UPDATE` on append so concurrent writers cannot fork the chain (verified by `tests/reliability/test_audit_concurrency.py`, 8 threads × 15 events; this test runs only against PostgreSQL — set `PEOPLEOS_TEST_DATABASE_URL`, as CI does — and is skipped on SQLite). *Limitation:* detects tampering, does not prevent it; an attacker who rewrites the whole chain and head is detected only by an external anchor (production: periodic export of the head hash to WORM storage).

## 5. Views

| View | Style | Document | Diagram(s) |
|---|---|---|---|
| Module | Decomposition | [MODULE_VIEWS.md §1](MODULE_VIEWS.md#1-decomposition-style) | [module-decomposition](../diagrams/rendered/module-decomposition.svg) |
| Module | Uses | [MODULE_VIEWS.md §2](MODULE_VIEWS.md#2-uses-style) | [module-uses](../diagrams/rendered/module-uses.svg) |
| Module | Layered | [MODULE_VIEWS.md §3](MODULE_VIEWS.md#3-layered-style) | [layered](../diagrams/rendered/layered.svg) |
| Module | Data model | [MODULE_VIEWS.md §4](MODULE_VIEWS.md#4-data-model-style) | [erd](../diagrams/rendered/erd.svg) |
| C&C | Client-Server, Shared Data, Pub-Sub, Communicating Processes | [CC_VIEWS.md](CC_VIEWS.md) | [cc-full](../diagrams/rendered/cc-full.svg), [cc-prototype](../diagrams/rendered/cc-prototype.svg) |
| Allocation | Deployment, Install, Work assignment | [ALLOCATION_VIEWS.md](ALLOCATION_VIEWS.md) | [deployment-production](../diagrams/rendered/deployment-production.svg), [deployment-prototype](../diagrams/rendered/deployment-prototype.svg), [install](../diagrams/rendered/install.svg) |
| Behaviour | Sequence | [BEHAVIOR_VIEWS.md](BEHAVIOR_VIEWS.md) | Mermaid (inline) |

Module catalogue with interfaces, events and data ownership for all four modules: [MODULE_CATALOGUE.md](MODULE_CATALOGUE.md). Decisions: [`../adr/`](../adr/).

## 6. Why the database appears in several views

In the **data-model** (module) view the database is a set of tables owned by modules — a static, design-time structure. In the **C&C** view it is a runtime *component* (a shared-data repository) reached through a transactional SQL connector. In the **deployment** view it is a *process on an execution environment* (managed PostgreSQL in the data zone). Same thing, three different questions: what is stored and who owns it; how components interact at runtime; where it runs and who can reach it.
