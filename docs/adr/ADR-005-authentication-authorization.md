# ADR-005: Server-side opaque sessions, RBAC + relationship-based resource policies

- **Status:** Accepted · **Related:** FR-PLAT-001/002/003, QA-SEC-001…006, RC-003

## Context
Project #1 implemented scrypt hashing, lockout, timing equalisation and TOTP MFA in Flask.

## Decision
- Passwords: scrypt (N=2^14, r=8, p=1), parameters in the hash string, rehash on login (ported from Project #1).
- Sessions: 256-bit random token in an **HttpOnly, SameSite=Strict** cookie; DB stores only SHA-256(token); idle 30 min, absolute 8 h; server-side revocation on logout.
- CSRF: double-submit cookie + `X-PeopleOS-CSRF` header on all state-changing requests.
- Brute force: lock after 5 failures for 15 min; per-IP 20 logins/min; identical response for unknown user and wrong password.
- Authorization: role → permission matrix (`permissions.py`) for coarse checks; per-module **policy** functions for self/team/HR resource rules; denials audited.
- MFA (TOTP) from Project #1 is **not** ported in the prototype — recommended for production (and for privileged roles first).

## Alternatives
Stateless JWT (no instant revocation, token theft window, larger attack surface for alg confusion); OAuth/OIDC with external IdP (production target via integration gateway; not demo-friendly offline).

## Consequences
+ Instant revocation, no token in JavaScript reach. − One indexed DB lookup per request (measured in benchmark); Redis cache in production.

## Evidence
`backend/app/platform/identity/*`, `backend/tests/{unit,integration,security}/`.
