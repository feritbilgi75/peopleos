# Module 4 — Implementation Plan

RC-001 was resolved on 2026-11-24: Module 4 is confirmed. REQUIREMENTS.md and PROJECT_STATUS.md track the status of each milestone.

## 0. Package layout

```
backend/app/modules/experience/
  ports.py            LLMProvider, PolicyRetriever, SkillsPort, NotificationSender (Protocols + DTOs)
  copilot/            domain.py (intent, answer, citation), service.py, api.py, models.py
  knowledge/          policy documents, chunking, retrieval (PostgreSQL full-text + trigram)
  workflows/          state_machine.py (pure), service.py, api.py, models.py, outbox.py
  decision/           scoring.py (pure, weighted), service.py, api.py, models.py
  engagement/         surveys, responses, recognition, sentiment.py (lexicon), api.py
  providers/          deterministic.py (default), openai_compatible.py (optional), local.py (optional)
backend/app/worker.py  outbox relay + job loop (same image, `python -m app.worker`)
frontend/src/features/{copilot,workflows,decision,engagement}/
```

The boundary tests extend automatically. `experience` may import `core_hr.ports` and public platform interfaces only.

## Outcome (2026-11-24)

| # | Status | Where the evidence is |
|---|---|---|
| M1 | Done | `workflows/`, `tests/module4/test_workflows_api.py`, `tests/unit/test_workflow_domain.py`, `tests/reliability/test_workflow_concurrency.py` |
| M2 | Done (in-app channel; e-mail sender is an interface only) | `platform/notifications/`, `app/worker.py`, `tests/reliability/test_outbox_relay.py` |
| M3 | Done (form-based builder, not drag-and-drop) | `frontend/src/features/admin/RequestTypesPage.tsx`, `test_builder_*`, `e2e/module4.spec.ts` |
| M4 | Done (lexical BM25 retrieval instead of PostgreSQL full-text, so tests run on SQLite too) | `copilot/`, `tests/module4/test_copilot_api.py` |
| M5 | Done for an OpenAI-compatible adapter, tested with a fake transport; no local model adapter; no real provider called | `providers/`, `tests/unit/test_copilot_domain.py` |
| M6 | Done (skills from a synthetic Module 2 fixture) | `decision/`, `modules/talent/`, `tests/module4/test_decision_api.py` |
| M7 | Done | `engagement/`, `tests/module4/test_engagement_api.py` |
| M8 | Done: overview "Waiting for you" uses real counts; Locust `ExperienceUser` scenario with Copilot as its own row | `benchmarks/`, `docs/benchmarking/PERFORMANCE_RESULTS.md` |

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
