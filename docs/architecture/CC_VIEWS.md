# Component & Connector Views

C&C views show elements that exist at runtime: processes, data stores and clients. They also show the connectors through which these elements interact (course slides "C&C Styles"). Every connector is labelled with its protocol. Multiplicities are in brackets.

## 1. Full architecture

![C&C full](../diagrams/rendered/cc-full.svg)

### Components

| Component | Type | Multiplicity | Ports / interfaces | Notes |
|---|---|---|---|---|
| Web client (SPA) | Client | N | HTTPS JSON REST (out) | React; holds no secrets; session cookie is HttpOnly |
| Mobile ESS client | Client | N | HTTPS REST | Prototype: the same web client as an installable web app (manifest) with a service worker that keeps the app shell only. The worker never answers `/api/` or `/health`, never touches a write and is registered in the production build only (FR-ESS-010, T61), so there is no offline reading or writing of HR data. No native mobile app. |
| Reverse proxy / TLS terminator | Connector-hosting component | 1–2 | HTTPS in, HTTP out | WAF, TLS 1.3, static assets |
| API server | Server process (modular monolith) | 2..n stateless replicas | REST `/api/v1`, SQL client, RESP client, HTTPS client | All modules run in-process |
| Worker | Process | 1..n | Outbox poller, bus subscriber, SQL, HTTPS | Design: notification sender, analytics projector, LLM calls. **Prototype: it runs the outbox relay and five scheduled jobs** (`app/worker.py`): `certification_expiry`, `lifecycle_overdue` and `lifecycle_file_retention` once a day, `career_sync` once an hour and `lifecycle_access` once a minute (it sends due access requests to the optional webhook and does nothing in the default `recorded` mode). The workflow engine does not run here. It runs inside the API process, in the request transaction. |
| PostgreSQL | Shared-data repository | 1 primary + standby | SQL/TCP (TLS) | Module-owned tables |
| Event bus (Redis Streams) | Pub-sub connector | 1 | publish / consumer groups | At-least-once delivery |
| Redis | Data store | 1 | RESP | Rate limits, short-lived cache |
| Object storage | Data store | 1 | S3 API | Personnel documents (design). **Prototype: the bytes of a personnel document sit in the column `hr_document.content` of PostgreSQL, with a 2 MB limit. Files attached to workflow requests (.txt, .csv and text-based PDF) sit in `xp_workflow_document.content`, also 2 MB each.** |
| LLM provider | External component (untrusted) | 0..1 | HTTPS | Optional; local or deterministic provider otherwise |
| External systems | External | n | SMTP, webhook, SAML/OIDC, batch files | Payroll, IdP, e-mail. Design only, except one built connector: the optional access webhook of Module 2 (HTTPS, HMAC-SHA256 signed JSON with an `Idempotency-Key`, one URL from the operator's environment, no redirects, off by default; no real target system was connected, T57, T58) |

### Connectors

| Connector | Style | Sync/async | Semantics | Failure handling |
|---|---|---|---|---|
| Browser ↔ API | Client-Server, request-reply | Sync | JSON over HTTPS; cookie session + CSRF header | Structured error body with request id; UI shows retry / sign-in |
| Module ↔ module | In-process call through ports | Sync | Python call, same transaction | Exceptions roll back the request transaction |
| API/Worker ↔ PostgreSQL | Shared Data, transactional | Sync | One transaction per request/job; row locks where ordering matters | Pool pre-ping, 5 s pool timeout, 3 s connect timeout; readiness → 503 |
| Module → outbox → bus | Publish-Subscribe via Transactional Outbox | Async | Event row committed with the state change; relay publishes after commit | Relay retries; consumers idempotent by event id |
| Bus → subscribers | Publish-Subscribe | Async | Consumer groups; at-least-once | Dead-letter stream after N attempts |
| Worker → LLM provider | Call-return over HTTPS | Sync (inside async job or streaming response) | Minimised prompt; no credentials or IDs | 15 s timeout, bounded retries with backoff, circuit breaker, labelled fallback |

### Runtime constraints

- API replicas keep no in-memory session state. Sessions live in the database or Redis, so any replica can serve any request.
- Workers never call the API over HTTP. They use the same modules in-process and talk to the database directly. They communicate with other processes through shared data and the bus.
- Only the worker zone has outbound access to the LLM provider (deployment view).

## 2. Implemented prototype

![C&C prototype](../diagrams/rendered/cc-prototype.svg)

| Component | Implementation |
|---|---|
| SPA | `frontend/src` — TanStack Query cache, React Router |
| Proxy | Vite dev proxy (`frontend/vite.config.ts`) or nginx (`frontend/nginx.conf`) |
| API process | Uvicorn + FastAPI (`backend/app/main.py`). The worker count comes from `WEB_CONCURRENCY` (2 in `.env.example`, used by Compose). The app checks workers x pool limit against the database connection budget (ADR-009). |
| Middleware | `RequestContextMiddleware` (`backend/app/core/middleware.py`) |
| Services | Platform: `AuthService`, `DirectoryService`, `AuditService`, `NotificationService`. Module 1: `HrisService`, `OrgService`, `TimeService`, `PayrollService`, `EssService`. Module 2: `RecruitingService`, `LifecycleService`, `PerformanceService`, `FeedbackService`, `LearningService`, `CareerService`. Module 3: `DashboardService`, `PlanningService`, `AttritionService`, `SkillsService`. Module 4: `WorkflowService`, `CopilotService`, `DecisionService`, `StaffingDecisionService`, `EngagementService`. |
| Outbox | `EventPublisher` writes `ntf_outbox_event` in the caller's transaction |
| Worker process | `python -m app.worker` → `OutboxRelay` (`backend/app/platform/notifications/relay.py`) and the scheduler `JobRunner` with five jobs (`backend/app/worker.py`). A failing job is logged and retried later. It does not stop the other jobs. |
| LLM connector | `LLMProvider` port; `DeterministicProvider` by default, `OpenAICompatibleProvider` optional (called synchronously from the API with an 8 s timeout and template fallback) |
| Adapters | 25 adapters, one for each cross-module port, wired in `app/container.py: Ports`. Examples: `SqlCoreHRDirectory`, `SqlLeaveLedger`, `SqlSkillsDirectory`, `SqlOrgDirectory`, `SqlEmployeeLifecycle`, `SqlJobMoves`, `SqlPayrollAggregates`, `SqlPerformanceRecords`, `SqlRoleMatcher`, `SqlRecruitmentShortlist`, `SqlStaffingSignals`, `WorkflowLeaveRequests` (Module 4's workflow engine implementing the Module 1 port `LeaveRequests`) `SqlAccountAdmin` (the identity write port) and `SqlBenefitsDirectory` (own benefits for the Copilot). The full list is in [`MODULE_CATALOGUE.md`](MODULE_CATALOGUE.md#ports-between-modules-implemented). |
| Database | PostgreSQL 16 (SQLite only for fast unit tests) |

Not present in the prototype:

- An event bus or broker. The outbox table is the only queue, and the relay is its only consumer.
- Redis.
- Object storage. Personnel documents and request attachments are stored in the database.
- An analytics projector. Module 3 reads the other modules through their ports, in bulk, inside the API process at request time (ADR-012).
- Any real LLM endpoint.

The prototype differs from the full design (§1) in one place. The design routes LLM calls through the worker zone. The prototype calls the optional provider synchronously from the API. Answers are interactive, and the default provider makes no network call.

In-process rate limiting and metrics are documented single-replica limitations (risk R-2). The rate limit on `/auth/activate` uses the same in-process limiter as sign-in, so it counts per worker process too. The attrition training lock (`_TRAINING` in `attrition/service.py`) works inside one process too. Two API processes could train two models at once.

### Request lifecycle (implemented)

1. The browser sends `GET /api/v1/directory/employees/42/compensation` with the HttpOnly session cookie.
2. Middleware assigns or validates `X-Request-ID` and starts the timer.
3. `current_principal` hashes the token and loads the session and user in one query. It checks revocation, absolute expiry and idle timeout.
4. `require(DIRECTORY_READ)` checks the role permission.
5. `DirectoryService.compensation` asks the port whether the employee exists. Then it calls `policy.can_read_compensation(principal, 42)`.
6. If access is denied, an `access.denied` audit row is written and committed. The response is 403 with a generic body. If HR reads another person's data, a `data.sensitive_read` audit row is written and the response is 200.
7. The transaction commits before the response starts (function-scoped DB dependency).
8. Middleware adds security headers and records latency per route template. It logs one JSON line, with no body and no identifiers in the path. It does this also for unhandled 500 errors, which the middleware turns into a sanitised response.
