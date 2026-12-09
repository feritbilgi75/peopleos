# Quality Attribute Scenarios and Lightweight Trade-off Analysis

Each scenario has six parts: source, stimulus, environment, artifact, response and response measure. Targets are **proposed**. Measured values appear only in the benchmark and test reports. RC-001 was resolved on 24 Nov 2026 and superseded on 27 Nov 2026. The updated handout (1 Dec 2026) says "Implement the whole HRM." All four modules are implemented. Module 4 scenarios are marked *(implemented)*. Their tests are in `backend/tests/module4` and `backend/tests/reliability`. The file holds 14 scenarios: 4 for security, 4 for privacy, 2 for performance and 4 for reliability. QAS-SEC-4 and QAS-PRIV-4 came with Modules 1 and 3. Table 4 of the report lists the same 14.

## 1. Primary drivers (PDF p.3: security, data privacy, high performance, reliability)

### QAS-SEC-1 — Cross-employee payroll access
| Part | Value |
|---|---|
| Source | Authenticated employee (role `employee`) |
| Stimulus | `GET /api/v1/directory/employees/{peer_id}/compensation` for a colleague |
| Environment | Normal operation |
| Artifact | Directory API → policy layer → Core HR port |
| Response | The request is rejected with 403 and a generic body. The body has no compensation fields. An `access.denied` audit event records the actor, the target and the reason. |
| Measure | The security test suite denies 100 % of such requests. The body has 0 sensitive fields. Each attempt creates exactly 1 audit event. |
| Tactics | Authorize actors, limit access, audit (Bass et al.) |
| Evidence | `backend/tests/security/test_access_control.py` |

### QAS-SEC-2 — Password guessing
| Part | Value |
|---|---|
| Source | External attacker with a valid e-mail address |
| Stimulus | Repeated sign-in attempts with wrong passwords |
| Environment | Normal operation |
| Artifact | Authentication service |
| Response | After 5 failures the account locks for 15 minutes. Failures are counted under a row lock, so parallel attempts cannot skip the count. The per-IP rate limit returns 429. Unknown, wrong-password and locked accounts get the identical 401. |
| Measure | 6th attempt rejected even with the correct password; identical 401 body for unknown user |
| Tactics | Detect intrusion, lock accounts, limit exposure |

### QAS-SEC-3 — Audit tampering
| Part | Value |
|---|---|
| Source | Insider with database write access |
| Stimulus | Edits or deletes an audit row |
| Environment | At rest |
| Artifact | Audit log |
| Response | `GET /api/v1/audit/verify` reports `valid=false` and the first broken event id |
| Measure | Detection of any single-row modification in tests |

### QAS-SEC-4 — Payroll four-eyes approval *(implemented, Module 1)*
| Part | Value |
|---|---|
| Source | A payroll user (HR) who calculated a pay run |
| Stimulus | The same user approves that run (`POST /api/v1/hr/payroll/runs/{id}/approve`) |
| Environment | Normal operation, run in status `calculated` |
| Artifact | Payroll service → payroll domain (`approval_block`) |
| Response | The request is rejected with 403. An `access.denied` audit event with the reason `self_approval` records the actor and the run. The run stays unapproved. A second person, who did not calculate it, can approve it. |
| Measure | 100 % of self-approvals denied; exactly 1 audit event per attempt |
| Tactics | Authorize actors, separation of duties, audit |
| Evidence | `backend/tests/core_hr/test_payroll_api.py::test_calculator_cannot_approve_own_run`, `::test_specialist_has_no_approve_permission` |

### QAS-PRIV-1 — Field-level minimisation
| Part | Value |
|---|---|
| Source | Employee browsing the directory |
| Stimulus | Opens another employee's profile |
| Environment | Normal |
| Artifact | Directory API serializer |
| Response | Only basic fields (name, title, department, work e-mail, manager) returned; birth date, home address, compensation absent |
| Measure | Response schema for peer view contains no restricted keys (test asserts on keys) |

### QAS-PRIV-2 — Anonymous survey re-identification *(implemented)*
- Source: HR administrator.
- Stimulus: views engagement results for a department with 3 respondents.
- Response: the results are suppressed, with an explanation.
- Measure: no count, average or distribution is shown for groups below 5 respondents.
- **Evidence:** `tests/module4/test_engagement_api.py::test_small_groups_are_suppressed`.
- **Evidence for difference attacks:** `tests/module4/test_engagement_privacy.py`. It has 8 tests. They cover subtraction of group totals, two looks at a live survey and a draft read through results. They also cover the audit log and the query count on open.
- Known limits are listed under FR-ENGAGE-007 in `REQUIREMENTS.md`. HR results are live while a survey is open.

### QAS-PRIV-3 — Data sent to an external LLM *(implemented; adapter off by default)*
- Source: an employee asks the Copilot about leave.
- Response: the adapter sends only the question, the asker's own leave facts and the retrieved policy excerpt. It sends no data about other employees, and no address or birth date.
- Measure: the recording fake transport in `tests/unit/test_copilot_domain.py` sees only those parts.
- No real provider was called.

### QAS-PRIV-4 — Small groups in workforce indicators *(implemented, Module 3)*
| Part | Value |
|---|---|
| Source | A manager or HR user |
| Stimulus | Opens the workforce indicators or a breakdown by department, and compares the visible cells with the total |
| Environment | Normal operation; the group limit is `survey_min_group_size` (5) |
| Artifact | People Analytics dashboard → `suppress_cells` |
| Response | A value built from fewer than 5 people is hidden. When one small cell is hidden, the next smallest cell is hidden too, so total minus the visible cells is 0 or at least 5 people. When no partner cell is left, the total is hidden. |
| Measure | In 2,000 random breakdowns, no total minus the visible cells shows 1 to 4 people |
| Tactics | Limit exposure, small-group suppression (the same k as QAS-PRIV-2) |
| Evidence | `backend/tests/analytics/test_dashboard_privacy.py::test_total_is_hidden_when_no_partner_cell_is_left`, `::test_subtraction_never_reveals_fewer_than_k_people`, `::test_cells_below_five_people_are_suppressed` |

### QAS-PERF-1 — Ordinary API latency under load
| Part | Value |
|---|---|
| Source | 100 concurrent simulated users |
| Stimulus | Mixed read workload (`/me`, `/modules`, directory search, employee profile) |
| Environment | Single backend container + PostgreSQL on a developer laptop (documented in benchmark report) |
| Artifact | Backend API |
| Response | Requests served without errors |
| Measure | **Proposed:** p95 < 300 ms, error rate < 1 % |
| Tactics | Bounded queries (pagination cap), indexes on lookup columns, connection pooling, async I/O, no LLM calls on the hot path |

### QAS-PERF-2 — Sign-in cost
- Source: 20 concurrent users sign in.
- Response: sign-in succeeds.
- **Proposed** measure: p95 < 800 ms.
- Trade-off: the scrypt work factor costs about 50–100 ms of CPU per attempt on purpose. Security costs some performance here.

### QAS-REL-1 — Database outage
| Part | Value |
|---|---|
| Source | Infrastructure fault |
| Stimulus | PostgreSQL becomes unreachable |
| Environment | Normal operation |
| Artifact | Backend |
| Response | `/health/ready` returns 503, so the orchestrator stops sending traffic. The API returns a structured 503 `service_unavailable`. `/health/live` stays 200, so the process is not restarted in a loop. |
| Measure | Readiness flips within one probe; no stack trace in responses |

### QAS-REL-2 — Worker crash during workflow processing *(implemented)*
- Source: the worker fails after a transition commits but before the notification is recorded as published.
- Response: the event stays in the outbox. The next pass delivers it, with exponential back-off. The unique (event, recipient) constraint prevents a second notification.
- Measure: exactly one notification per recipient.
- **Evidence:** `tests/reliability/test_outbox_relay.py`. One test simulates a crash with a hook that raises before commit. Another test clears `published_at` after delivery.

### QAS-REL-3 — Concurrent approval *(implemented)*
- Stimulus: four requests approve the same step at the same time.
- Response: the request row is locked (`SELECT … FOR UPDATE`). One request gets 200 and three get 409.
- Measure: leave is booked once.
- **Evidence:** `tests/reliability/test_workflow_concurrency.py` on PostgreSQL. With the lock removed, the test failed 3 of 3 runs, because all four requests returned 200.

### QAS-REL-4 — AI provider unavailable *(implemented without a circuit breaker)*
- Stimulus: the external provider times out (configurable, default 8 s).
- Response: the Copilot returns the deterministic answer with the retrieved excerpts. The answer is labelled "Model unavailable, template answer".
- Measure: the client gets no 5xx error.
- A circuit breaker is not implemented. While the provider is down, every request still waits for the timeout.

## 2. Secondary attributes

| ID | Attribute | Scenario (compressed) | Measure |
|---|---|---|---|
| QAS-MOD-1 | Modifiability | Developer replaces the synthetic Core HR adapter with a real HRIS client. | Only `infrastructure/` and container wiring change; boundary tests stay green. |
| QAS-MOD-2 | Modifiability | HR admin adds an approval step to a request type in the builder. *(implemented)* | No code change or deployment; running requests keep their version (`test_builder_creates_a_versioned_definition_that_executes`). |
| QAS-TEST-1 | Testability | QA runs the backend suite on a laptop without network or paid keys. | Suite passes offline; deterministic AI provider. |
| QAS-AVL-1 | Availability | Backend container restarts. | Sessions survive, because they are stored on the server side in the database. No user data is lost. |
| QAS-SCAL-1 | Scalability | Load doubles. | Stateless API replicas run behind a load balancer. Sessions and rate limits move to Redis (production plan). |
| QAS-OBS-1 | Observability | Support receives an error report with a request id. | The id locates the log line and audit events in < 1 min. |
| QAS-USE-1 | Usability | Employee signs in on a 390 px phone. | All primary actions reachable without horizontal scrolling. |
| QAS-INT-1 | Interoperability | External payroll system consumes employee events. | Versioned REST + event contracts documented (OpenAPI). |

## 3. Lightweight ATAM-inspired evaluation

This is **not** a formal ATAM. We held no stakeholder workshop and no utility-tree vote. We use the ATAM vocabulary to review our own decisions. The utility tree shows an excerpt of the 14 scenarios; the (Importance, Difficulty) ratings are the team's own judgement, not a vote.

### Utility tree (excerpt; each item shows (Importance, Difficulty) as H/M/L)

- Security
  - (H,M) QAS-SEC-1 cross-employee payroll denial
  - (H,L) QAS-SEC-2 password guessing
  - (M,M) QAS-SEC-3 audit tampering
  - (H,L) QAS-SEC-4 payroll four-eyes approval
- Privacy
  - (H,M) QAS-PRIV-1 minimisation
  - (H,H) QAS-PRIV-3 LLM data egress
  - (H,M) QAS-PRIV-4 small groups in workforce indicators
- Performance
  - (H,M) QAS-PERF-1 p95 < 300 ms
- Reliability
  - (H,H) QAS-REL-2 worker crash
  - (H,M) QAS-REL-3 concurrent approval
- Modifiability
  - (M,L) QAS-MOD-1 swap adapters

### Sensitivity points
- **scrypt parameters** — sensitive for QAS-SEC-2 and QAS-PERF-2.
- **Session lookup per request** (one database round trip) — sensitive for QAS-PERF-1 and for revocation in QAS-SEC.
- **Outbox polling interval** — sensitive for notification latency and DB load.

### Trade-off points
| Decision | Helps | Hurts | Resolution |
|---|---|---|---|
| Server-side sessions instead of stateless JWT | Security (instant revocation, no window for token theft) | Performance (one database lookup per request), scalability | Indexed hash lookup. Redis cache in the production plan. |
| Modular monolith instead of microservices | Performance (in-process calls), reliability (no partial network failures), team speed | Independent scaling and deployment of modules | Enforced boundaries keep extraction possible (ADR-001) |
| Hash-chained audit in the request transaction | Integrity, completeness | Write latency, writes queue up on the chain head | Audit writes only on security-relevant events |
| Deterministic, explainable decision support | Fairness, auditability | Predictive power | Human review required anyway (ADR-007) |
| Anonymity threshold (k=5) | Privacy | Small teams get no breakdown | Explained in UI |

### Risks
- R-1: the single database is a single point of failure (prototype). Production plan: managed PostgreSQL with a replica and point-in-time recovery (PITR).
- R-2: in-process rate limiting does not hold across replicas. Production plan: a Redis-backed limiter.
- R-3: the scope question RC-001 could have invalidated the Module 4 plan. *Resolved 24 Nov 2026 and superseded 27 Nov 2026. The updated handout (1 Dec 2026) says "Implement the whole HRM." All four modules are implemented.*
- R-4: the outbox worker is a second process. If it stops, notifications queue up. Nothing is lost, but they are delayed. Production plan: run two workers and alert on outbox age.

### Non-risks
- In-process module calls are enough for the expected load. We expect medium to large companies with about 1–20 k employees. HR traffic is low (few requests per second).
