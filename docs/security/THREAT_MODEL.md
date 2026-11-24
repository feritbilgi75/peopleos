# Threat Model (STRIDE)

Scope: implemented prototype including Module 4 (confirmed RC-001). Status column: **M** mitigated and tested, **P** partially, **D** designed (not implemented), **R** residual risk accepted for the prototype.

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
Anonymous internet user · authenticated employee (curious or malicious) · manager · HR staff (over-reaching) · system administrator (insider with infra access) · compromised browser (XSS) · LLM provider (third party) · malicious content inside policy documents (prompt injection).

## Trust boundaries & entry points
1. Browser ↔ edge (internet). Entry points: `/api/v1/auth/login` (unauthenticated), all other `/api/v1/*` (authenticated), static assets.
2. API ↔ database (private network).
3. Worker ↔ LLM provider (egress to third party) — proposed.
4. Retrieved documents → LLM prompt (data/instruction boundary) — proposed.

## STRIDE analysis
| # | Threat | Category | Mitigation | Evidence | Status |
|---|---|---|---|---|---|
| T1 | Password guessing / credential stuffing | Spoofing | scrypt; lockout 5/15 min under row lock; per-IP 20/min (per process); identical 401 for unknown/wrong/locked; timing equalisation; nginx overwrites X-Forwarded-For so the IP cannot be forged | `test_lockout_after_failures`, `test_lockout_concurrency.py`, `test_login_rate_limit`, `test_client_ip.py` | M (independent audit #1, #3, #4 fixed) |
| T2 | Session theft via XSS | Spoofing | HttpOnly + SameSite=Strict cookie; CSP in nginx; React escaping; no token in JS | e2e `session cookie is HttpOnly…`, `test_cookie_flags` | M |
| T3 | Stolen session reused after logout | Spoofing | Server-side revocation; idle + absolute expiry | `test_logout_revokes_session`, `test_idle_timeout_expires_session` | M |
| T4 | CSRF on state-changing endpoints | Tampering | SameSite=Strict + double-submit header | `test_csrf_required_for_mutations` | M |
| T5 | Employee reads peer's pay | Information disclosure / EoP | Policy layer (self/HR only); denial audited; generic body | `test_employee_cannot_read_peer_compensation` | M |
| T6 | Manager over-reach outside reporting line | Information disclosure | Relationship-based view (transitive reports only) | `test_manager_sees_full_profile_of_report_only` | M |
| T7 | Role escalation by tampering with request | EoP | Role only from DB; payload extra fields ignored | `test_role_cannot_be_escalated_via_login_payload` | M |
| T8 | New endpoint shipped without auth | EoP | OpenAPI-enumerating auth test | `test_all_routes_require_auth` | M |
| T9 | Insider edits/deletes audit rows | Repudiation / Tampering | Hash chain + head; verification endpoint | `test_audit_chain.py` | P (detects, does not prevent; external anchoring proposed) |
| T10 | Stack traces / SQL in errors | Information disclosure | Sanitised error handler with request id | `test_unhandled_error_is_sanitized`, outage test | M |
| T11 | Secrets/PII in logs | Information disclosure | Allow-listed log fields; route templates instead of raw paths | `test_logging_privacy.py` | M |
| T12 | SQL injection / LIKE wildcard abuse | Tampering | ORM parameters; LIKE escaping; input length limits | `test_search_filters_by_name_and_escapes_wildcards` | M |
| T13 | Unbounded queries (DoS) | DoS | `limit ≤ 100`; pool timeouts | `test_page_size_capped` | M |
| T14 | Login endpoint flooding; audit-table growth from failed logins | DoS | Per-IP limiter (in-process, per worker: effective limit = 20 × workers) | `test_login_rate_limit` | P (Redis limiter, per-account throttle, failure-event aggregation and WAF proposed) |
| T24 | Targeted lockout of a victim's account | DoS | Per-IP limiter slows it | — | R (accepted trade-off of account lockout; production: progressive delays + CAPTCHA at edge + IdP MFA) |
| T25 | Login CSRF / CSRF token not bound to session | Spoofing | SameSite=Strict cookies; only logout is a mutation today | `test_csrf_required_for_mutations` | R (bind token to session when Module 4 adds mutations) |
| T15 | Clickjacking | Tampering | `X-Frame-Options: DENY`, `frame-ancestors 'none'` | `test_security_headers_on_every_response` | M |
| T16 | Prompt injection (question or policy text) makes Copilot reveal others' data | EoP / Disclosure | Facts fetched in code for the session's own employee only; policy chunks filtered by role in SQL; provider has no tools or DB access; unknown citation markers stripped | `test_copilot_api.py::test_prompt_injection_cannot_widen_scope` (4 injection prompts) | M |
| T17 | Cross-user conversation access | Disclosure | Conversation owner check → 404 (read and append) | `test_conversation_history_is_private` | M |
| T18 | Re-identification of anonymous feedback | Disclosure | No user id on anonymous responses; participation in a separate table with no key to responses; UUIDs and date-only timestamps; k ≥ 5 suppression in results and feedback inbox | `test_engagement_api.py` | M (see T27) |
| T19 | Data sent to LLM vendor | Disclosure | Deterministic default (no network); optional adapter sends only question, own facts and excerpts; DPA required before enabling | `test_copilot_domain.py::test_llm_adapter_sends_only_authorised_context_and_falls_back` (fake transport) | P (no real provider assessed) |
| T20 | Unauthorized or duplicate workflow approval | EoP / Tampering | Permission + assignee + not-own-request check, audited denials; row lock so a step is decided once | `test_only_the_assignee_can_decide_and_denials_are_audited`, `test_nobody_approves_their_own_request`, `test_workflow_concurrency.py` | M |
| T21 | No MFA | Spoofing | TOTP from Project #1 recommended for production | — | R |
| T22 | No TLS in local prototype | Disclosure | Production config refuses insecure cookies | `Settings._production_guards` | R (local only) |
| T23 | Vulnerable dependencies | Various | Pinned lockfiles; `pip-audit`, `npm audit` in CI | `.github/workflows/ci.yml` | P (see TEST_REPORT for latest local run) |
| T26 | Notification flood or stuck outbox (worker down) | DoS | Bounded attempts (5) with back-off; worker restart policy in Compose; events wait, nothing is lost | `test_outbox_relay.py` | P (no alert on outbox age yet) |
| T27 | Database insider correlates participation and response rows by physical order or WAL | Disclosure | Separate tables, UUIDs, date only; DB access limited to operators | — | R |
| T28 | Copilot rate limit bypassed across worker processes | DoS | In-process limiter (20/min/user per process), same limitation as T14 | `test_rate_limit` | R (Redis limiter proposed) |

## Residual risks
R-1 single DB (prototype) · R-2 in-process rate limiter/metrics · T9 tamper prevention · T21 no MFA · Module 4 threats designed only.
