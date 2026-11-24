# Permission Matrix

Source of truth in code: `backend/app/platform/identity/permissions.py` (`ROLE_PERMISSIONS`). Resource rules: `backend/app/modules/core_hr/policy.py`. Tested by `tests/unit/test_policy.py` (exhaustive role × relationship) and `tests/integration/test_authorization_api.py`.

## Role → permission (implemented)

| Permission | Employee | Manager | HR specialist | HR admin | System admin | Auditor |
|---|---|---|---|---|---|---|
| `directory:read` | ✔ | ✔ | ✔ | ✔ | — | — |
| `employee:read:team` | — | ✔ | — | — | — | — |
| `employee:read:all` | — | — | ✔ | ✔ | — | — |
| `compensation:read:all` | — | — | ✔ | ✔ | — | — |
| `audit:read` | — | — | — | — | — | ✔ |
| `system:metrics:read` | — | — | — | — | ✔ | — |

System administrators and auditors deliberately have **no** HR data access (least privilege; separation of duties).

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
| `talent:recommend` | — | ✔ (reporting line) | ✔ | ✔ | — | — | Analysis, matching, propose and review recommendations |
| `talent:configure` | — | — | — | ✔ | — | — | Role profiles |
| `engagement:report` | — | ✔ (own department, k ≥ 5) | ✔ | ✔ | — | — | Survey results |
| `engagement:manage` | — | — | ✔ | ✔ | — | — | Create/open/close surveys, feedback inbox |

Resource rules on top of the role permission (owning-module policy; denials are audited as `access.denied`):

| Resource | Rule | Code |
|---|---|---|
| Request detail | requester, any assignee (current or past), the requester's manager chain, or HR | `workflows/policy.py: can_view` |
| Approval step | permission + assignee (employee id or role group) + not the requester | `workflows/policy.py: can_act` |
| Copilot facts | always the session's own employee; questions about others refused | `copilot/service.py`, `copilot/intents.py` |
| Policy document | role must be in the document's visibility level (`all`, `managers`, `hr`) | `copilot/knowledge.py` |
| Conversation | owner only (others get 404) | `copilot/service.py: messages` |
| Skill analysis / recommendation | self (own analysis only), reporting line (manager), anyone (HR) | `decision/service.py: _in_scope` |
| Survey results | groups below the threshold suppressed; managers limited to their department | `engagement/service.py: results` |
