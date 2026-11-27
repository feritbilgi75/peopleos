# Module Catalogue — interfaces, events, data ownership

Every module owns its tables. Table names use the module's prefix. A module exposes two things:

- A versioned REST API under `/api/v1/<module>/…` for clients.
- An in-process port (Python Protocol plus DTOs, which are data transfer objects) for other modules.

Other modules may write across a boundary only through the owning module's port, or by reacting to its events.

Status codes: I = implemented, S = synthetic read-only adapter, P = proposed (RC-001), A = architecture only.

## Shared platform

| Unit | Responsibility | Public interface | Data owned | Status |
|---|---|---|---|---|
| Kernel `app.core` | Config, DB session/transactions, clock, exceptions, JSON logging, metrics, rate limiting, middleware | Python modules | — | I |
| Identity & Access | Accounts, password verification, sessions, roles → permissions, lockout | `Principal`, `Permission`, `require()`, `current_principal`, `csrf_protect`; REST `/auth/login`, `/auth/logout`, `/me` | `identity_user`, `identity_session` | I |
| Audit | Append-only hash-chained security log, query, verification | `AuditService.record()`; REST `/audit/events`, `/audit/verify` | `audit_event`, `audit_chain_head` | I |
| Catalogue | Product module map with honest status | REST `/modules` | — (static) | I |
| Notification | Deliver in-app/e-mail notifications, preferences, retry | Port `NotificationSender`; subscribes to `*.notification_requested` | `notify_*` | A |
| Events | Outbox table + relay + bus | `EventPublisher.publish(event)` inside caller's transaction | `ntf_outbox_event`, `ntf_notification` | I (outbox + relay + in-app inbox; no broker) |
| Integration gateway | Payroll export, IdP (SAML/OIDC), e-mail, webhooks | Adapters per external system | `integration_*` | A |

## Module 1 — Core HR & Workforce Administration (PDF §1)

| Sub-module | Responsibilities | Interfaces (provided) | Events published | Data | Security boundary | Status |
|---|---|---|---|---|---|---|
| HRIS | Profiles, contracts, job history, qualifications, documents | `CoreHRDirectory.get/search`; REST `/directory/employees` | `employee.hired`, `employee.updated`, `employee.terminated` | `hr_employee`, `hr_contract`, `hr_document` | Field-level views (basic/full) by relationship | S (read-only) |
| Organisation & positions | Departments, positions, reporting lines, headcount | `reports_of(manager)`, `departments()` | `org.reporting_line_changed` | `hr_department`, `hr_position` | Org data readable by all employees | S (read-only) |
| Time, attendance & leave | Hours, absences, overtime, balances, flexible work | `leave_balances(emp, year)`; future `book_leave()` | `leave.balance_changed` | `hr_leave_balance`, `hr_attendance` | Self / team / HR | S (balances only) |
| Payroll & benefits | Salaries, bonuses, deductions, benefits, statutory reports | `compensation(emp)`; batch payroll export | `payroll.run_completed` | `hr_compensation`, `hr_payroll_run` | Self + HR only; every non-self read audited | S (compensation summary) |
| Employee self-service | Web/mobile access to the above | Uses the ports above | — | — | Same as owning sub-module | A |

## Module 2 — Talent Acquisition & Development (PDF §2)

| Sub-module | Responsibilities | Interfaces | Events | Data | Status |
|---|---|---|---|---|---|
| Recruitment & ATS | Requisitions, candidates, screening, interviews, pipeline, hire decision | `TalentPort.open_requisition()`, REST `/talent/requisitions` | `candidate.hired` (→ Core HR creates employee) | `ta_requisition`, `ta_candidate` (separate candidate identity realm) | A |
| Onboarding & offboarding | Checklists, documents, access provisioning | consumes `candidate.hired`, `employee.terminated`; starts Module 4 workflows | `onboarding.completed` | `ta_onboarding_plan` | A |
| Performance & goals | KPIs, OKRs, appraisals, 360° feedback | REST `/talent/reviews` | `review.completed` | `ta_goal`, `ta_review` | A |
| Learning & development | Courses, competencies, certifications | `SkillsPort.employee_skills(emp)` (used by Module 4 decision support) | `certification.earned` | `ta_course`, `ta_skill`, `ta_employee_skill` | A |
| Career & succession | Career paths, high-potential pools, successors | REST `/talent/succession` | — | `ta_succession_plan` | A |

## Module 3 — People Analytics & Workforce Intelligence (PDF §3)

Module 3 only reads from other modules. The prototype reads through the other modules' ports; event projections stay the target design (ADR-012). It never queries other modules' tables. Aggregates below a minimum group size (k = 5) are suppressed.

| Sub-module | Responsibilities | Inputs | Data | Status |
|---|---|---|---|---|
| HR analytics dashboard | Headcount, turnover, absenteeism, recruiting, labour cost | `employee.*`, `leave.*`, `payroll.*`, `candidate.*` events | `pa_fact_*` (star schema) | A |
| Workforce planning | Staffing and cost forecasts | read models + plans | `pa_forecast` | A |
| Attrition prediction | Interpretable risk model, human-reviewed | read models; **no protected attributes** | `pa_model_run` | A |
| Skills intelligence | Org-level skill gaps and matching | Module 2 skills port; Module 4 `RoleMatcher` port | `pa_skill_target` (supply is computed live) | A |
| Scenario analysis | What-if simulations | read models | `pa_scenario` | A |

## Module 4 — AI-Powered HR Experience & Process Automation (PDF §4) — implemented (RC-001 confirmed)

Detailed design and plan: [MODULE4_IMPLEMENTATION_PLAN.md](MODULE4_IMPLEMENTATION_PLAN.md).

| Sub-module | Responsibilities | Uses | Events | Data | Status |
|---|---|---|---|---|---|
| HR Copilot | NL questions on policy, leave, payroll, benefits; cited answers | `CoreHRDirectory` (authorized, minimised), policy KB, `LLMProvider` port | `copilot.answered` (metadata only) | `xp_conversation`, `xp_message`, `xp_policy_document`, `xp_policy_chunk` | I |
| Workflow engine | Definitions, instances, approval steps, state machine, retries | Identity (assignee roles), Notification via outbox | `workflow.submitted/approved/rejected/completed` | `xp_workflow_definition`, `xp_workflow_step`, `xp_workflow_instance`, `xp_workflow_task`, `xp_workflow_history` | I |
| Decision support | Skill gaps, training and role-match recommendations with explanation and human review | `SkillsPort` (Module 2; synthetic until built) | `recommendation.reviewed` | `xp_role_requirement`, `xp_recommendation` | I (skills from synthetic `ta_` fixture) |
| Engagement | Surveys, anonymous feedback, recognition, sentiment aggregates | Identity (eligibility only) | `survey.opened` | `xp_survey`, `xp_survey_question`, `xp_survey_participation`, `xp_survey_response` (no user id when anonymous), `xp_survey_answer`, `xp_recognition` | I |
