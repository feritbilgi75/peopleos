# PeopleOS — Software Architecture

> Status: the architecture covers all four HRM modules. The prototype implements the shared platform and Module 4 (HR experience and automation). Modules 1–3 are architecture only. Their Core HR and Talent data are synthetic fixtures that feed Module 4. RC-001 was resolved on 2026-11-24 ([clarifications](../requirements/REQUIREMENT_CLARIFICATIONS.md)).

## 1. Product

**PeopleOS** is an API-first HR platform for organisations with 1–20 k employees. It is the single source of truth for employee information. HR processes, talent management, workforce intelligence and AI-assisted services run as modules on one shared platform. The platform provides identity, audit, events, notification and integration.

## 2. Architectural drivers

| Driver | Source | Why it drives the architecture |
|---|---|---|
| Security | PDF p.3 | The system holds payroll, health and personal data. Many roles have different reach (self, team, company). Access depends on the role **and** on the relationship to the data. |
| Data privacy | PDF p.3 | Show only the fields a user needs. Keep feedback anonymous. The AI must not leak one user's data to another. |
| High performance | PDF p.3 | HR screens are interactive. We propose p95 < 300 ms for ordinary reads (QAS-PERF-1). |
| Reliability | PDF p.3 | Approvals and notifications must not be lost or duplicated (QAS-REL-2/3). |
| Modifiability | PDF p.1 "modular, API-first" | There are four large modules, built step by step by a small team. Adapters connect external HRIS, payroll and LLM systems. |
| Team and scope constraints | Course project | Small team, one semester, Python backend required (PDF p.3). |

## 3. Alternatives considered

| Criterion | Layered monolith | **Modular monolith + ports & adapters + async workers** | Microservices | SOA (ESB) |
|---|---|---|---|---|
| Fit for team size (3–5 devs) | Good | **Good** | Poor: about one service per person, high operations load | Poor |
| Deployment complexity | Low | **Low** (one image, two process types) | High (many pipelines, service mesh) | High |
| Security | One place to enforce rules, but rules leak across layers | **One place to enforce rules; policies live inside the owning module** | Auth in every service; larger attack surface (traffic between services) | The central ESB is a central risk |
| Reliability | No partial failures, but long tasks block requests | **In-process calls plus an outbox for async work** | Network failures everywhere; needs sagas | The ESB is a single point of failure |
| Performance | In-process | **In-process; no serialisation between modules** | A network hop per module call | An ESB hop |
| Modifiability | Weak: features cut across layers | **Strong inside module boundaries; tests enforce them** | Strong, but contract changes need coordination | Medium |
| Scalability | Vertical or replicas | **Stateless replicas plus a worker pool; modules can be extracted later** | Independent per service | Medium |
| Data ownership | Shared tables | **Table prefixes per module; cross-module access through ports** | One database per service | Shared |

**Decision (ADR-001):** a **modular monolith**. It is one deployable backend. Its modules have explicit public interfaces and private data. We add **ports & adapters** at the edges and an **outbox + worker** process for asynchronous work.

This gives boundaries like microservices without the failure modes of a distributed system.

We rejected microservices for three reasons:

- Their main benefit is independent scaling and deployment per team. We have one small team and a low-traffic HR workload, so we gain little.
- Their costs work against reliability and security. These costs are network failures, distributed transactions for approvals and authentication between services.
- The boundary test `backend/tests/architecture/test_module_boundaries.py` keeps modules separate. A module can move into its own service later if load or organisation growth requires it.

## 4. Styles and patterns

Terminology follows the course:

- An **architectural style** describes the element and relation types of a view (for example Layered, Client-Server).
- An **architectural pattern** is a reusable solution to a recurring architecture problem (for example Ports & Adapters, Transactional Outbox).
- A **design pattern** is a solution at code level (Repository, Strategy).

| Name | Kind | Problem | Where (evidence) | Status |
|---|---|---|---|---|
| Modular monolith | Style (module + deployment) | Clear boundaries without the cost of distribution | `backend/app/platform/*`, `backend/app/modules/*`, boundary tests | Implemented |
| Layered | Module style | Keep HTTP, use cases, rules and persistence apart | `api.py` → `service.py` → `policy.py`/`permissions.py` → `models.py`/`adapters.py`; [layered.svg](../diagrams/rendered/layered.svg) | Implemented, enforced by tests |
| Client-Server (REST) | C&C style | Browser client, central server, many clients | `frontend/src/services/api.ts` ↔ `/api/v1/*` | Implemented |
| Shared Data (repository) | C&C style | Persistent, consistent HR records | PostgreSQL, one transaction per request (`core/db.py: session_scope`) | Implemented |
| Ports & Adapters | Pattern | Replace data sources (synthetic to real HRIS, LLM providers) without changing consumers | `CoreHRDirectory`, `LeaveLedger`, `SkillsDirectory`, `LLMProvider`; adapters are wired in `app/container.py: Ports` | Implemented |
| Repository | Design pattern | Keep SQL out of use cases | `platform/identity/repository.py` | Implemented |
| Dependency Injection / Composition root | Design pattern | Swap the clock, hasher and database in tests | `app/container.py`, FastAPI `Depends` in `identity/deps.py`; tests inject `FrozenClock` | Implemented |
| Policy (authorization) object | Design pattern | Test resource-level rules on their own | `modules/core_hr/policy.py` | Implemented |
| Hash chain (tamper-evident log) | Pattern (security tactic) | Detect changes to the audit log | `platform/audit/domain.py: canonical_hash`, `service.py: verify_chain` | Implemented |
| Publish-Subscribe | C&C style | Separate producers (workflow transitions) from consumers (notifications, analytics) | Designed: [cc-full.svg](../diagrams/rendered/cc-full.svg). The prototype has one consumer (the relay) and no broker | Architecture only |
| Transactional Outbox | Pattern | Publish events reliably without two-phase commit | `platform/notifications/service.py: EventPublisher`, `relay.py: OutboxRelay`, `tests/reliability/test_outbox_relay.py` | Implemented |
| State Machine | Pattern | Allow only valid workflow transitions | `modules/experience/workflows/state_machine.py` (transition table as data), exhaustive test | Implemented |
| Strategy | Design pattern | Interchangeable LLM providers | `providers/deterministic.py`, `providers/openai_compatible.py`, chosen by `providers/factory.py` | Implemented |
| Idempotency key | Pattern (reliability tactic) | Safe retries when a request is submitted | `Idempotency-Key` header, unique `(requester, key)` | Implemented |
| Pessimistic row lock | Concurrency tactic | One decision per approval step | `workflows/repository.py: instance(for_update=True)`, `tests/reliability/test_workflow_concurrency.py` | Implemented |
| Communicating Processes | C&C style | Separate the API from background workers | The API and `app/worker.py` talk through the outbox table | Implemented |

Patterns marked "architecture only" are **not** claimed as implemented anywhere in the report.

### Pattern details (implemented ones)

**Transactional Outbox + relay**

- *Problem:* a workflow decision and its notification must not drift apart. We must not save a decision without a notification. We must not send a notification for a decision that was rolled back.
- *Implementation:* `EventPublisher.publish` inserts an outbox row in the same transaction as the transition, history and audit rows. The worker claims due rows (`FOR UPDATE SKIP LOCKED` on PostgreSQL). It inserts notifications with `ON CONFLICT DO NOTHING` on `(event_id, recipient)` and marks the row published. A failed row is retried with exponential back-off, up to 5 attempts.
- *Evidence:* tests for a crash before commit and for a lost acknowledgement. Each notification is delivered exactly once.
- *Cost:* there is a second process to run and monitor. Notifications are delayed by the poll interval (1 s).

**State Machine as data**

- *Problem:* approval flows differ per request type, but illegal moves (for example approving a cancelled request) must be impossible.
- *Implementation:* `TRANSITIONS` lists every legal combination of (state, action, guard) and its target state. Workflow definitions in the database change only the steps.
- *Evidence:* all 112 combinations of state, action and guard are tested (8 states × 7 actions × 2 guard values).

**Ports & Adapters: Core HR directory**

- *Problem:* Module 4 and the platform need employee, leave and compensation data, but Module 1 is not implemented.
- *Participants:* the port `CoreHRDirectory` (a Protocol with DTOs), the adapter `SqlCoreHRDirectory` and the consumer `DirectoryService`.
- *Benefits:* consumers never import ORM models (a test enforces this). A real HRIS client can replace the synthetic adapter without any change in consumers (QAS-MOD-1).
- *Cost:* extra DTO mapping code and one more layer of indirection.
- *Alternative:* consumers query the ORM directly. We rejected this because it would tie every module to the schema of Module 1.
- *Quality impact:* better modifiability and testability. The performance cost is negligible.

**Layered with executable rules**

- *Problem:* in small teams, layering breaks down quickly.
- *Implementation:* tests build an import graph from the code (AST). They reject these imports:
  - domain code importing a framework;
  - application code importing HTTP code;
  - the kernel importing upper layers;
  - the platform importing business modules;
  - one module importing another, except through `ports`;
  - a module importing a foreign ORM model;
  - package cycles.
- *Evidence:* the cycle test found a real `identity ↔ audit` cycle during development. We moved the audit HTTP router to `platform/audit_api.py` to remove it.

**Hash-chained audit**

- *Problem:* auditors must be able to trust that an insider with database access did not edit the log.
- *Implementation:* each event stores `prev_hash` and `hash = SHA-256(canonical JSON + prev_hash)`. A single-row chain head is created without a race (`INSERT … ON CONFLICT DO NOTHING`). It is locked with `FOR UPDATE` on every append, so concurrent writers cannot fork the chain.
- *Evidence:* `tests/reliability/test_audit_concurrency.py` uses 8 threads with 15 events each. This test runs only against PostgreSQL. Set `PEOPLEOS_TEST_DATABASE_URL`, as CI does. It is skipped on SQLite.
- *Limitation:* the chain detects tampering. It does not prevent it. If an attacker rewrites the whole chain and the head, only an external copy of the head hash can reveal it. For production we plan to export the head hash regularly to write-once storage (WORM). The prototype does not do this.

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

The module catalogue lists interfaces, events and data ownership for all four modules: [MODULE_CATALOGUE.md](MODULE_CATALOGUE.md). Decisions are in [`../adr/`](../adr/).

## 6. Why the database appears in several views

The same database answers three different questions in three views:

- **Data-model (module) view:** which data is stored, and which module owns it. The database is a set of tables owned by modules. This is a static, design-time structure.
- **C&C view:** how components interact at runtime. The database is a runtime *component* (a shared-data repository). It is reached through a transactional SQL connector.
- **Deployment view:** where it runs, and who can reach it. The database is a *process on an execution environment* (managed PostgreSQL in the data zone).
