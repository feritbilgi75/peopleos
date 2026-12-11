# Permission Matrix

The source of truth in code is `backend/app/platform/identity/permissions.py` (`ROLE_PERMISSIONS`). Resource rules are in `backend/app/modules/core_hr/policy.py` and in the policy or domain files of each module and slice (tables below). Tests: `tests/unit/test_policy.py` (every combination of role and relationship) and `tests/integration/test_authorization_api.py`.

## Role → permission (implemented)

| Permission | Employee | Manager | HR specialist | HR admin | System admin | Auditor |
|---|---|---|---|---|---|---|
| `directory:read` | ✔ | ✔ | ✔ | ✔ | — | — |
| `employee:read:team` | — | ✔ | — | — | — | — |
| `employee:read:all` | — | — | ✔ | ✔ | — | — |
| `compensation:read:all` | — | — | ✔ | ✔ | — | — |
| `audit:read` | — | — | — | — | — | ✔ |
| `system:metrics:read` | — | — | — | — | ✔ | — |

System administrators and auditors deliberately have no access to HR data. This follows least privilege and separation of duties.

## Resource-level rules (implemented)

| Resource | Self | Direct/indirect report (manager) | Other employee | HR roles |
|---|---|---|---|---|
| Directory list row | basic | basic | basic | basic |
| Profile | full | full | basic | full |
| Leave balances | ✔ | ✔ | ✘ 403 + audit | ✔ |
| Compensation | ✔ | ✘ 403 + audit | ✘ 403 + audit | ✔ (audited as `data.sensitive_read`) |

## Module 4 permissions (implemented in `backend/app/platform/identity/permissions.py`)

| Permission | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used for |
|---|---|---|---|---|---|---|---|
| `experience:use` | ✔ | ✔ | ✔ | ✔ | — | — | Ask HR, own requests, policies, surveys, recognition, own skills |
| `workflow:approve` | — | ✔ | ✔ | ✔ | — | — | Inbox and decisions, **only on steps assigned to you and never on your own request** |
| `workflow:read:all` | — | — | ✔ | ✔ | — | — | All requests list; cancel any open request |
| `workflow:admin` | — | — | — | ✔ | — | — | Request-type builder |
| `policy:manage` | — | — | ✔ | ✔ | — | — | Publish policy versions |
| `talent:recommend` | — | ✔ (reporting line) | ✔ | ✔ | — | — | Analysis, matching, propose and review recommendations. **You cannot review a recommendation you created.** |
| `talent:configure` | — | — | — | ✔ | — | — | Role profiles |
| `engagement:report` | — | ✔ (own department, k ≥ 5, only after the survey closes) | ✔ | ✔ | — | — | Survey results |
| `engagement:manage` | — | — | ✔ | ✔ | — | — | Create/open/close surveys, feedback inbox |

Resource rules apply on top of the role permission. They live in the owning module's policy. Denials are audited as `access.denied`:

| Resource | Rule | Code |
|---|---|---|
| Request detail | requester, any assignee (current or past), the requester's manager chain, or HR | `workflows/policy.py: can_view` |
| Approval step | permission + assignee (employee id or role group) + not the requester. A step goes to the line manager only if that manager has an active account and `workflow:approve`. Otherwise it goes to the People team. If nobody except the requester can act, submit returns 409 `no_approver`. | `workflows/policy.py: can_act`, `workflows/service.py: _assign` |
| Copilot facts | always the session's own employee; questions about others refused | `copilot/service.py`, `copilot/intents.py` |
| Copilot benefit facts | the port `BenefitsDirectory` gets the employee id of the signed-in session only, never an id from the question; questions about another person's benefits (English and Turkish) are refused and audited | `copilot/service.py: _benefit_facts`, `core_hr/payroll/adapters.py: SqlBenefitsDirectory`, `copilot/intents.py` |
| Policy document | role must be in the document's visibility level (`all`, `managers`, `hr`) | `copilot/knowledge.py` |
| Conversation | owner only (others get 404) | `copilot/service.py: messages` |
| Skill analysis / recommendation | self (own analysis only), reporting line (manager), anyone (HR) | `decision/service.py: _in_scope` |
| Recommendation review | in scope (see above) **and** the reviewer is not the person who created the recommendation. A creator's attempt gets 403 and an `access.denied` event with reason `self_review`. This holds for managers and for HR. Tests: `test_proposer_cannot_review_their_own_recommendation`, `test_hr_proposer_cannot_review_own_recommendation_either`. | `decision/service.py: review` |
| Survey results | Groups below k = 5 are pooled in "Other departments", and the smallest visible department joins the pool if it is still below 5. Without `engagement:manage`, you see only your own department, only after the survey closes. A draft survey returns 404 for you. Known limit: HR sees live results while the survey is open. | `engagement/service.py: results` |

## Module 1–3 permissions (implemented)

These 37 permissions are in `ROLE_PERMISSIONS`. Every one is checked by at least one route or service in the code. The test `tests/architecture/test_permission_matrix_doc.py` compares each row below with the code, role by role. System admins and auditors get none of them.

The tables show the role permission. A resource rule applies on top of it, and the owning slice enforces it (second set of tables below). A hidden screen never replaces these checks.

### Module 1 — Core HR (14)

| Permission | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used for |
|---|---|---|---|---|---|---|---|
| `employee:write` | — | — | ✔ | ✔ | — | — | Hire, edit, contracts, qualifications |
| `employee:terminate` | — | — | — | ✔ | — | — | Terminate employment |
| `document:manage` | — | — | ✔ | ✔ | — | — | Upload or delete in any employee file |
| `org:read` | — | ✔ | ✔ | ✔ | — | — | Positions list |
| `org:manage` | — | — | — | ✔ | — | — | Departments, positions, reporting lines |
| `headcount:read` | — | ✔ (departments they head) | ✔ | ✔ | — | — | Headcount |
| `time:record` | ✔ | ✔ | ✔ | ✔ | — | — | Own time, timesheet, flex request |
| `time:approve` | — | ✔ (reports) | ✔ | ✔ | — | — | Timesheet and flex decisions, team week |
| `time:manage` | — | — | ✔ | ✔ | — | — | Absences, leave adjustments, entitlement run |
| `payroll:read` | — | — | ✔ | ✔ | — | — | Runs, payslips, plans |
| `payroll:manage` | — | — | ✔ | ✔ | — | — | Pay changes, bonuses, deductions, benefits, runs, bank changes |
| `payroll:approve` | — | — | — | ✔ | — | — | Approve a run (four eyes) |
| `payroll:report` | — | — | — | ✔ | — | — | Statutory summary |
| `ess:use` | ✔ | ✔ | ✔ | ✔ | — | — | Self-service pages under `/hr/me` |

### Module 2 — Talent (17)

| Permission | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used for |
|---|---|---|---|---|---|---|---|
| `recruit:read` | — | ✔ | ✔ | ✔ | — | — | Requisitions, applications, pipeline, CV files of applications in scope (scoped) |
| `recruit:requisition:create` | — | ✔ | ✔ | ✔ | — | — | Raise and edit own requisitions |
| `recruit:manage` | — | — | ✔ | ✔ | — | — | Approve requisitions, candidates, stages, interviews |
| `recruit:interview` | ✔ | ✔ | ✔ | ✔ | — | — | Own panels and feedback |
| `recruit:decide` | — | ✔ | — | ✔ | — | — | Hire or reject (hiring manager or HR admin) |
| `lifecycle:read` | ✔ | ✔ | ✔ | ✔ | — | — | Joiner and leaver cases (own, team, all) |
| `lifecycle:task` | ✔ | ✔ | ✔ | ✔ | — | — | My tasks and their status; files on a task or document in scope |
| `lifecycle:manage` | — | — | ✔ | ✔ | — | — | Templates, cases, documents, single HR approval step, sending a failed access request again |
| `performance:use` | ✔ | ✔ | ✔ | ✔ | — | — | Own goals, self review, 360, notes |
| `performance:review:team` | — | ✔ | — | — | — | — | Manager reviews for reports |
| `performance:manage` | — | — | ✔ | ✔ | — | — | Cycles, company goals, release |
| `learning:use` | ✔ | ✔ | ✔ | ✔ | — | — | Catalogue, own learning, own skills |
| `learning:team` | — | ✔ | ✔ | ✔ | — | — | Enrol, assess and complete for others (scoped) |
| `learning:manage` | — | — | ✔ | ✔ | — | — | Catalogue, programs, certifications |
| `career:use` | ✔ | ✔ | ✔ | ✔ | — | — | Paths, own target, internal openings |
| `career:team` | — | ✔ | ✔ | ✔ | — | — | Potential suggestions and nominations (scoped) |
| `career:manage` | — | — | ✔ | ✔ | — | — | Paths, nomination decisions, succession plans |

### Module 3 — People analytics (6)

| Permission | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used for |
|---|---|---|---|---|---|---|---|
| `analytics:read:team` | — | ✔ (own reporting tree, k ≥ 5) | — | — | — | — | Indicators and skill supply for the team |
| `analytics:read:all` | — | — | ✔ | ✔ | — | — | Any scope, forecasts, attrition summary, role coverage |
| `analytics:cost:read` | — | — | ✔ | ✔ | — | — | Any number derived from pay |
| `analytics:plan` | — | — | ✔ | ✔ | — | — | Save forecasts, scenarios, skill targets, snapshots; with `analytics:read:all`, enter work output |
| `attrition:read` | — | — | — | ✔ | — | — | Individual risk scores and review notes (each view audited) |
| `attrition:model:manage` | — | — | — | ✔ | — | — | Train, list and activate attrition models |

## Resource-level rules of Modules 1–3 (implemented)

Each rule lives in the owning slice. A denial writes an `access.denied` audit event before the error is raised. The tests are cited in [`../requirements/REQUIREMENTS.md`](../requirements/REQUIREMENTS.md).

### Module 1: Core HR

| Resource | Rule | Code | Requirement rows |
|---|---|---|---|
| Contract, documents | self or HR only. A manager cannot read them. | `core_hr/hris/domain.py: read_denial` | FR-HRIS-007, FR-HRIS-009 |
| Job history, qualifications | self, the reporting line (manager) or HR | `core_hr/hris/domain.py: read_denial` | FR-HRIS-008 |
| Own job record, contract, termination, pay, absence, balance | HR cannot change their own: 403. The reason is `self_change` for job, reporting line and pay. | `hris/domain.py: write_denial`, `org/domain.py: may_change_own_org_data` | FR-HRIS-004, FR-ORG-007, FR-PAY-001, FR-TIME-007 |
| Document visibility | `hr_only` files are hidden from the employee | `hris/domain.py: visible_visibilities` | FR-HRIS-009 |
| Org tree and chart | any role with `directory:read`, basic fields only | `core_hr/org/api.py` | FR-ORG-001, FR-ORG-002 |
| Positions | managers and HR only. Employees get 403. | `core_hr/org/api.py` | FR-ORG-004 |
| Headcount | HR sees all. A manager sees departments they head, else 403 with reason `not_department_head`. | `org/domain.py: headcount_scope` | FR-ORG-008 |
| Timesheet and flex decision | the line manager or HR. Nobody decides their own: reason `self_decision`. | `attendance/domain.py: decision_denial` | FR-TIME-003, FR-TIME-008 |
| Leave request (`/api/v1/hr/leave/requests`, `/approvals`, `/{id}/cancel`, `/{id}/decide`) | `time:record` to request, list and withdraw one's own (others: reason `not_owner`). `time:approve` to see the queue: a manager sees the reporting tree, HR (`time:manage`) everyone. Deciding: nobody decides their own (403, code and reason `self_approval`); a manager outside the reporting tree gets `not_in_scope`. Then Module 4's engine still applies its own rule: only the assignee of the open step may decide (`not_assignee`), so HR sees a manager's step but cannot decide it. Writes need CSRF; create needs an `Idempotency-Key`. | `attendance/service.py: LeaveRequestService`, engine `experience/workflows/policy.py: can_act` | FR-TIME-009 |
| Ending a flex arrangement | no new permission (`time:record`). The employee, the line manager (needs `time:approve`) or HR may end it; others get `not_in_scope`. Unlike a decision, the employee may end their own. | `attendance/domain.py: end_flex_denial` | FR-TIME-008 |
| Absence kind | shown to HR. Managers see only "absent". | `attendance/domain.py: absence_kind_shown` | FR-TIME-004 |
| Payslip | the owner after approval, or HR (audited as `data.sensitive_read`). A manager never sees pay. | `payroll/domain.py: payslip_access` | FR-PAY-006 |
| Pay history, benefits | self or HR | `payroll/domain.py: can_read_pay_record` | FR-PAY-001, FR-PAY-002 |
| Payroll run approval | the person who last calculated the run cannot approve it: reason `self_approval` | `payroll/domain.py: approval_block` | FR-PAY-005 |
| Bank account change | the employee asks. HR decides, never on their own change: reason `self_decision`. The full IBAN is never returned. | `payroll/domain.py: mask_iban`, `ess/api.py` | FR-ESS-004, FR-ESS-005 |
| Self-service routes under `/hr/me` | work on the signed-in person only. No employee id in the path. | `core_hr/ess/api.py` | FR-ESS-001 |
| Name or work e-mail change | the employee asks (`/hr/me/profile-changes`). HR (`employee:write`) decides, never their own request: reason `self_decision`. Approval also moves the sign-in e-mail and display name (identity port `AccountAdmin`); an e-mail change revokes the person's sessions. | `core_hr/ess/service.py` (decide) | FR-ESS-009 |
| Closing a PeopleOS sign-in (`POST /accounts/by-employee/{employee_id}/deactivate`, and automatically when Module 1 ends the job) | `employee:terminate` (HR admin) for the route. Nobody closes their own sign-in: 403, reason `self_deactivation` (route) or `self_offboarding` (approving or closing one's own offboarding case). The last active hr_admin or system_admin account cannot be closed: 409 `last_admin`. A repeat is 200 with `changed: false`. | `platform/identity/accounts.py: SqlAccountAdmin.set_active`, `platform/identity/api.py`, `talent/lifecycle/service.py: _deny_own_exit` | FR-LIFE-010 |
| Creating a joiner's PeopleOS sign-in or a new activation link (`POST /talent/lifecycle/cases/{case_id}/sign-in`) | `lifecycle:manage` (HR). Only on an active or completed onboarding case; not for one's own case (403, reason `self_sign_in`); not for an active (409 `already_active`) or closed (409 `sign_in_closed`) sign-in. | `talent/lifecycle/service.py: issue_sign_in`, `platform/identity/accounts.py: SqlAccountAdmin.invite, issue_activation` | FR-LIFE-012 |
| Activating a sign-in (`POST /auth/activate`) | no session and no permission: the one-time token is the proof (like `/auth/login`, no CSRF token). Rate limited per address. | `platform/identity/service.py: AuthService.activate` | FR-LIFE-012 |
| Reopening a closed PeopleOS sign-in (`POST /accounts/by-employee/{employee_id}/reactivate`) and reading its status (`GET /accounts/by-employee/{employee_id}`) | `employee:terminate` (HR admin). Nobody reopens their own sign-in: 403, reason `self_reactivation`. A leaver: 409 `employee_not_active`. Reopening gives a new activation link; the account stays inactive until the person sets a password. | `platform/identity/api.py: reactivate_account`, `platform/identity/accounts.py: SqlAccountAdmin.issue_activation` | FR-LIFE-013 |
| Files on a joiner or leaver case (`POST /talent/lifecycle/tasks/{id}/files`, `POST /talent/lifecycle/documents/{id}/files`, `GET` and `DELETE /talent/lifecycle/files/{id}`) | `lifecycle:task` to attach and delete, `lifecycle:read` to download, and the same resource rule for all three: HR, the holder of the item (the task's assignee, or the person for their own document) or the line manager of the person; anyone else gets 404, reason `file_not_in_scope`, and an audit row. Files of a closed case are read only. | `talent/lifecycle/policy.py: deny_file`, `lifecycle/service.py` | FR-LIFE-015 |
| Sending a failed access request again (`POST /talent/lifecycle/access-requests/{id}/retry`) | `lifecycle:manage` (HR), only while the case is active and only in webhook mode (409 `not_retryable` in recorded mode). Audited as `access.retry_requested`. The webhook URL and secret are never an input of any request: they come from the operator's environment. | `lifecycle/service.py: retry_access`, `lifecycle/adapters.py` | FR-LIFE-014 |

### Module 2: Talent

| Resource | Rule | Code | Requirement rows |
|---|---|---|---|
| Requisition | a manager sees and edits own or team requisitions. The creator cannot approve: reason `self_approval`. | `talent/recruiting/policy.py: can_see_requisition, is_self_approval` | FR-ATS-001, FR-ATS-002 |
| Candidates, applications | a hiring manager sees candidates of own requisitions, without e-mail. Others get 404 and an `out_of_scope` audit event. | `recruiting/policy.py: can_see_applicants` | FR-ATS-009 |
| Interview feedback | only panelists write it. A panelist sees no other feedback before giving their own. | `recruiting/policy.py: is_panelist, can_read_feedback_of` | FR-ATS-007 |
| Hire decision | the hiring manager or an HR administrator | `recruiting/policy.py: can_decide` | FR-ATS-008 |
| Lifecycle case | self (once active), the team, task holders (own tasks only) or HR. The creator cannot approve. | `talent/lifecycle/policy.py: view_level, deny_approval` | FR-LIFE-003, FR-LIFE-008 |
| Lifecycle task | only the assignee or HR updates it: reason `not_assignee` | `lifecycle/policy.py: deny_task_update` | FR-LIFE-005 |
| Access list | HR and the managers above | `lifecycle/policy.py: deny_access_list` | FR-LIFE-007 |
| Goals and check-ins | self and the reporting line. HR cannot check in. | `talent/performance/policy.py: deny_goal_create, deny_checkin` | FR-PERF-004 |
| Reviews | an employee sees the result only after release. A manager reviews reports only. HR calibrates but not their own rating. | `performance/policy.py: deny_manager_review, deny_calibration, can_read_result` | FR-PERF-005, FR-PERF-006 |
| 360 feedback | the subject cannot be a provider. The summary is hidden below 3 answers. | `performance/policy.py: deny_feedback_request, deny_feedback_summary` | FR-PERF-007, FR-PERF-008 |
| Enrolment, assessment, completion | self, the reporting line or HR. Nobody completes their own enrolment: reason `self_completion`. | `talent/learning/policy.py: enrol_denial, assess_denial, complete_denial` | FR-LEARN-003 to FR-LEARN-005 |
| Potential nomination | a manager nominates reports. HR decides. The nominator and the nominee cannot decide. | `talent/career/policy.py: nominate_denial, decide_denial` | FR-CAREER-007 |
| Potential and succession data | HR only. Employees get 403 on every route. | `talent/career/policy.py`, `career/api.py` | FR-CAREER-008, FR-CAREER-009 |
| Internal applications | an employee applies once. The hiring manager cannot apply to their own requisition. | `career/policy.py: apply_denial` | FR-CAREER-003 |
| Candidate erasure | `recruit:manage` (HR). A candidate with a decided hire gets 409. Cannot be undone. | `recruiting/pipeline.py: erase_blocker`, `recruiting/api.py` | FR-ATS-009 |
| CV file (`POST`, `GET`, `DELETE /talent/recruiting/applications/{id}/cv`, `PUT .../cv-text`) | `recruit:read` and the application in scope: HR, or the hiring manager of the requisition. Anyone else: 404 and `access.denied`. An erased candidate takes no upload or text change: 409 `candidate_erased`. Upload, download, delete and text change are audited without the content. Erasing the candidate deletes the file. | `recruiting/service.py: _cv_target, upload_cv, download_cv, delete_cv, update_cv_text` | FR-ATS-002a |

### Module 3: People analytics

| Resource | Rule | Code | Requirement rows |
|---|---|---|---|
| Dashboard scope | a manager sees the own reporting tree at any depth. Another department returns 403 with reason `department_outside_team_scope`. | `analytics/policy.py: dashboard_scope, reporting_tree` | FR-DASH-006 |
| Pay-based numbers | need `analytics:cost:read`. Without it they are left out. Each view is audited without values. | `analytics/policy.py: can_read_cost` | FR-DASH-007, FR-FORECAST-007 |
| Groups under 5 people | never shown. A second cell is hidden when one hidden cell could be recovered by subtraction. | `analytics/domain.py: suppress_cells` | FR-DASH-004, FR-DASH-005, FR-SKILL-004 |
| Forecasts and scenarios | need `analytics:read:all`. Saving needs `analytics:plan`. Only the owner or an HR admin changes a scenario. | `analytics/planning/policy.py` | FR-FORECAST-007, FR-SCEN-007, FR-SCEN-009 |
| Work output entries (`/analytics/output-entries`, `/analytics/output-per-fte/breakdown`) | entering, correcting and deleting need `analytics:plan` and `analytics:read:all` (HR); a manager, an employee, the auditor and the system administrator get 403 and `access.denied`; a manager sees no output and cannot open the breakdown. The breakdown hides groups under 5 people. Every change is audited with the values. | `analytics/policy.py: can_manage_output`, `analytics/dashboard/service.py` | FR-DASH-010 |
| Individual attrition scores | `attrition:read`, HR admin only. Each view is audited without values. | `analytics/attrition/api.py` | FR-ATTR-007 |
| Employee skill matches | `talent:recommend`. A manager sees own reports only. | `analytics/skills/api.py` | FR-SKILL-007 |

### Module 4: Experience (added with the 2026-12-10 work)

| Resource | Rule | Code | Requirement rows |
|---|---|---|---|
| Request documents | the requester, people who hold a step on the request and HR (`workflow:read:all`) see the files. Only the requester adds, and only to an open request. An approver of the request (or HR) confirms the suggested reading, never the requester. | `workflows/policy.py: can_view_documents, can_add_document, can_review_documents` | FR-WORKFLOW-012 |
| Department queue step | only active approvers (`workflow:approve`) of that department decide it: reason `not_assignee`. | `workflows/policy.py: is_assignee` | FR-WORKFLOW-013 |
| Staffing recommendations | recruitment needs a requisition in scope (HR all, hiring manager own). Allocation needs `employee:read:all`. The proposer cannot review: reason `self_review`. | `decision/service.py`, `decision/api.py` | FR-DECISION-007, FR-DECISION-008 |
