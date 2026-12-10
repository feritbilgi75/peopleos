# Module 4 — Implementation Plan

RC-001 was resolved on 2026-11-24: Module 4 is confirmed. On 2026-11-27 the instructor asked for all four modules, and Modules 1–3 were built on 2026-11-28. The updated handout (PDF creation date 2026-12-01) says "Implement the whole HRM.", so RC-001 is superseded. Module 4 is built. This plan describes the Module 4 build as it was on 2026-11-24 and 2026-11-27. The plans of the other modules are in `plans/`. REQUIREMENTS.md and PROJECT_STATUS.md track the status of each milestone.

## 0. Package layout

This is the layout in the code on 2026-11-27. The first plan listed more files, for example `domain.py`, `knowledge/`, `outbox.py` and `local.py`. They do not exist. The notes after the block say where that work went.

```
backend/app/modules/experience/
  api.py              mounts the four sub-package routers and the personal summary
  deps.py             builds the Module 4 services for each request
  support.py          helpers shared by the sub-packages: audited denials, audit records
  ports.py            LLMProvider (Protocol) and its DTOs: Fact, Excerpt, CompositionRequest, Composition
  reference_data.py   fictional workflow definitions and policy handbook, loaded by the seed
  copilot/            intents.py, knowledge.py, text.py (pure); service.py, api.py, models.py
  workflows/          state_machine.py, forms.py, policy.py (pure); service.py, repository.py, api.py, models.py
  decision/           scoring.py (pure); service.py, api.py, models.py
  engagement/         aggregation.py, sentiment.py (pure); service.py, api.py, models.py
  providers/          deterministic.py (default), openai_compatible.py (optional), factory.py
backend/app/platform/notifications/   service.py (EventPublisher), relay.py (OutboxRelay), models.py, api.py
backend/app/modules/talent/           ports.py (SkillsDirectory), adapters.py, models.py (skills; synthetic on 2026-11-27, real Module 2 data now)
backend/app/worker.py                 outbox relay (on 2026-11-27 only; three scheduled jobs added 2026-11-28)
frontend/src/features/{copilot,requests,admin,policies,growth,talent,engagement}/
```

- There is no `domain.py` in `copilot/`. Its pure code is in `intents.py`, `knowledge.py` and `text.py`.
- Policy retrieval is in `copilot/text.py` (BM25), not in a `knowledge/` package.
- There is no `outbox.py` in `workflows/`. The outbox is a platform part (`platform/notifications`). The workflow service writes to it through `EventPublisher`.
- The ports `SkillsDirectory` and `LeaveLedger` live in `modules/talent/ports.py` and `modules/core_hr/ports.py`. There is no `PolicyRetriever` or `NotificationSender` port in `experience/ports.py`. The relay has an `ExternalSender` protocol.
- There is no `providers/local.py`.
- On 2026-11-27 the worker ran the outbox relay and nothing else. Since 2026-11-28 it also runs three scheduled jobs for Module 2. The workflow engine runs in the API process.

The boundary tests extend automatically. `experience` imports `core_hr.ports`, `talent.ports` and public platform interfaces only.

## Outcome (2026-11-24)

| # | Status | Where the evidence is |
|---|---|---|
| M1 | Done | `workflows/`, `tests/module4/test_workflows_api.py`, `tests/unit/test_workflow_domain.py`, `tests/reliability/test_workflow_concurrency.py` |
| M2 | Done (in-app channel; e-mail sender is an interface only) | `platform/notifications/`, `app/worker.py`, `tests/reliability/test_outbox_relay.py` |
| M3 | Done (form-based builder, not drag-and-drop) | `frontend/src/features/admin/RequestTypesPage.tsx`, `test_builder_*`, `e2e/module4.spec.ts` |
| M4 | Done (lexical BM25 retrieval instead of PostgreSQL full-text, so tests run on SQLite too) | `copilot/`, `tests/module4/test_copilot_api.py` |
| M5 | Done for an OpenAI-compatible adapter, tested with a fake transport; no local model adapter; no real provider called | `providers/`, `tests/unit/test_copilot_domain.py` |
| M6 | Done (skills came from a synthetic fixture on 2026-11-24. Since 2026-11-28 they come from the real Module 2 data through the same `SkillsDirectory` port) | `decision/`, `modules/talent/`, `tests/module4/test_decision_api.py` |
| M7 | Done | `engagement/`, `tests/module4/test_engagement_api.py` |
| M8 | Done: overview "Waiting for you" uses real counts; Locust `ExperienceUser` scenario with Copilot as its own row | `benchmarks/`, `docs/benchmarking/PERFORMANCE_RESULTS.md` |

On 2026-11-27 the code got more fixes: approver routing, leave-form validation, idempotency-key reuse, no self-review of recommendations, survey privacy and the Copilot scope guard. They are listed in `PROJECT_STATUS.md` and `REQUIREMENTS.md`.

Four PDF items were not built when this plan was written: document processing and cross-departmental processes (§4.2.2), and recruitment and workforce-allocation recommendations (§4.2.3). They were built on 2026-12-10 (FR-WORKFLOW-012/013, FR-DECISION-007/008); `REQUIREMENTS.md` has the rows.

The `failed` state of the draft below was not implemented. The only side effect that can fail after approval is leave booking. It is checked in the same transaction, so a failure returns 409 and nothing changes.

## 1. Milestones (original plan)

| # | Milestone | Key requirements | Main tests |
|---|---|---|---|
| M1 | Workflow state machine + persistence + approval inbox | FR-WORKFLOW-001…004, 006, 009 | Exhaustive transition table; unauthorized approve 403 + audit; concurrent approve → one 200 / one 409 (PostgreSQL) |
| M2 | Outbox + worker + notifications + idempotency | FR-WORKFLOW-005, 007; QAS-REL-2 | Kill worker between commit and send → exactly one notification; duplicate `Idempotency-Key` → same instance |
| M3 | Workflow builder (admin) | FR-WORKFLOW-008 | Saved definition executes end-to-end in Playwright |
| M4 | Policy KB + Copilot (deterministic provider) | FR-AI-001…004, 006 | Answers cite chunk ids; restricted policy never cited to employee; cross-user conversation 404; prompt-injection corpus cannot change scope |
| M5 | Optional external/local LLM adapter | FR-AI-005; QAS-REL-4, QAS-PRIV-3 | Provider timeout → labelled fallback, no 5xx; request recorder shows no restricted fields |
| M6 | Decision support | FR-DECISION-001…005 | Score breakdown sums to total; protected attributes absent from input schema; review required before "accepted" |
| M7 | Engagement | FR-ENGAGE-001…006; QAS-PRIV-2 | Anonymous response has no user link via any API; groups < 5 suppressed; one response per eligible user |
| M8 | Dashboard metrics from real Module 4 data; benchmark Copilot separately | QA-PERF-003 | Locust scenario with/without LLM |

## 2. Workflow state machine (draft)

States: `draft, submitted, pending_approval, approved, rejected, in_progress, completed, cancelled, failed`.

| From → To | Actor | Guard |
|---|---|---|
| draft → submitted | requester | definition active |
| submitted → pending_approval | system | first step exists |
| pending_approval → pending_approval | assignee approve | more steps remain |
| pending_approval → approved | assignee approve | last step |
| pending_approval → rejected | assignee reject | reason required |
| draft/submitted/pending_approval → cancelled | requester or HR admin | not yet approved |
| approved → in_progress → completed | system / task owners | onboarding-type workflows |
| any non-terminal → failed | system | side effect exhausted retries; HR can retry |

The state machine is a pure transition table (data). So the builder edits steps without changing code, and tests go through every pair.

## 3. Copilot pipeline (deterministic default)

1. Authenticate and rate limit (for example 20 questions per minute per user).
2. Classify the intent with fixed rules (keywords, regex and small rules). The result is one of `leave_balance | policy_question | benefits | onboarding_tasks | unknown`.
3. Fetch authorized facts through ports. The scope is always the asker's own employee id. For managers, it can include their reports when explicitly requested.
4. Retrieve policy text: PostgreSQL full-text search over chunks, filtered by `visible_to_roles`. Return the top-k chunks with scores.
5. Compose the answer. The deterministic template provider fills in facts and quoted excerpts. The optional LLM provider receives only facts and excerpts, wrapped in delimiters. Its instruction says they are data.
6. Validate that the output cites only retrieved chunk ids. Strip anything else.
7. Persist the conversation (owner-scoped). Audit metadata only.

## 4. Open questions for the team (non-blocking)

- Which LLM, if any, may be used in the demo (cost, data agreement)?
- Survey anonymity threshold: we propose k = 5.
- Which workflows to show live in the 15-minute demo? We propose a leave request from start to finish, plus a Copilot leave question.
