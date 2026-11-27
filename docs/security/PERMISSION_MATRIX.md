# Permission Matrix

The source of truth in code is `backend/app/platform/identity/permissions.py` (`ROLE_PERMISSIONS`). Resource rules are in `backend/app/modules/core_hr/policy.py`. Tests: `tests/unit/test_policy.py` (every combination of role and relationship) and `tests/integration/test_authorization_api.py`.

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
| Policy document | role must be in the document's visibility level (`all`, `managers`, `hr`) | `copilot/knowledge.py` |
| Conversation | owner only (others get 404) | `copilot/service.py: messages` |
| Skill analysis / recommendation | self (own analysis only), reporting line (manager), anyone (HR) | `decision/service.py: _in_scope` |
| Recommendation review | in scope (see above) **and** the reviewer is not the person who created the recommendation. A creator's attempt gets 403 and an `access.denied` event with reason `self_review`. This holds for managers and for HR. Tests: `test_proposer_cannot_review_their_own_recommendation`, `test_hr_proposer_cannot_review_own_recommendation_either`. | `decision/service.py: review` |
| Survey results | Groups below k = 5 are pooled in "Other departments", and the smallest visible department joins the pool if it is still below 5. Without `engagement:manage`, you see only your own department, only after the survey closes. A draft survey returns 404 for you. Known limit: HR sees live results while the survey is open. | `engagement/service.py: results` |

## Module 1–3 permissions (defined in code; routes are being built)

These 37 permissions exist in `ROLE_PERMISSIONS` since 28 Nov 2026. The screens and endpoints that use them are under construction. Resource rules for each slice are in the module plans under `docs/architecture/plans/`. System admins and auditors get none of them.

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
| `recruit:read` | — | ✔ | ✔ | ✔ | — | — | Requisitions, applications, pipeline (scoped) |
| `recruit:requisition:create` | — | ✔ | ✔ | ✔ | — | — | Raise and edit own requisitions |
| `recruit:manage` | — | — | ✔ | ✔ | — | — | Approve requisitions, candidates, stages, interviews |
| `recruit:interview` | ✔ | ✔ | ✔ | ✔ | — | — | Own panels and feedback |
| `recruit:decide` | — | ✔ | — | ✔ | — | — | Hire or reject (hiring manager or HR admin) |
| `lifecycle:read` | ✔ | ✔ | ✔ | ✔ | — | — | Joiner and leaver cases (own, team, all) |
| `lifecycle:task` | ✔ | ✔ | ✔ | ✔ | — | — | My tasks and their status |
| `lifecycle:manage` | — | — | ✔ | ✔ | — | — | Templates, cases, documents, single HR approval step |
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
| `analytics:plan` | — | — | ✔ | ✔ | — | — | Save forecasts, scenarios, skill targets, snapshots |
| `attrition:read` | — | — | — | ✔ | — | — | Individual risk scores and review notes (each view audited) |
| `attrition:model:manage` | — | — | — | ✔ | — | — | Train, list and activate attrition models |
