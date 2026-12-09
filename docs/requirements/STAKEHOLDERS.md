# Stakeholder Analysis — PeopleOS

PDF page 3, *Architecture* bullet 1: "List stakeholders and their expectations & contributions."

Roles marked **(R)** are application roles enforced by the RBAC model (`backend/app/platform/identity/permissions.py`). The others are organisational stakeholders without a login role.

## 1. Stakeholder register

| ID | Stakeholder | Expectations | Contributions | Main concerns | Key quality attributes | Access (summary) | Architectural decisions influenced |
|---|---|---|---|---|---|---|---|
| SH-01 | Employee **(R)** | Find HR answers quickly; submit and track requests; see own data only; trust that feedback is private. | Raises requests, answers surveys, keeps own profile current, gives feedback. | Privacy of personal and payroll data; anonymity of feedback; usability on mobile. | Privacy, usability, availability | Own profile, own requests, own conversations, public policies. | Resource-level authorization (ADR-005), anonymity threshold (QA-PRIV-003), responsive shell (ADR-008). |
| SH-02 | Manager **(R)** | Approve team requests fast; see team status; decision support with explanations. | Approves/rejects, sets team goals, gives recognition. | Approval latency; seeing only direct/indirect reports; fairness of recommendations. | Performance, security | Own data + team (reporting-line scope). | Org-scope checks in policy layer; explainable decision support (ADR-007). |
| SH-03 | HR Specialist **(R)** | Run HR processes efficiently; answer fewer repetitive questions. | Handles cases, maintains policy documents, runs surveys. | Workload; correctness of automated answers; audit evidence. | Modifiability, reliability | All employees' HR records within assigned scope, policy authoring. | Workflow engine with audit trail; policy knowledge base versioning. |
| SH-04 | HR Administrator **(R)** | Configure workflows, roles and templates without developers. | Defines workflow templates, role requirements, survey templates. | Misconfiguration risk; change traceability. | Modifiability, security | Configuration of HR processes; no system infrastructure. | Data-driven workflow definitions (state machine), config audit events. |
| SH-05 | Executive | Reliable workforce indicators for decisions. | Sets strategic objectives, sponsors the product. | Data accuracy; no individual-level exposure in aggregate reports. | Correctness, privacy | Aggregated analytics only (no personal records). | Analytics module reads aggregates only; min-group-size rule. |
| SH-06 | System Administrator **(R)** | Operate, patch and recover the platform. | Deployment, backups, user provisioning. | Easy deployment; observability; secret handling. | Availability, operability | User/role administration, system health; **no** HR content by default (least privilege). | Separation of `system_admin` from HR roles; health/readiness endpoints; Docker Compose (ADR-009). |
| SH-07 | Security Officer | Evidence that controls work; incident investigation. | Security policy, threat-model review, access reviews. | Privilege escalation; data leakage via AI; log tampering. | Security, auditability | Read audit log (via Auditor role). | Hash-chained audit log; deterministic authorization outside the LLM (ADR-011). |
| SH-08 | Auditor **(R)** | Read-only, complete, tamper-evident trail. | Compliance reviews. | Completeness and integrity of logs. | Auditability, integrity | Read-only audit log and chain verification. | Append-only audit with chain verification endpoint. |
| SH-09 | Developers | Clear module boundaries; fast tests; local setup in minutes. | Implementation, code review. | Coupling; drift between docs and code. | Modifiability, testability | Source repository. | Modular monolith with enforced import rules (ADR-001, ADR-003). |
| SH-10 | QA Engineers | Testable requirements with acceptance criteria. | Test design, regression suites, performance tests. | Non-deterministic AI output; flaky concurrency. | Testability | Test environments, seed data. | Deterministic AI provider for tests (ADR-007); seed script; injectable clock. |
| SH-11 | Operations personnel | Predictable runtime; graceful degradation. | Monitoring, on-call. | Unbounded queues; silent failures. | Reliability, observability | Logs, metrics, health. | Request IDs, structured logs, readiness probe, outbox (ADR-006). |
| SH-12 | Candidates & external applicants | Fair, timely recruitment process (Module 2). | Applications, documents. | Data protection of applications. | Privacy | Candidate portal (future). | Module 2 boundary; separate candidate identity realm (future). |
| SH-13 | Customer organisation (buyer) | Security, privacy, performance, reliability (PDF p.3, bullet 2). | Funding, requirements, acceptance. | Vendor lock-in; data residency; total cost. | All four primary drivers | Contract level. | API-first design; provider-independent AI; self-hostable deployment. |
| SH-14 | Course instructor / TA (project evaluators) | Architecture views, rationale, patterns, working demo, tests, benchmark. | Assessment. | Consistency between report and code. | — | Repository, report. | Traceability matrix; documentation sync rule in CLAUDE.md. |

## 2. Stakeholder-to-requirement traceability

Requirement IDs refer to [`REQUIREMENTS.md`](REQUIREMENTS.md).

| Requirement | SH-01 | SH-02 | SH-03 | SH-04 | SH-05 | SH-06 | SH-07 | SH-08 | SH-09 | SH-10 | SH-11 | SH-12 | SH-13 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FR-PLAT-001 Sign in | ● | ● | ● | ● | ● | ● |  | ● |  |  |  |  | ● |
| FR-PLAT-002 Sign out / session expiry | ● | ● | ● | ● |  | ● | ● |  |  |  |  |  |  |
| FR-PLAT-003 Role-aware navigation | ● | ● | ● | ● | ● | ● |  | ● |  |  |  |  |  |
| FR-PLAT-004 Audit log query & verify |  |  |  |  |  |  | ● | ● |  |  |  |  | ● |
| FR-PLAT-005 Module catalogue |  |  |  |  | ● |  |  |  | ● |  |  |  | ● |
| FR-PLAT-006 Directory (synthetic) | ● | ● | ● |  |  |  |  |  |  |  |  |  |  |
| FR-PLAT-007 Health/readiness |  |  |  |  |  | ● |  |  |  |  | ● |  |  |
| FR-AI-001..006 HR Copilot | ● | ● | ● |  |  |  | ● |  |  |  |  |  | ● |
| FR-WORKFLOW-001..013 Workflows | ● | ● | ● | ● |  |  |  | ● |  |  | ● |  | ● |
| FR-DECISION-001..008 Decision support |  | ● | ● |  | ● |  |  |  |  |  |  |  | ● |
| FR-ENGAGE-001..007 Engagement | ● | ● | ● |  | ● |  |  |  |  |  |  |  | ● |
| FR-HRIS-001..009 Employee records (Module 1) | ● | ● | ● | ● |   |   |   |   |   |   |   |   | ● |
| FR-ORG-001..008 Organisation and positions (Module 1) |   | ● | ● | ● | ● |   |   |   |   |   |   |   | ● |
| FR-TIME-001..009 Time, leave and flexible work (Module 1) | ● | ● | ● | ● |   |   |   |   |   |   |   |   | ● |
| FR-PAY-001..009 Payroll and benefits (Module 1) | ● |   | ● | ● |   |   | ● |   |   |   |   |   | ● |
| FR-ESS-001..009 Employee self-service (Module 1) | ● | ● | ● |   |   |   |   |   |   |   |   |   | ● |
| FR-ATS-001..009 Recruiting (Module 2; FR-TALENT-201) |   | ● | ● | ● |   |   | ● |   |   |   |   | ● | ● |
| FR-LIFE-001..009 Onboarding and offboarding (Module 2) | ● | ● | ● | ● |   | ● |   |   |   |   |   |   | ● |
| FR-PERF-001..009 Performance, goals, 360 feedback (Module 2) | ● | ● | ● | ● |   |   |   |   |   |   |   |   | ● |
| FR-LEARN-001..009 Learning and certifications (Module 2) | ● | ● | ● | ● |   |   |   |   |   |   |   |   | ● |
| FR-CAREER-001..009 Careers and succession (Module 2) | ● | ● | ● | ● |   |   |   |   |   |   |   |   | ● |
| FR-DASH-001..009 Workforce indicators (Module 3) |   | ● | ● |   | ● |   |   |   |   |   |   |   | ● |
| FR-FORECAST-001..009 Forecasts and planning (Module 3) |   |   | ● | ● | ● |   |   |   |   |   |   |   | ● |
| FR-ATTR-001..009 Attrition risk (Module 3) |   |   | ● | ● |   |   | ● |   |   |   |   |   | ● |
| FR-SKILL-001..009 Skills intelligence (Module 3) |   | ● | ● | ● | ● |   |   |   |   |   |   |   | ● |
| FR-SCEN-001..009 Scenarios (Module 3) |   |   | ● | ● | ● |   |   |   |   |   |   |   | ● |
| QA-SEC-* | ● | ● | ● | ● |  | ● | ● | ● |  |  |  |  | ● |
| QA-PRIV-* | ● |  | ● |  | ● |  | ● |  |  |  |  |  | ● |
| QA-PERF-* | ● | ● |  |  |  | ● |  |  |  | ● | ● |  | ● |
| QA-REL-* | ● | ● | ● |  |  | ● |  |  |  | ● | ● |  | ● |
| QA-MOD-* |  |  |  | ● |  |  |  |  | ● | ● |  |  |  |
| QA-TEST-* |  |  |  |  |  |  |  |  | ● | ● |  |  |  |
| QA-OBS-* |  |  |  |  |  | ● | ● |  |  |  | ● |  |  |

The parent rows (FR-HR-101 to FR-HR-105, FR-TALENT-201 to FR-TALENT-205, FR-ANALYTICS-301 to FR-ANALYTICS-305, FR-DECISION-007 and FR-DECISION-008 as part of the decision row) are covered by the family rows. SH-12 (candidates) has no login role, so the mark in the recruiting row means "affected by", not "uses". The marks for Modules 1 to 3 are the team's reading of who cares about a family. They were added on 10 Dec 2026 and are not the result of a stakeholder workshop.

## 3. Work assignment

The team members are named on the report cover (`docs/report/main.tex`): Mert Okhan İbrahimağaoğlu, Hüseyin Deniz Kurtulan, Burakhan Kaldırım and Ferit Bilgi. The team plays the roles of developers and QA engineers in the register (SH-09, SH-10). The cover also shows a student number for each member. This repository cannot prove those numbers, and it holds no e-mail address of any member: the team must confirm the numbers, and add the e-mail addresses, before submission (see `docs/submission/EMAIL_TEMPLATE.md`).

Which member owns and reviews which of the 12 architectural units is in [`../architecture/ALLOCATION_VIEWS.md`](../architecture/ALLOCATION_VIEWS.md#3-work-assignment-style). That table is a plan drawn at random with `docs/report/assign_work.py`. It is not a record of who wrote what.
