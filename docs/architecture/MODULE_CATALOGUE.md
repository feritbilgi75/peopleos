# Module Catalogue — interfaces, events, data ownership

Every module owns its tables. Table names use the module's prefix. A module exposes two things:

- A versioned REST API under `/api/v1/<module>/…` for clients.
- An in-process port (Python Protocol plus DTOs, which are data transfer objects) for other modules.

Other modules may write across a boundary only through the owning module's port, or by reacting to its events.

Status codes: I = implemented, A = architecture only. Since 28 Nov 2026 all four modules are implemented. The prototype data is fictional and comes from the seed.

In the tables below, "outbox events" go through the transactional outbox. "Audit events" are written to the audit log. Module 1 and Module 3 publish no outbox events. Module 2 and Module 4 do.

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

## Module 1 — Core HR & Workforce Administration (PDF §1) — implemented

Code: `backend/app/modules/core_hr` (one folder per slice). 76 REST operations under `/api/v1/hr`, plus the 5 directory operations under `/api/v1/directory` (counted from `backend/openapi.json` on 2026-12-10). Requirement rows: FR-HRIS-*, FR-ORG-*, FR-TIME-*, FR-PAY-*, FR-ESS-* ([`REQUIREMENTS.md`](../requirements/REQUIREMENTS.md) §1.3).

| Sub-module | Responsibilities | Interfaces (provided) | Events | Data | Security boundary | Status |
|---|---|---|---|---|---|---|
| HRIS | Hire, edit with job history, contracts, qualifications, documents, termination | REST `/hr/employees/…`, `/directory/employees`. Ports `CoreHRDirectory` (`search`, `get`, `reports_of`, `compensation`, `leave_balances`, `departments`), `EmployeeLifecycle` (`hire`, `terminate`), `QualificationDirectory`, `WorkforceFacts`, `EmploymentHistory`. Write port `JobMoves` (`apply`): Module 2 career applies an internal move to the employee record and the job history through the HRIS rules. | Audit: `hr.employee.hired`, `hr.employee.updated`, `hr.employee.terminated`, `hr.contract.created`, `hr.document.*`. No outbox events. | `hr_employee`, `hr_contract`, `hr_job_history`, `hr_qualification`, `hr_document`, `hr_department`, `hr_compensation` | Self, reporting line or HR. Contracts and documents are self or HR only. HR cannot edit their own record. | I |
| Organisation & positions | Department tree, positions with budgeted FTE, reporting lines, headcount | REST `/hr/org/…`. Port `OrgDirectory` (`department_tree`, `positions`, `manager_chain`, `headcount`). `CoreHRDirectory.reports_of` follows the reporting line, so Module 4 approval routing follows changes at once. | Audit: `hr.department.created`, `hr.department.updated`, `hr.position.created`, `hr.position.updated`, `hr.position.assigned`, `hr.reporting_line.changed` | `hr_department` (with `parent_id`), `hr_position` | Org tree for every employee. Positions for managers and HR. Writes for the HR administrator. | I |
| Time, attendance & leave | Clock and manual time, timesheets, overtime, absences, leave ledger, flexible work (request, decide, end). The Leave screen starts a leave request through the Module 4 endpoint `POST /workflows/requests`; Module 1 has no endpoint of its own that creates one (FR-TIME-009). | REST `/hr/time/…`. Write port `LeaveLedger.book` (used by Module 4 for approved leave). Read ports `TimeFacts`, `AbsenceRecords` | Audit: `hr.absence.recorded`, `hr.leave.adjusted`, `hr.leave.entitlement_run`, `hr.timesheet.*`, `hr.flex.*`. No outbox events. | `hr_time_entry`, `hr_timesheet`, `hr_absence`, `hr_leave_entry` (append-only), `hr_leave_balance`, `hr_flex_arrangement` | Self, line manager, HR. Absence kind is hidden from managers. | I |
| Payroll & benefits | Pay changes, bonuses, deductions, benefits, monthly runs with four eyes, payslips, statutory report. A run pays overtime, a part month and unpaid days from approved timesheets and `unpaid` absences of Module 1 (FR-PAY-009, fictional rates). | REST `/hr/payroll/…`. Ports `PayrollTotals`, `PayrollAggregates` | Audit: `hr.pay.changed`, `hr.payroll.calculated`, `hr.payroll.approved`, `hr.payroll.report_exported`, `hr.bank_change.*`, `data.sensitive_read`. No outbox events. | `hr_pay_change`, `hr_bonus`, `hr_deduction`, `hr_benefit_plan`, `hr_benefit_enrollment`, `hr_bank_account`, `hr_bank_change`, `hr_payroll_run`, `hr_payslip`, `hr_payslip_line` | Owner and HR only. Every non-self read is audited. The full IBAN never leaves the server. | I |
| Employee self-service | Own file, own time, own payslips, own documents, bank change request, request to change name or work e-mail (HR approves; the HR record changes, the sign-in account does not), team view for managers. The web app is installable (manifest, no service worker). | REST `/hr/me/…`, `/hr/me/profile-changes`, `/hr/profile-changes`. Uses the services of the slices above. | Audit: `hr.personal.updated`, `hr.profile_change.requested`, `hr.profile_change.approved`, `hr.profile_change.rejected` (change id and field names only), plus the events of the slices above | `hr_profile_change` (and the tables above) | The routes take no employee id. They work on the signed-in person. | I |

## Module 2 — Talent Acquisition & Development (PDF §2) — implemented

Code: `backend/app/modules/talent` (one folder per slice). 116 REST operations under `/api/v1/talent` (counted from `backend/openapi.json` on 2026-12-10). Requirement rows: FR-ATS-*, FR-LIFE-*, FR-PERF-*, FR-LEARN-*, FR-CAREER-*. Module 2 calls Module 1 only through ports (`CoreHRDirectory`, `OrgDirectory`, `EmployeeLifecycle`, `WorkforceFacts`, `JobMoves`).

| Sub-module | Responsibilities | Interfaces | Outbox events | Data | Status |
|---|---|---|---|---|---|
| Recruitment & ATS | Requisitions, candidates, CV screening with explanation, interviews and panel feedback, pipeline, hire decision, erasure of candidate data by HR | REST `/talent/recruiting/…`. Ports `RecruitingFacts`, `RecruitingPipeline`, `RecruitmentShortlist` (read-only, no candidate identity; read by Module 4 decision support). In-process hook `HireListener` (a hire starts onboarding). Audit: `candidate.erased` (counts only). | `candidate.hired`, `requisition.approval_requested`, `requisition.approved`, `requisition.rejected`, `interview.scheduled` | `ta_requisition` (and skill and keyword tables), `ta_candidate`, `ta_application`, `ta_application_event`, `ta_screening_result`, `ta_interview`, `ta_interview_panelist`, `ta_interview_feedback`, `ta_hire_decision` | I |
| Onboarding & offboarding | Checklist templates with versions, cases, tasks, document status, access grants, HR approval | REST `/talent/lifecycle/…`. Calls `EmployeeLifecycle.hire` and `terminate` in Module 1 in one transaction. | `lifecycle.onboarding_opened`, `lifecycle.case_submitted`, `lifecycle.case_decided`, `lifecycle.tasks_assigned`, `lifecycle.task_overdue`, `onboarding.completed`, `offboarding.completed` | `ta_checklist_template`, `ta_checklist_template_item`, `ta_access_system`, `ta_lifecycle_case`, `ta_lifecycle_task`, `ta_lifecycle_document`, `ta_access_grant` | I |
| Performance & goals | Review cycles, goal tree (objectives, key results, KPIs), reviews, calibration, anonymous 360 feedback, notes | REST `/talent/performance/…`. Ports `PerformanceFacts`, `PerformanceRecords` (only released ratings leave Module 2). | `review.completed` and notices for phase changes | `ta_review_cycle`, `ta_goal`, `ta_goal_checkin`, `ta_review`, `ta_feedback_request`, `ta_feedback_response`, `ta_feedback_note` | I |
| Learning & development | Course catalogue, programs, enrolments, skill assessments, certifications with expiry | REST `/talent/learning/…`. Ports `SkillsDirectory` (frozen shape, read by Modules 3 and 4), `LearningFacts` | `skill.level_changed`, `certification.earned`, `certification.expiring`, `enrolment.created` | `ta_skill`, `ta_employee_skill`, `ta_course`, `ta_training_program`, `ta_program_course`, `ta_enrolment`, `ta_competency_assessment`, `ta_certification_type`, `ta_employee_certification`, `ta_certification_reminder` | I |
| Career & succession | Career paths, targets, internal openings, potential suggestions and nominations, succession plans, applying an internal hire to the employee record (HR) | REST `/talent/career/…`. Port `CareerFacts`. Calls the Module 1 port `JobMoves` once per hire. Audit: `internal.move_applied`. | `employee.moved`, `employee.promoted`, `internal.stage_changed`, `internal.applicant_at_interview`, `potential.decided` | `ta_career_path`, `ta_career_step`, `ta_career_step_skill`, `ta_career_target`, `ta_critical_position`, `ta_potential_nomination`, `ta_succession_plan`, `ta_successor`, `ta_internal_application`, `ta_internal_notice`, `ta_internal_move` (ledger: each hire applies once) | I |

Three scheduled jobs in `backend/app/worker.py` serve Module 2: `certification_expiry` (daily), `lifecycle_overdue` (daily) and `career_sync` (hourly). The first two send reminders once. The third turns internal hires into `employee.moved` and `employee.promoted` events.

## Module 3 — People Analytics & Workforce Intelligence (PDF §3) — implemented

Code: `backend/app/modules/analytics`. 28 REST operations under `/api/v1/analytics` (counted from `backend/openapi.json` on 2026-12-10). Requirement rows: FR-DASH-*, FR-FORECAST-*, FR-ATTR-*, FR-SKILL-*, FR-SCEN-*.

Module 3 only reads from other modules. It reads through their ports, in bulk, at request time (ADR-012). It never queries their tables. Event projections stay a design option. Module 3 publishes no outbox events and writes audit events only. Groups below the minimum size (k = 5) are suppressed, and a second cell is hidden when subtraction could recover a hidden one.

| Sub-module | Responsibilities | Ports it reads | Data | Status |
|---|---|---|---|---|
| HR analytics dashboard | 12 indicators with trend, breakdown, suppression and cost permission. Month-end snapshots. | `CoreHRDirectory`, `EmploymentHistory`, `AbsenceRecords`, `PayrollAggregates`, `PerformanceFacts`, `PerformanceRecords`, `RecruitingPipeline` | `pa_metric_snapshot` | I |
| Workforce planning | Headcount, FTE and labour cost forecasts with two methods, staffing gap, capacity | `CoreHRDirectory`, `EmploymentHistory`, `AbsenceRecords`, `PayrollAggregates` (and frozen months from `pa_metric_snapshot`) | `pa_forecast_run` | I |
| Attrition prediction | Logistic regression in pure Python on synthetic data. Human review. No protected attributes. The model detail shows a group check by department and tenure band (`attrition/fairness.py`), as a prompt for a human. | `CoreHRDirectory`, `EmploymentHistory`, `AbsenceRecords`, `PayrollAggregates`, `PerformanceFacts` | `pa_model_run`, `pa_risk_score`, `pa_risk_review` | I |
| Skills intelligence | Skill supply and gaps against targets, role coverage, best roles per employee | `CoreHRDirectory`, `SkillsDirectory` (Module 2), `RoleMatcher` (Module 4) | `pa_skill_target` (supply is computed live) | I |
| Scenario analysis | 12-month what-if for hiring, restructuring and pay raises, saved and compared | the same ports as planning | `pa_scenario` | I |

## Module 4 — AI-Powered HR Experience & Process Automation (PDF §4) — implemented

Detailed design and plan: [MODULE4_IMPLEMENTATION_PLAN.md](MODULE4_IMPLEMENTATION_PLAN.md). 48 REST operations (workflows 15, decision 16, engagement 9, policies 4, copilot 3, experience 1), counted from `backend/openapi.json` on 2026-12-10.

| Sub-module | Responsibilities | Uses | Events | Data | Status |
|---|---|---|---|---|---|
| HR Copilot | NL questions on policy, leave, payroll, benefits; cited answers | `CoreHRDirectory` (authorized, minimised), policy KB, `LLMProvider` port | `copilot.answered` (metadata only) | `xp_conversation`, `xp_message`, `xp_policy_document`, `xp_policy_chunk` | I |
| Workflow engine | Definitions, instances, approval steps, state machine, retries. Steps can go to a department queue (FR-WORKFLOW-013). Attached .txt and .csv files get a rule-based reading, "suggested, not verified" until an approver confirms (FR-WORKFLOW-012). | Identity (assignee roles), Notification via outbox, `CoreHRDirectory` (department queues) | `workflow.submitted/approved/rejected/completed` | `xp_workflow_definition`, `xp_workflow_step`, `xp_workflow_instance`, `xp_workflow_task`, `xp_workflow_history`, `xp_workflow_document` | I |
| Decision support | Skill gaps, training and role-match recommendations with explanation and human review. Also a hiring shortlist for an open requisition (FR-DECISION-007) and team allocation proposals (FR-DECISION-008), both rule-based, both reviewed by a second person. | `SkillsDirectory` (Module 2, real since 28 Nov 2026), `RecruitmentShortlist` (Module 2), `StaffingSignals` (a port owned by Module 4; its adapter sits in Module 3 and returns counts per team and skill, small groups left out) | `recommendation.reviewed` | `xp_role_requirement`, `xp_recommendation`, `xp_staffing_recommendation` | I (reads skills from Module 2. Module 3 reads role matching back through the `RoleMatcher` port.) |
| Engagement | Surveys, anonymous feedback, recognition, sentiment aggregates | Identity (eligibility only) | `survey.opened` | `xp_survey`, `xp_survey_question`, `xp_survey_participation`, `xp_survey_response` (no user id when anonymous), `xp_survey_answer`, `xp_recognition` | I |

## Ports between modules (implemented)

The wiring is in `backend/app/container.py` (`Ports`). There are 22 cross-module ports: the 19 of 28 Nov 2026 plus `JobMoves`, `RecruitmentShortlist` and `StaffingSignals` (the `Ports` class also holds the in-module hook `HireListener`, which is not counted). Each port has one SQL adapter in the owning slice, except `StaffingSignals`: Module 4 owns the contract and Module 3 supplies the adapter (dependency inversion, ADR-012). The table is the result of a code search on 28 Nov 2026 for imports of each port outside its own `ports.py` and adapters, extended on 2026-12-10 for the three new ports. It is best-effort.

| Owner | Port (methods) | Read by |
|---|---|---|
| Module 1 | `CoreHRDirectory` (`search`, `get`, `reports_of`, `compensation`, `leave_balances`, `departments`) | Modules 2, 3, 4 |
| Module 1 | `LeaveLedger` (`book`; the only write port into Module 1 data) | Module 4 |
| Module 1 | `OrgDirectory` (`department_tree`, `positions`, `manager_chain`, `headcount`) | Module 2 |
| Module 1 | `EmployeeLifecycle` (`hire`, `terminate`; write) | Module 2 |
| Module 1 | `JobMoves` (`apply`; write; added 2026-12-10) | Module 2 (career) |
| Module 1 | `WorkforceFacts` (`employees_as_of`, `job_events`) | Module 2 |
| Module 1 | `EmploymentHistory` (`spells`), `AbsenceRecords` (`monthly_absence`), `PayrollAggregates` (`monthly_cost`, `pay_features`) | Module 3 |
| Module 1 | `QualificationDirectory`, `TimeFacts`, `PayrollTotals` | declared and wired, no consumer found yet |
| Module 2 | `SkillsDirectory` (`skills`, `profile`, `profiles`, `courses`; frozen by a test) | Modules 3 and 4 |
| Module 2 | `PerformanceFacts` (`released_cycles`, `ratings`, `latest_rating`) | Modules 2 and 3 |
| Module 2 | `RecruitingPipeline` (`requisitions`), `PerformanceRecords` (`goal_outcomes`) | Module 3 |
| Module 2 | `LearningFacts` (`enrolments`, `certifications`, `skill_supply`) | Module 2 |
| Module 2 | `RecruitingFacts`, `CareerFacts` (`movements`, `succession_coverage`) | declared and wired, no consumer found yet |
| Module 2 | `RecruitmentShortlist` (`open_requisitions`, `open_requisition`, `screened_applications`; added 2026-12-10) | Module 4 (decision support) |
| Module 4 | `RoleMatcher` (`roles`, `scores`) | Module 3 |
| Module 4 | `StaffingSignals` (`skill_picture`; added 2026-12-10; the adapter is in `analytics/skills/adapters.py`) | Module 4 (decision support) |

Allowed directions, enforced by `test_business_modules_follow_the_dependency_matrix`: Module 2 uses Module 1. Module 4 uses Modules 1 and 2. Module 3 uses Modules 1, 2 and 4. Module 4 reads Module 3's skill picture through `StaffingSignals` without importing it: the port belongs to Module 4 and the container wires Module 3's adapter, so the import direction stays `analytics` → `experience`. Module 1 uses no business module.
