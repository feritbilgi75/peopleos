# Independent Audit — Findings and Dispositions (2026-11-24)

A separate read-only reviewer agent ("Agent I") audited security, correctness and documentation claims after the platform was built. It edited nothing. Each finding below was checked by the implementing session; fixes are covered by regression tests that were shown to **fail without the fix**.

| # | Severity | Finding | Disposition | Evidence |
|---|---|---|---|---|
| 1 | High | In Compose, uvicorn trusted `X-Forwarded-For` from anywhere and nginx *appended* the client value, so an attacker could forge the client IP: bypass the per-IP login limit, falsify audit IPs, and cause 500s with > 45-char values. | **Fixed.** nginx now overwrites `X-Forwarded-For` with `$remote_addr` (backend is reachable only through nginx); the API validates the address with `ipaddress` and discards anything else. | `frontend/nginx.conf`, `identity/deps.py: _client_ip`, `tests/unit/test_client_ip.py` |
| 2 | High | DB commit ran **after** the response was sent (FastAPI default dependency scope). | **Fixed** (also found independently by the benchmark: one 401 right after a successful login). DB dependency is `scope="function"`. | `identity/deps.py: DB`, `tests/reliability/test_commit_before_response.py` (fails with `scope="request"`) |
| 3 | Medium | Parallel wrong-password requests lost counter increments → lockout bypass. | **Fixed.** User row read `FOR UPDATE` during sign-in. | `identity/repository.py`, `tests/reliability/test_lockout_concurrency.py` (failed 3/3 without the lock; PostgreSQL) |
| 4 | Medium | Distinct 423 for locked accounts revealed which e-mails exist; anyone can lock anyone out. | **Fixed (enumeration):** locked → identical 401; UI explains the policy generically. **Accepted (lockout DoS):** residual risk T24 with production mitigations. | `identity/service.py`, `identity/api.py`, `test_lockout_after_failures` |
| 5 | Medium | Anonymous failed logins can grow the audit table and contend on the chain-head lock. | **Mitigated** by #1 (limit now holds); per-account throttling and failure aggregation documented as proposed (T14). | THREAT_MODEL T14 |
| 6 | Medium | Unhandled 500s bypassed the middleware: no security headers, request id, access log or metric. | **Fixed.** Middleware converts exceptions into a sanitised 500 itself. | `core/middleware.py`, `tests/security/test_headers.py::test_unhandled_error_is_sanitized` |
| 7 | Low | Rate limit is per worker process (Compose runs 2). | **Documented** (QA-SEC-003, T14); Redis limiter proposed. | REQUIREMENTS.md |
| 8 | Low | Logged tracebacks could include SQL bound parameters. | **Fixed.** `hide_parameters=True` on the engine. | `core/db.py` |
| 9 | Low | CSRF token not bound to session; no login CSRF protection. | **Accepted** for now (only mutation is logout; SameSite=Strict). T25. | THREAT_MODEL |
| 10 | Low | OpenAPI exposed in production; dead `revoke_all_for_user`; no expired-session cleanup; limiter dict unbounded. | OpenAPI disabled in production; dead code removed; cleanup and bounded limiter recorded as known limitations. | `main.py`, PROJECT_STATUS |
| Docs | — | `TEST_REPORT.md` and `PERFORMANCE_RESULTS.md` were referenced but missing; some claims overstated (500 headers, concurrency test runs by default). | Both reports written from real runs; claims corrected in REQUIREMENTS, THREAT_MODEL, CC_VIEWS, ARCHITECTURE. | this folder |

Items the auditor checked and found correct: resource policy (managers cannot see pay), reporting-tree traversal, LIKE escaping, validation errors not echoing input, hash-chain verification including head check and UTC normalisation, frontend permission checks being UX-only, generated API types matching the live OpenAPI.
