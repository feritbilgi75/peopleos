# Independent Audit — Findings and Dispositions (2026-11-24)

A separate, read-only reviewer audited security, correctness and the claims in the documents after the platform was built. The reviewer changed no files. The team checked each finding below. Regression tests cover the fixes, and each test was shown to **fail without the fix**. See [DEVELOPMENT_CAPABILITIES.md](../DEVELOPMENT_CAPABILITIES.md) for how the review was run.

| # | Severity | Finding | Disposition | Evidence |
|---|---|---|---|---|
| 1 | High | In Compose, uvicorn trusted `X-Forwarded-For` from any source. nginx *appended* the client value. An attacker could forge the client IP. This bypassed the per-IP login limit and falsified audit IPs. Values longer than 45 characters caused 500 errors. | **Fixed.** nginx now overwrites `X-Forwarded-For` with `$remote_addr`. The backend is reachable only through nginx. The API checks the address with `ipaddress` and drops anything else. | `frontend/nginx.conf`, `identity/deps.py: _client_ip`, `tests/unit/test_client_ip.py` |
| 2 | High | The database commit ran **after** the response was sent (the FastAPI default dependency scope). | **Fixed.** The benchmark found the same defect independently: one 401 right after a successful login. The database dependency now uses `scope="function"`. | `identity/deps.py: DB`, `tests/reliability/test_commit_before_response.py` (fails with `scope="request"`) |
| 3 | Medium | Parallel wrong-password requests lost counter increments. This allowed a lockout bypass. | **Fixed.** The user row is read with `FOR UPDATE` during sign-in. | `identity/repository.py`, `tests/reliability/test_lockout_concurrency.py` (failed 3 of 3 runs without the lock; PostgreSQL) |
| 4 | Medium | A separate 423 response for locked accounts showed which e-mails exist. Anyone can lock anyone out. | **Fixed (enumeration):** a locked account now gets the same 401 as any failed sign-in. The UI explains the policy in general terms. **Accepted (lockout DoS):** residual risk T24, with production mitigations. | `identity/service.py`, `identity/api.py`, `test_lockout_after_failures` |
| 5 | Medium | Anonymous failed logins can grow the audit table and cause contention on the chain-head lock. | **Mitigated** by #1 (the limit now holds). Per-account throttling and failure aggregation are proposed (T14). | THREAT_MODEL T14 |
| 6 | Medium | Unhandled 500 errors bypassed the middleware. They had no security headers, request id, access log or metric. | **Fixed.** The middleware turns exceptions into a sanitised 500 itself. | `core/middleware.py`, `tests/security/test_headers.py::test_unhandled_error_is_sanitized` |
| 7 | Low | The rate limit is per worker process (Compose runs 2). | **Documented** (QA-SEC-003, T14). A Redis limiter is proposed. | REQUIREMENTS.md |
| 8 | Low | Logged tracebacks could include SQL bound parameters. | **Fixed.** The engine uses `hide_parameters=True`. | `core/db.py` |
| 9 | Low | The CSRF token is not bound to the session. Sign-in has no CSRF protection. | **Accepted** as T25. At audit time the only mutation was logout. That reason no longer holds, because Module 4 added 14 mutation routes. The risk stays accepted for a different reason. All mutation routes use `csrf_protect` and SameSite=Strict cookies, but the token is still not stored or tied to the session. No test sends a bad token to a Module 4 route. See [THREAT_MODEL.md](../security/THREAT_MODEL.md) (T25). | `identity/deps.py: csrf_protect`, `identity/service.py`, THREAT_MODEL T25 |
| 10 | Low | OpenAPI was exposed in production. `revoke_all_for_user` was dead code. Expired sessions were never cleaned up. The limiter dictionary was unbounded. | OpenAPI is disabled in production. The dead code is removed. Session cleanup and a bounded limiter are recorded as known limitations. | `main.py`, PROJECT_STATUS |
| Docs | — | `TEST_REPORT.md` and `PERFORMANCE_RESULTS.md` were referenced but missing. Some claims were too strong (500 headers; the concurrency test runs by default). | Both reports were written from real runs. The claims were corrected in REQUIREMENTS, THREAT_MODEL, CC_VIEWS and ARCHITECTURE. | this folder |

The auditor also checked these points and found them correct:

- the resource policy (managers cannot see pay);
- the reporting-tree traversal;
- LIKE escaping;
- validation errors that do not echo the input;
- hash-chain verification, including the head check and UTC normalisation;
- frontend permission checks that only serve the user experience;
- generated API types that match the live OpenAPI.
