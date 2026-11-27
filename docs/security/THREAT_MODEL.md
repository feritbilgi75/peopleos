# Threat Model (STRIDE)

Scope: the implemented prototype, including Module 4 (RC-001 was resolved on 2026-11-24). Status column:

- **M**: mitigated and tested.
- **P**: partly mitigated.
- **D**: designed, not implemented.
- **R**: residual risk, accepted for the prototype.

## Assets
| Asset | Classification | Where |
|---|---|---|
| Compensation records | Confidential | `hr_compensation` |
| Personal data (birth date, phone, home city) | Restricted | `hr_employee` |
| Credentials (password hashes, session tokens) | Secret | `identity_user.password_hash`, `identity_session.token_hash` (hashes only) |
| Audit log integrity | High integrity | `audit_event`, `audit_chain_head` |
| Anonymous feedback (Module 4) | Restricted, unlinkable | `xp_survey_response`, `xp_survey_answer` |
| Conversations with Copilot (Module 4) | Restricted | `xp_message` |

## Actors
- Anonymous internet user.
- Authenticated employee (curious or malicious).
- Manager.
- HR staff who go beyond their duties.
- System administrator (insider with infrastructure access).
- Compromised browser (XSS).
- LLM provider (third party).
- Malicious content inside policy documents (prompt injection).

## Trust boundaries and entry points
1. Browser ↔ edge (internet). Entry points: `/api/v1/auth/login` (no sign-in needed), all other `/api/v1/*` (sign-in needed) and static assets.
2. API ↔ database (private network).
3. API ↔ LLM provider (traffic to a third party). The optional `openai_compatible` adapter exists and is off by default. It is tested only with a fake transport. The API makes this call during the request. The worker does not.
4. Retrieved documents → LLM prompt (the boundary between data and instructions). It is implemented in the Copilot service. The tests use the default deterministic provider and a fake transport.

## STRIDE analysis
| # | Threat | Category | Mitigation | Evidence | Status |
|---|---|---|---|---|---|
| T1 | Password guessing or credential stuffing | Spoofing | scrypt. Lockout after 5 failures for 15 minutes, counted under a row lock. Per-IP limit of 20 per minute (per process). Identical 401 for unknown, wrong and locked accounts. Timing equalisation. nginx overwrites X-Forwarded-For, so the IP cannot be forged. | `test_lockout_after_failures`, `test_lockout_concurrency.py`, `test_login_rate_limit`, `test_client_ip.py` | M (independent audit #1, #3, #4 fixed) |
| T2 | Session theft through XSS | Spoofing | HttpOnly + SameSite=Strict cookie. CSP in nginx. React escaping. No token in JavaScript. | e2e `session cookie is HttpOnly…`, `test_cookie_flags` | M |
| T3 | Stolen session reused after logout | Spoofing | Server-side revocation. Idle and absolute expiry. | `test_logout_revokes_session`, `test_idle_timeout_expires_session` | M |
| T4 | CSRF on state-changing endpoints | Tampering | SameSite=Strict on both cookies. Double-submit header: the `X-PeopleOS-CSRF` header must equal the CSRF cookie. The `csrf_protect` dependency is on every state-changing route except sign-in (see T25). | `test_csrf_required_for_mutations` (checks logout only) | M for logout. P for the 14 Module 4 routes: no test sends a bad token to them (see T25). |
| T5 | Employee reads a peer's pay | Information disclosure / EoP | Policy layer (self or HR only). Denial is audited. Generic response body. | `test_employee_cannot_read_peer_compensation` | M |
| T6 | Manager reaches outside the reporting line | Information disclosure | Relationship-based view (transitive reports only). | `test_manager_sees_full_profile_of_report_only` | M |
| T7 | Role escalation by changing the request | EoP | The role comes only from the database. Extra payload fields are ignored. | `test_role_cannot_be_escalated_via_login_payload` | M |
| T8 | New endpoint shipped without auth | EoP | A test lists all routes from OpenAPI and checks auth. | `test_all_routes_require_auth` | M |
| T9 | Insider edits or deletes audit rows | Repudiation / Tampering | Hash chain with a chain head. Verification endpoint. | `test_audit_chain.py` | P (detects, does not prevent; external anchoring is proposed) |
| T10 | Stack traces or SQL in errors | Information disclosure | Sanitised error handler with a request id. | `test_unhandled_error_is_sanitized`, outage test | M |
| T11 | Secrets or personal data in logs | Information disclosure | Allow-listed log fields. Route templates instead of raw paths. | `test_logging_privacy.py` | M |
| T12 | SQL injection or LIKE wildcard abuse | Tampering | ORM parameters. LIKE escaping. Input length limits. | `test_search_filters_by_name_and_escapes_wildcards` | M |
| T13 | Unbounded queries (DoS) | DoS | `limit ≤ 100`. Pool timeouts. | `test_page_size_capped` | M |
| T14 | Login endpoint flooding. Audit table growth from failed logins. | DoS | Per-IP limiter. It runs inside each process, so the effective limit is 20 × workers. | `test_login_rate_limit` | P (proposed: Redis limiter, per-account throttle, failure-event aggregation, WAF) |
| T24 | Targeted lockout of a victim's account | DoS | The per-IP limiter slows it down. | — | R (accepted trade-off of account lockout; production: progressive delays, CAPTCHA at the edge, IdP MFA) |
| T25 | Login CSRF. CSRF token not bound to the session. | Spoofing | Both cookies use SameSite=Strict. `csrf_protect` (cookie must equal header, compared with `hmac.compare_digest`) is on all 14 Module 4 mutation routes, on `/notifications/read` and on logout. | `test_csrf_required_for_mutations` (logout only) | R (see below) |
| T15 | Clickjacking | Tampering | `X-Frame-Options: DENY`, `frame-ancestors 'none'` | `test_security_headers_on_every_response` | M |
| T16 | Prompt injection (in the question or in policy text) makes Copilot reveal other people's data | EoP / Disclosure | Facts are fetched in code, only for the signed-in employee. A scope guard refuses questions about other people: "my manager" and similar roles, possessives such as "x's salary", names in lower case, and CV-numbers. Policy chunks are filtered by role in SQL. The provider gets no tools and no database access. Unknown citation markers are removed. | `test_copilot_api.py::test_prompt_injection_cannot_widen_scope` (4 injection prompts), `test_copilot_scope.py` (15 refused and 10 allowed phrasings) | M |
| T17 | One user reads another user's conversation | Disclosure | Owner check. A foreign conversation returns 404 on read and on append. | `test_conversation_history_is_private` | M |
| T18 | Re-identification of anonymous feedback | Disclosure | No user id on anonymous responses. Participation is in a separate table with no key to responses. UUID ids and date-only timestamps. Groups under k = 5 are suppressed in results. Suppressed departments are pooled in "Other departments". If the pool is still under 5, the smallest visible department joins it, so subtraction from the overall total reveals nothing. Managers without `engagement:manage` see results only after the survey closes. Results of a draft survey return 404 for them. Anonymous answers write no `survey.responded` audit event. The feedback inbox shows text only when the whole survey has at least 5 responses. | `test_engagement_api.py`, `test_engagement_privacy.py` (8 tests) | P. The leaks A to E in the tests are closed. Known limits: HR results and the feedback inbox are live while a survey is open, so an HR user who looks twice can subtract (see T27). A visible group with written answers can have fewer than 5 people. A manager can read the title and questions of an open survey that is not aimed at their department. |
| T19 | Data sent to the LLM vendor | Disclosure | The default provider is deterministic and makes no network call. The optional adapter sends only the question, the user's own facts and the policy excerpts. Design rule: a data processing agreement is required before enabling it (not enforced in code). | `test_copilot_domain.py::test_llm_adapter_sends_only_authorised_context_and_falls_back` (fake transport) | P (no real provider assessed) |
| T20 | Unauthorized or duplicate workflow approval. Review of your own recommendation. | EoP / Tampering | Permission check, assignee check and a not-own-request check. A step is routed only to a person who can act, otherwise to the People team. If nobody else can approve, submit returns 409 `no_approver`. The person who created a recommendation cannot accept or dismiss it (403, `access.denied` with reason `self_review`). Denials are audited. A row lock means a step is decided only once. | `test_only_the_assignee_can_decide_and_denials_are_audited`, `test_nobody_approves_their_own_request`, `test_hr_admin_leave_goes_to_another_hr_member_never_to_self`, `test_submit_fails_clearly_when_nobody_can_approve`, `test_proposer_cannot_review_their_own_recommendation`, `test_workflow_concurrency.py` (PostgreSQL only) | M. The concurrency test was not run on 2026-11-27 (no PostgreSQL). |
| T21 | No MFA | Spoofing | TOTP from Project #1 is recommended for production. | — | R |
| T22 | No TLS in the local prototype | Disclosure | Production config refuses insecure cookies. | `Settings._production_guards` | R (local use only) |
| T23 | Vulnerable dependencies | Various | Pinned lockfiles. `pip-audit` and `npm audit` in CI. | `.github/workflows/ci.yml` | P (see TEST_REPORT for the latest local run) |
| T26 | Notification flood, or a stuck outbox when the worker is down | DoS | The relay makes at most 5 attempts per event, with exponential back-off. The Compose worker has `restart: unless-stopped`. Events stay in the outbox and are not deleted. After 5 failed attempts the relay does not retry them. | `test_outbox_relay.py` (`test_gives_up_after_max_attempts`) | P (no alert on outbox age; no automatic retry after 5 attempts) |
| T27 | A database insider links participation rows to response rows by physical order or WAL. An HR user compares two live views of an open survey and subtracts them. | Disclosure | Separate tables, UUID ids, date only, no timestamp on participation. Database access is limited to operators. Managers see results only after the survey closes. HR has no such rule, so HR can still see live results and the live feedback inbox. | `test_managers_see_results_only_after_the_survey_closes` (manager rule only; nothing tests the HR case) | R |
| T28 | Copilot rate limit bypassed across worker processes | DoS | In-process limiter (20 per minute per user, per process). Same limit as T14. | `test_rate_limit` | R (Redis limiter proposed) |

### T25: current reasoning

The original reason for accepting T25 was that logout was the only mutation. That is no longer true. Module 4 added 14 mutation routes (Copilot, workflows, surveys, decision support), and `/notifications/read` is another one.

What the code does today:

- Every one of these routes has the `csrf_protect` dependency.
- Sign-in has no CSRF check.
- The server creates the CSRF token at sign-in as a random value (`secrets.token_urlsafe(32)`). It does not store the token and does not tie it to the session. `csrf_protect` only checks that the cookie and the header are equal.
- Both cookies use SameSite=Strict. This is the main defence against cross-site requests.

Why the risk stays accepted:

- To forge a request, an attacker needs to set a cookie on the same site. For example, the attacker would need another sub-domain or an XSS flaw. Then the attacker can send a cookie and a header with the same chosen value.
- The session cookie is HttpOnly, so the attacker still cannot read it.

What we would do for production:

- Store a hash of the token in `identity_session` and compare it on every request.
- Add a test that goes through all mutating routes and sends a bad token.

## Residual risks
- R-1: single database (prototype).
- R-2: in-process rate limiter and metrics.
- T9: the audit chain detects tampering but does not prevent it.
- T21: no MFA.
- T25: CSRF token is not bound to the session; no CSRF check on sign-in.
- T27: a database insider could link participation and response rows. HR can also subtract two live views of an open survey.
- T28: the Copilot rate limit is per process.

Module 4 threats are not only designed. T16, T17, T19, T20 and T26 are covered by the controls in the table, with tests. T18 is partly mitigated, with the known limits listed in its row. T25, T27 and T28 are accepted as residual risks.
