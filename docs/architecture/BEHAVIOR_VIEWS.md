# Behaviour Views (sequence diagrams)

Mermaid sources render on GitHub. All eight sequences describe implemented behaviour. §3–§8 (Module 4) were redrawn after implementation; where the code differs from the earlier design, the difference is stated under the diagram. The eight sequences cover the platform and Module 4. There is no sequence diagram for Modules 1 to 3 or for the flows added on 2026-12-10 (document reading, shortlist and allocation, internal move, candidate erasure). Their behaviour is covered by executable flows: `backend/tests/integration/test_cross_module_flows.py` (hire, offboarding, approved leave, payroll run, released review, internal promotion).

## 1. User authentication — implemented

```mermaid
sequenceDiagram
    title Sign-in (FR-PLAT-001) — implemented
    actor U as Employee
    participant B as SPA (LoginPage)
    participant M as Middleware
    participant R as identity router
    participant L as Login rate limiter
    participant A as AuthService
    participant DB as PostgreSQL
    participant AU as AuditService
    U->>B: email + password
    B->>B: zod validation
    B->>M: POST /api/v1/auth/login (JSON)
    M->>R: + request id
    R->>L: allow(client_ip)?
    alt over 20/min
        R-->>B: 429 rate_limited
    end
    R->>A: login(email, password, meta)
    A->>DB: SELECT identity_user WHERE email
    alt unknown / inactive
        A->>A: verify_dummy (timing equalisation)
        A->>AU: auth.login.failed
    else locked_until > now
        A->>AU: auth.login.locked
        R-->>B: 423 locked
    else wrong password
        A->>DB: failed_attempts++ (lock at 5)
        A->>AU: auth.login.failed
        R-->>B: 401 (same body as unknown user; transaction committed)
    else ok
        A->>DB: reset counter; INSERT identity_session(token_hash)
        A->>AU: auth.login.succeeded (hash-chained)
        R-->>B: 200 Me + Set-Cookie session (HttpOnly, SameSite=Strict) + csrf cookie
    end
```

## 2. Resource-level authorization of a sensitive read — implemented

```mermaid
sequenceDiagram
    title GET compensation of another employee (QAS-SEC-1) — implemented
    participant B as SPA
    participant D as deps.current_principal / require
    participant S as DirectoryService
    participant P as policy (pure)
    participant H as SqlCoreHRDirectory (port adapter)
    participant AU as AuditService
    B->>D: GET /directory/employees/42/compensation (cookie)
    D->>D: hash token, check revoked / idle 30 min / absolute 8 h
    D->>D: role has directory:read?
    D->>S: compensation(principal, 42)
    S->>H: get(42) exists?
    S->>P: can_read_compensation(principal, 42)
    alt not self and not HR
        S->>AU: access.denied (target employee:42:compensation)
        S-->>B: 403 generic body (audit row committed first)
    else HR reading someone else
        S->>H: compensation(42)
        S->>AU: data.sensitive_read
        S-->>B: 200 CompensationOut
    end
```

## 3. HR Copilot request — implemented

```mermaid
sequenceDiagram
    title Copilot question (FR-AI-001…006) — implemented
    actor E as Employee
    participant C as Copilot API
    participant L as Rate limiter (per user)
    participant Z as Intent rules + scope check (deterministic)
    participant H as CoreHRDirectory port
    participant K as Policy chunks (SQL filter by role, BM25)
    participant G as LLMProvider (strategy)
    participant AU as Audit
    E->>C: POST /copilot/ask "How many annual leave days do I have?"
    C->>L: allow(user)? (429 if not)
    C->>Z: classify → leave; asks about someone else?
    alt another person's pay or leave
        C->>AU: copilot.refused (intent, reason)
        C-->>E: refusal, no facts, no citations
    else own data
        Z->>H: leave_balances(principal.employee_id) — id from session, never from text
        C->>K: chunks WHERE visibility IN role levels AND is_current
        C->>G: question + own facts + excerpts (wrapped as data)
        alt external provider fails or times out (8 s)
            G-->>C: deterministic answer, fallback=true
        else ok
            G-->>C: answer text
        end
        C->>C: strip citation markers that are not retrieved excerpts
        C->>AU: copilot.answered (intent, provider, counts; no text)
        C-->>E: answer + sources (document, section, version)
    end
```

*Differs from the earlier design:* no circuit breaker (each call waits for the timeout while a provider is down); answers are returned whole, not streamed; the default provider is deterministic and makes no network call.

## 4. Workflow submission — implemented

```mermaid
sequenceDiagram
    title Request submission (FR-WORKFLOW-002, 007) — implemented
    actor E as Employee
    participant W as Workflow API
    participant SM as State machine
    participant HR as CoreHRDirectory port
    participant DB as PostgreSQL
    E->>W: POST /workflows/requests (Idempotency-Key)
    W->>DB: instance with (requester, key)?
    alt key seen
        W-->>E: 200 existing instance
    else new
        W->>W: validate payload against the definition's field list
        W->>HR: leave balance (leave requests only) minus pending requests
        W->>DB: SAVEPOINT insert instance (unique key; on conflict return the winner)
        W->>SM: draft → submitted → pending_approval
        W->>DB: task (assignee = line manager or group), history ×2, audit, outbox(task_assigned)
        W-->>E: 201 instance (one transaction, committed before the response)
    end
```

## 5. Workflow approval — implemented

```mermaid
sequenceDiagram
    title Concurrent approvers (FR-WORKFLOW-003/004, QA-REL-003) — implemented
    actor M1 as Approver A
    actor M2 as Approver B
    participant W as Workflow API
    participant P as Assignment policy
    participant DB as PostgreSQL
    par
        M1->>W: POST /tasks/7/decision approve
    and
        M2->>W: POST /tasks/7/decision approve
    end
    W->>DB: SELECT instance FOR UPDATE (B waits)
    W->>P: can_act(A)? permission, not own request, is assignee
    W->>DB: task approved, next step or final state, leave booked via LeaveLedger, history, audit, outbox
    W-->>M1: 200 (commit releases the lock)
    W->>DB: B re-reads task: already decided
    W-->>M2: 409 already_decided
```

*Differs from the earlier design:* a pessimistic row lock replaced the optimistic version column. The test with the lock removed returned four 200s in 3 of 3 runs.

## 6. Notification delivery and retry — implemented

```mermaid
sequenceDiagram
    title Outbox relay with crash and retry (FR-WORKFLOW-005, QA-REL-002) — implemented
    participant R as Outbox relay (worker)
    participant DB as PostgreSQL
    R->>DB: BEGIN; SELECT due event FOR UPDATE SKIP LOCKED
    R->>DB: INSERT notification per recipient ON CONFLICT (event, recipient) DO NOTHING
    Note over R: crash before COMMIT → everything rolls back
    R->>DB: attempts+1, available_at = now + 5 s × 2^(attempts−1)
    R->>DB: (next pass) same event, deliver again
    R->>DB: published_at = now; COMMIT
    Note over R,DB: If the crash happens after delivery but before "published" is stored, redelivery hits the unique constraint: still one notification.
```

## 7. Anonymous survey response — implemented

```mermaid
sequenceDiagram
    title Anonymous survey response (FR-ENGAGE-002, QA-PRIV-003) — implemented
    actor E as Employee
    participant S as Engagement API
    participant DB as PostgreSQL
    E->>S: POST /engagement/surveys/5/responses
    S->>S: eligible (audience) and survey open?
    S->>DB: SAVEPOINT insert participation(survey, user) — PK blocks a second answer (409)
    S->>DB: insert response (random UUID, department, date only, user id NULL if anonymous)
    S->>DB: insert answers (UUIDs, lexicon sentiment for text)
    S-->>E: 204
    Note over S,DB: Results and the feedback inbox show only groups with ≥ 5 responses.
```

*Differs from the earlier design:* participation stores the user id directly (not a token hash); unlinkability comes from having no key between participation and response.

## 8. Decision support — implemented

```mermaid
sequenceDiagram
    title Role match with human review (FR-DECISION-001…005) — implemented
    actor M as Manager
    participant DS as Decision service
    participant HR as CoreHRDirectory port
    participant SK as SkillsDirectory port (synthetic)
    M->>DS: GET /decision/roles/{role}/matches
    DS->>HR: reports_of(manager) — scope
    DS->>SK: skill levels only (no personal attributes)
    DS->>DS: weighted score, per-skill points summing to the total, gaps, courses
    DS-->>M: ranked list with breakdown
    M->>DS: propose(employee, role) → recommendation "proposed" + audit
    M->>DS: review accept / dismiss (note required)
    DS->>DS: store reviewer, time, note + audit; no automatic HR action
```
