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
