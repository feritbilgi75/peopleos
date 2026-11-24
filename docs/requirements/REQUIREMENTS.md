# Requirements Catalogue — PeopleOS

**Source column.** `PDF p.N §x` = derived from the assignment PDF (`CS411-Project#2-2026.pdf`). `Team` = introduced by the PeopleOS team to make a PDF requirement concrete or testable.

**Status values.**
- **Implemented** — code exists and the listed tests pass (evidence: [`../testing/TEST_REPORT.md`](../testing/TEST_REPORT.md)).
- **Partial** — some acceptance criteria are met; the gap is stated.
- *(Former status "On hold (RC-001)" is no longer used: RC-001 was resolved on 2026-11-24 and Module 4 confirmed — [`REQUIREMENT_CLARIFICATIONS.md`](REQUIREMENT_CLARIFICATIONS.md).)*
- **Architecture only** — designed, not implemented in the prototype.

Priority: **M** must, **S** should, **C** could (MoSCoW).

Test IDs are pytest node IDs relative to `backend/tests/` (`B:`), Vitest files under `frontend/src` (`F:`), or Playwright specs under `frontend/e2e/` (`E:`).

---

## 1. Functional requirements

### 1.1 Shared platform (confirmed implementation scope)

| ID | Description | Source | Pri | Architectural relevance | Status | Acceptance criteria | Tests |
|---|---|---|---|---|---|---|---|
| FR-PLAT-001 | A user signs in with work e-mail and password. | PDF p.3 *Implementation* b.3 (adapt Project #1 login) | M | Identity module; Client-Server | Implemented | (1) Valid credentials → 200 + HttpOnly session cookie. (2) Wrong password, unknown e-mail and locked account return the same 401 body (no enumeration). (3) 5 consecutive failures lock the account for 15 min, also under parallel attempts. | B:`integration/test_auth_api.py`, F:`features/auth/LoginPage.test.tsx`, E:`auth.spec.ts` |
| FR-PLAT-002 | A user signs out; sessions expire after 30 min idle or 8 h absolute. | Team (refines QA-SEC) | M | Session store | Implemented | Logout revokes server-side session; expired/revoked token → 401. | B:`integration/test_auth_api.py::test_logout_revokes_session`, B:`unit/test_sessions.py` |
| FR-PLAT-003 | Navigation shows only modules and actions the user's role permits; the backend re-checks every request. | Team | M | Presentation + policy layer | Implemented | `/api/v1/me` returns the permission set; hidden UI never replaces backend checks. | B:`integration/test_authorization_api.py`, F:`layouts/AppShell.test.tsx` |
| FR-PLAT-004 | Auditors query the security audit log and verify its integrity. | PDF p.3 b.2 (security) → Team | M | Audit module (hash chain) | Implemented | Paginated, filterable list; `/verify` reports first broken link after tampering. | B:`unit/test_audit_chain.py`, B:`integration/test_audit_api.py` |
| FR-PLAT-005 | The application presents all four HRM modules and labels each as *implemented*, *synthetic data* or *architecture only*. | PDF p.1–2 (four modules) | M | Module catalogue | Implemented | `/api/v1/modules` returns 4 modules + sub-features with status; UI renders architecture-only pages without fake data. | B:`integration/test_modules_api.py`, E:`navigation.spec.ts` |
| FR-PLAT-006 | Authorized users look up fictional employees in a read-only directory supplied by a Core HR fixture adapter; profile fields depend on the viewer's relationship to the employee. | Team (supporting data for Module 4) | S | Core HR port + synthetic adapter | Implemented | Paginated (`limit` ≤ 100) search; employees see basic fields of others, full profile of self; managers see full profile of reports; HR sees all. | B:`integration/test_directory_api.py` |
| FR-PLAT-007 | Operators query liveness and readiness. | Team (QA-REL, QA-OBS) | M | Health endpoints | Implemented | `/health/live` 200 always; `/health/ready` 503 when DB unreachable. | B:`integration/test_health.py` |

### 1.2 Module 4 — AI-Powered HR Experience & Process Automation (implemented; confirmed RC-001)

| ID | Description | Source | Pri | Status | Acceptance criteria (summary) | Tests |
|---|---|---|---|---|---|---|
| FR-AI-001 | Natural-language questions about policies, payroll, leave and benefits. | PDF p.2 §4.2.1 | M | Implemented | Answer + cited sources; deterministic mode without paid API. | B:`module4/test_copilot_api.py::test_leave_question_uses_own_balance_and_cites_policy`, `::test_payroll_question_shows_only_own_pay`, E:`module4.spec.ts` |
| FR-AI-002 | Answers use only data the asker is authorized to see (authorization before retrieval). | PDF p.3 (security) + §4.2.1 | M | Implemented | Questions about another person's pay or leave are refused and audited; facts are always fetched for the session's own employee id. | B:`module4/test_copilot_api.py::test_questions_about_other_people_are_refused_and_audited`, `::test_prompt_injection_cannot_widen_scope` |
| FR-AI-003 | Conversation history per user; no cross-user access. | Team | S | Implemented | Other user's conversation id → 404 (read and append). | B:`module4/test_copilot_api.py::test_conversation_history_is_private` |
| FR-AI-004 | Policy knowledge base with categories, versions and access restrictions. | §4.2.1 | M | Implemented | Restricted policy never listed or cited to an unauthorized role; new versions replace old ones in retrieval; old versions stay readable. | B:`module4/test_copilot_api.py::test_restricted_policy_is_cited_only_to_authorised_roles`, `::test_policy_versions_and_retrieval_of_current_only`, `::test_policy_list_respects_visibility` |
| FR-AI-005 | Provider abstraction (`LLMProvider`): deterministic (default) and OpenAI-compatible adapter. | Team | M | Implemented (external adapter tested with a fake transport only; no real model was called) | Provider switched by configuration only. | B:`unit/test_copilot_domain.py::test_llm_adapter_sends_only_authorised_context_and_falls_back` |
| FR-AI-006 | Copilot rate limiting and audit logging. | Team | S | Implemented (limit per worker process) | 429 above limit; question text never in logs or audit details. | B:`module4/test_copilot_api.py::test_rate_limit`, `::test_questions_are_not_logged_or_audited_verbatim` |
| FR-WORKFLOW-001 | Workflow definitions (leave, onboarding, document approval, general request). | §4.2.2 | M | Implemented | Definitions stored as data, versioned. | B:`module4/test_workflows_api.py::test_definitions_are_data` |
| FR-WORKFLOW-002 | Employees submit requests that instantiate a workflow. | §4.2.2 | M | Implemented | Instance goes `draft → submitted → pending_approval`; leave checked against balance minus pending requests. | B:`module4/test_workflows_api.py::test_leave_request_end_to_end`, `::test_leave_validation_uses_balance_and_pending_requests` |
| FR-WORKFLOW-003 | Approvers approve/reject/cancel per allowed transition table. | §4.2.2 | M | Implemented | Invalid transition → 409; every state × action pair tested; reject needs a reason. | B:`unit/test_workflow_domain.py::test_every_state_action_pair`, `module4/test_workflows_api.py::test_reject_needs_reason_and_notifies_requester`, `::test_cancel_by_requester_and_visibility` |
| FR-WORKFLOW-004 | Only the assigned role/person can act on a step; nobody approves their own request. | §4.2.2 + QA-SEC | M | Implemented | Unauthorized approval → 403 + `access.denied` audit. | B:`module4/test_workflows_api.py::test_only_the_assignee_can_decide_and_denials_are_audited`, `::test_nobody_approves_their_own_request`, `unit/test_workflow_domain.py::test_can_act` |
| FR-WORKFLOW-005 | Notifications on state changes, delivered asynchronously (transactional outbox + worker). | §4.2.2 | M | Implemented (in-app channel; e-mail adapter is an interface only) | Exactly one notification per recipient after crashes and retries. | B:`reliability/test_outbox_relay.py`, `module4/test_workflows_api.py::test_transitions_notifications_and_audit_commit_together` |
| FR-WORKFLOW-006 | Complete workflow history / audit trail. | §4.2.2 | M | Implemented | Every transition persisted with actor, time and comment; audit event per decision. | B:`module4/test_workflows_api.py::test_leave_request_end_to_end`, `::test_onboarding_fulfilment_runs_to_completed` |
| FR-WORKFLOW-007 | Retry with idempotency keys; recovery of unfinished jobs. | Team (QA-REL) | M | Implemented | Duplicate submit with same key → same instance (200); keys are per user. | B:`module4/test_workflows_api.py::test_idempotency_key_returns_the_same_instance`, `reliability/test_outbox_relay.py` |
| FR-WORKFLOW-008 | Workflow builder for HR administrators. | §4.2.2 | S | Implemented (form-based step editor, not drag-and-drop) | Saved definition executes; new version does not affect running requests. | B:`module4/test_workflows_api.py::test_builder_creates_a_versioned_definition_that_executes`, `::test_builder_validation`, E:`module4.spec.ts` |
| FR-WORKFLOW-009 | Approval inbox and timeline view. | §4.2.2 | M | Implemented | Inbox lists only steps the user may decide; detail page shows history. | B:`module4/test_workflows_api.py::test_leave_request_end_to_end`, E:`module4.spec.ts` |
| FR-DECISION-001 | Skill profile and skill-gap analysis vs. configurable role requirements. | §4.2.3 | M | Implemented (skill data is a synthetic Module 2 fixture) | Transparent weighted score; per-skill points sum to the total. | B:`unit/test_decision_engagement_domain.py`, `module4/test_decision_api.py::test_employee_sees_own_skills_and_self_analysis` |
| FR-DECISION-002 | Training recommendations for gaps. | §4.2.3 | S | Implemented | Each course cites the gap it addresses. | B:`unit/test_decision_engagement_domain.py::test_course_suggestions_address_gaps` |
| FR-DECISION-003 | Talent-to-role matching with explanation. | §4.2.3 | M | Implemented | No protected attribute in any input schema or scoring signature; managers limited to their reporting line. | B:`module4/test_decision_api.py::test_no_protected_attribute_in_any_decision_input_schema`, `::test_manager_scope_is_the_reporting_line`, `unit/test_decision_engagement_domain.py::test_inputs_cannot_include_protected_attributes` |
| FR-DECISION-004 | Human review (accept / dismiss with reason) of every recommendation. | §4.2.3 "human oversight" | M | Implemented | No automatic HR action; dismiss needs a note; double review → 409. | B:`module4/test_decision_api.py::test_recommendations_need_human_review` |
| FR-DECISION-005 | Recommendation audit history. | Team | S | Implemented | `recommendation.created/reviewed` audit events; reviewer, time and note stored. | B:`module4/test_decision_api.py::test_recommendations_need_human_review` |
| FR-ENGAGE-001 | Survey creation and distribution. | §4.2.4 | M | Implemented | Draft → open (audience notified) → closed. | B:`module4/test_engagement_api.py::test_opening_a_survey_notifies_the_audience`, `::test_drafts_are_hidden_until_opened` |
| FR-ENGAGE-002 | Survey response, optionally anonymous. | §4.2.4 | M | Implemented | One response per person; anonymous responses have no user link (separate participation table, UUID ids, date only). | B:`module4/test_engagement_api.py::test_one_anonymous_response_per_person_with_no_identity_link` |
| FR-ENGAGE-003 | Feedback inbox (authorized roles). | §4.2.4 | S | Implemented | Written answers without identity, only for surveys ≥ 5 responses, HR only. | B:`module4/test_engagement_api.py::test_feedback_inbox_has_text_but_no_identity` |
| FR-ENGAGE-004 | Recognition between employees. | §4.2.4 | S | Implemented | Not to yourself; recipient notified. | B:`module4/test_engagement_api.py::test_recognition` |
| FR-ENGAGE-005 | Sentiment analysis of free-text feedback (lexicon-based, labelled). | §4.2.4 | S | Implemented | Labelled as an automated estimate; aggregates only. | B:`unit/test_decision_engagement_domain.py::test_sentiment` |
| FR-ENGAGE-006 | Aggregate engagement reporting with minimum group size. | §4.2.4 + QA-PRIV | M | Implemented | Groups < 5 respondents suppressed (no count, no average); managers see only their own department. | B:`module4/test_engagement_api.py::test_small_groups_are_suppressed` |

### 1.3 Modules 1–3 (architecture only)

Each sub-feature in PDF §1.2.1–1.2.5, §2.2.1–2.2.5 and §3.2.1–3.2.5 is represented as an architecture-only requirement `FR-HR-1xx`, `FR-TALENT-2xx`, `FR-ANALYTICS-3xx`. Interfaces and events are in [`../architecture/MODULE_CATALOGUE.md`](../architecture/MODULE_CATALOGUE.md).

| ID | Sub-feature | Source | Status |
|---|---|---|---|
| FR-HR-101 | Employee Information Management (HRIS) | PDF p.1 §1.2.1 | Architecture only (read-only synthetic adapter supports FR-PLAT-006) |
| FR-HR-102 | Organization & Position Management | §1.2.2 | Architecture only (synthetic departments) |
| FR-HR-103 | Time, Attendance & Leave | §1.2.3 | Architecture only (synthetic leave balances) |
| FR-HR-104 | Payroll & Benefits | §1.2.4 | Architecture only (synthetic compensation summary) |
| FR-HR-105 | Employee Self-Service | §1.2.5 | Architecture only |
| FR-TALENT-201 | Recruitment & ATS | p.1 §2.2.1 | Architecture only |
| FR-TALENT-202 | Onboarding & Offboarding | §2.2.2 | Architecture only |
| FR-TALENT-203 | Performance & Goals | p.2 §2.2.3 | Architecture only |
| FR-TALENT-204 | Learning & Development | §2.2.4 | Architecture only (synthetic skills and course catalogue support FR-DECISION-*) |
| FR-TALENT-205 | Career & Succession | §2.2.5 | Architecture only |
| FR-ANALYTICS-301 | HR Analytics Dashboard | §3.2.1 | Architecture only |
| FR-ANALYTICS-302 | Workforce Planning & Forecasting | §3.2.2 | Architecture only |
| FR-ANALYTICS-303 | Retention & Attrition Prediction | §3.2.3 | Architecture only |
| FR-ANALYTICS-304 | Skills & Talent Intelligence | §3.2.4 | Architecture only |
| FR-ANALYTICS-305 | Scenario Analysis & Decision Support | §3.2.5 | Architecture only |

---

## 2. Quality attribute (non-functional) requirements

PDF p.3, *Architecture* bullet 2: "Customers are asking for quality attributes such as security and data privacy as well as high performance and reliability." These four are the **primary architectural drivers**. Scenarios are in [`QUALITY_ATTRIBUTE_SCENARIOS.md`](QUALITY_ATTRIBUTE_SCENARIOS.md).

| ID | Requirement | Source | Pri | Status | Tests / evidence |
|---|---|---|---|---|---|
| QA-SEC-001 | Every `/api/v1` endpoint except sign-in requires a valid session. | PDF p.3 | M | Implemented | B:`security/test_access_control.py::test_all_routes_require_auth` |
| QA-SEC-002 | Resource-level authorization: an employee cannot read another employee's compensation; denial is audited and leaks nothing. | PDF p.3 | M | Implemented | B:`security/test_access_control.py::test_employee_cannot_read_peer_compensation` |
| QA-SEC-003 | Brute-force protection: lockout after 5 failures / 15 min (race-free); per-IP login rate limit (per process; validated client IP). | Team | M | Implemented (limit is per worker process; Redis-backed limiter proposed) | B:`integration/test_auth_api.py::test_lockout_after_failures`, `::test_login_rate_limit`, `reliability/test_lockout_concurrency.py` (PostgreSQL), `unit/test_client_ip.py` |
| QA-SEC-004 | Passwords stored with scrypt (salted, parameterised); timing equalised for unknown users. | Team (Project #1) | M | Implemented | B:`unit/test_passwords.py` |
| QA-SEC-005 | Session tokens: 256-bit random, stored only as SHA-256 hash, HttpOnly + SameSite=Strict cookie. | Team | M | Implemented | B:`unit/test_sessions.py` |
| QA-SEC-006 | CSRF: state-changing requests require the `X-PeopleOS-CSRF` header matching the CSRF cookie (double submit). | Team | M | Implemented | B:`security/test_access_control.py::test_csrf_required_for_mutations` |
| QA-SEC-007 | Security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy) on every response. | Team | S | Implemented | B:`security/test_headers.py` |
| QA-SEC-008 | Error responses never contain stack traces or SQL; they carry a request id. | Team | M | Implemented | B:`security/test_headers.py::test_unhandled_error_is_sanitized` |
| QA-SEC-009 | Audit log is append-only and tamper-evident (hash chain). | Team (Project #1) | M | Implemented | B:`unit/test_audit_chain.py` |
| QA-SEC-010 | AI authorization is deterministic and outside the LLM; retrieved content treated as data. | Team | M | Implemented | B:`module4/test_copilot_api.py::test_prompt_injection_cannot_widen_scope`, `::test_restricted_policy_is_cited_only_to_authorised_roles` |
| QA-PRIV-001 | Data minimisation: responses include only fields the viewer is entitled to. | PDF p.3 | M | Implemented | B:`integration/test_directory_api.py::test_field_level_minimisation` |
| QA-PRIV-002 | Logs never contain passwords, tokens or compensation values. | PDF p.3 | M | Implemented | B:`security/test_logging_privacy.py` |
| QA-PRIV-003 | Anonymous survey results: no identity link; groups < 5 suppressed. | §4.2.4 | M | Implemented (a database administrator can still correlate rows by physical order; residual risk T27) | B:`module4/test_engagement_api.py` |
| QA-PRIV-004 | Only minimum necessary employee data is sent to an external LLM provider. | Team | M | Implemented (adapter off by default; verified with a fake transport) | B:`unit/test_copilot_domain.py::test_llm_adapter_sends_only_authorised_context_and_falls_back` |
| QA-PERF-001 | Non-LLM read endpoints: p95 < 300 ms at 100 concurrent simulated users (proposed target). | PDF p.3 | M | Met in local measurement (see report) | `benchmarks/`, [`../benchmarking/PERFORMANCE_RESULTS.md`](../benchmarking/PERFORMANCE_RESULTS.md) |
| QA-PERF-002 | List endpoints are paginated with a hard maximum page size of 100. | Team | M | Implemented | B:`integration/test_directory_api.py::test_page_size_capped` |
| QA-PERF-003 | LLM latency is measured separately from backend latency. | Team | S | Implemented for the deterministic provider (Copilot is its own benchmark row; latency stored per answer). No real LLM measured. | [`../benchmarking/PERFORMANCE_RESULTS.md`](../benchmarking/PERFORMANCE_RESULTS.md) |
| QA-REL-001 | Readiness fails (503) when the database is unreachable; liveness unaffected. | PDF p.3 | M | Implemented | B:`integration/test_health.py` |
| QA-REL-005 | A request's transaction commits before its response is sent (no success response for uncommitted data). | Team (found in benchmarking) | M | Implemented | B:`reliability/test_commit_before_response.py` |
| QA-REL-002 | Unfinished workflow work is recoverable after worker crash without duplicate side effects (outbox + idempotency). | PDF p.3 | M | Implemented | B:`reliability/test_outbox_relay.py` |
| QA-REL-003 | Concurrent approvals of one step: exactly one succeeds. | PDF p.3 | M | Implemented | B:`reliability/test_workflow_concurrency.py` (PostgreSQL; failed 3/3 with the row lock removed) |
| QA-REL-004 | AI provider failure degrades to a labelled fallback answer, never a 500. | Team | S | Implemented | B:`unit/test_copilot_domain.py::test_llm_adapter_sends_only_authorised_context_and_falls_back`, `::test_llm_adapter_rejects_empty_completion` |
| QA-MOD-001 | Module boundaries enforced automatically (forbidden imports fail the build). | Team | M | Implemented | B:`architecture/test_module_boundaries.py` |
| QA-MOD-002 | Infrastructure adapters replaceable through ports (e.g. Core HR source, AI provider). | Team | S | Implemented (Core HR, leave ledger, skills and LLM ports; adapters wired in `app/container.py`) | B:`architecture/test_module_boundaries.py::test_domain_has_no_framework_imports` |
| QA-TEST-001 | Tests are deterministic: injectable clock, deterministic AI provider, isolated database per test. | Team | M | Implemented | `backend/tests/conftest.py` |
| QA-OBS-001 | Every response carries `X-Request-ID`; logs are structured JSON with the same id. | Team | S | Implemented | B:`integration/test_observability.py` |
| QA-OBS-002 | Basic metrics (request count, error count, latency histogram) exposed to administrators. | Team | C | Implemented | B:`integration/test_observability.py::test_metrics_requires_admin` |
| QA-USE-001 | Keyboard-accessible UI, visible focus, WCAG AA contrast for text, reduced-motion respected. | Team | S | Partial — manual review only | [`../design/DESIGN_SYSTEM.md`](../design/DESIGN_SYSTEM.md) |
