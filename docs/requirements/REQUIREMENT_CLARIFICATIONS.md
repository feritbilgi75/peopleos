# Requirement Clarifications

Source of truth: [`CS411-Project#2-2026.pdf`](CS411-Project%232-2026.pdf) (4 pages, CS411 Fall 2026–2027, Project #2). This is the updated handout (PDF creation date 1 December 2026). The first handout (8 November 2026) is kept as [`CS411-Project#2-2026_v1-2026-11-08.pdf`](CS411-Project%232-2026_v1-2026-11-08.pdf). Statements A and B below quote that first handout.

## RC-001 — "Marketing Automation Module" does not exist in the system definition

Status: **SUPERSEDED by the updated handout, 1 Dec 2026** (earlier by the instructor's message of 2026-11-27). The updated handout says "Implement the whole HRM." in the Implementation section, so it agrees with what the team built. The team's earlier decision (2026-11-24) was to implement Module 4 only. On 2026-11-27 the instructor wrote that all four modules should be implemented. The team built Modules 1–3 on 2026-11-28. All four modules are now implemented. See the update below.

### Update 1 Dec 2026 — the handout itself now says "Implement the whole HRM."

The updated handout (PDF creation date 1 December 2026) differs from the first handout in one line of the Implementation section (page 3).

| Handout | Line |
|---|---|
| First (8 Nov 2026) | "Implement only Marketing Automation Module: No need to implement whole HRM." |
| Updated (1 Dec 2026) | "Implement the whole HRM." |

All other requirements are unchanged: report of at most 30 pages including the cover, PDF only, due 11 December 23:59; presentation of at most 15 minutes plus 5 minutes of Q&A with a demo, due 12 December 23:59. All four modules are implemented, so the code matches the updated handout. The decision log below keeps the history.

### Update 2026-11-27 — instructor message supersedes the 2026-11-24 decision

Ali (instructor) wrote to the groups on 2026-11-27. The message is quoted here as the team received it:

> "Regarding the implementation part of Project #2, all four HRM modules should be implemented. This is in response to your questions about the line 'Implement only Marketing Automation Module: No need to implement whole HRM.' in the Implementation section of the handout PDF."

- The earlier "resolved" decision (Module 4 is the module to implement) is **superseded**. It stays below as history.
- Modules 1–3 were not implemented on 2026-11-27. They had architecture documents and fictional fixtures that fed Module 4 only. On 2026-11-28 the team built them: Core HR (`core_hr`), Talent (`talent`) and People Analytics (`analytics`), one slice for each PDF item (1.2.1–1.2.5, 2.2.1–2.2.5, 3.2.1–3.2.5). Their data is fictional and comes from the seed.
- **Open:** the message gives no scope, depth or grading detail. The team chose the depth of one vertical slice per PDF item. The confirmation of this reading by e-mail is still pending (see `PROJECT_STATUS.md`).
- The text above is the team's copy of the message. The original e-mail or forum post is not stored in this repository.

### Earlier resolution (2026-11-24, superseded)

The project team relayed on 2026-11-24 that Module 4, AI-Powered HR Experience & Process Automation, is the module to implement (interpretation I-1). The original message of that day is not stored in this repository either.

### Conflicting statements

| # | Location in PDF | Statement |
|---|---|---|
| A | Page 1, paragraph 2 | "The system is organized into the following four major modules:" followed by 1. Core HR & Workforce Administration, 2. Talent Acquisition & Development, 3. People Analytics & Workforce Intelligence, 4. AI-Powered HR Experience & Process Automation (pages 1–2). |
| B | Page 3, *Implementation* section, bullet 2 | "Implement only Marketing Automation Module: No need to implement whole HRM." |

No module or sub-feature (1.2.x, 2.2.x, 3.2.x, 4.2.x) mentions marketing. No other sentence in the PDF mentions it either. So statement B points to a module that the system definition does not contain.

### Possible interpretations

| ID | Interpretation | Evidence for | Evidence against | Implementation impact |
|---|---|---|---|---|
| I-1 | The intended module is **Module 4 — AI-Powered HR Experience & Process Automation**, and "Marketing Automation" is a leftover from an earlier assignment template. | Module 4 is the only module whose name contains "Automation"; it has four sub-features (4.2.1–4.2.4) matching a team-sized scope. | Not stated anywhere. | HR Copilot, workflow automation, decision support, engagement (see `docs/architecture/MODULE4_IMPLEMENTATION_PLAN.md`). |
| I-2 | The instructor wants a **new, fifth module** for HR marketing (employer branding, recruitment campaigns, internal communications). | Phrase taken literally. | Contradicts "the following four major modules"; no features defined. | Team would have to invent requirements; low traceability to the PDF. |
| I-3 | The intended module is the **recruitment-facing part of Module 2** (ATS / employer branding as "marketing" to candidates). | Recruitment marketing is an industry term. | Module 2 is named "Talent Acquisition & Development", not automation. | ATS pipelines, job requisitions, candidate tracking. |
| I-4 | Teams may **choose one** of the four modules. | "No need to implement whole HRM." | The specific name contradicts free choice. | Team choice. |

### Resolution (2026-11-24, superseded 2026-11-27)

I-1 (Module 4) was the working hypothesis, because it is the only module with "Automation" in its name. The team treated it as confirmed on 2026-11-24. The instructor's message of 2026-11-27 replaces this: all four modules should be implemented. The report states both facts and does not claim that Module 4 alone satisfies the assignment.

### Question to send to the instructor / section TA

> In Project #2, the Implementation section says "Implement only Marketing Automation Module". The system definition lists four modules, and none of them is a Marketing Automation module. Should we implement Module 4 (AI-Powered HR Experience & Process Automation), or a different module?

### Scope categories

| Category | Content | Status |
|---|---|---|
| Architecture scope | All four HRM modules + shared platform (identity, audit, notification, integration). | Documented for all four modules. |
| Implemented scope | Product name and logo; login page (adapted from Project #1); shared platform (authentication, RBAC, audit, health, application shell); tests of the above; **Module 4 features 4.2.1–4.2.4** (the 2026-11-24 decision, with the gaps listed in REQUIREMENTS.md: 4.2.2 and 4.2.3 are partial); **Modules 1–3** (the 2026-11-27 message, built on 2026-11-28). | Implemented in this repository (see REQUIREMENTS.md for per-requirement status). |
| Required by the 2026-11-27 message, not built | Nothing in the PDF's feature lists is left out on purpose. On 2026-12-10 the former gaps FR-PAY-009, FR-ESS-009, FR-WORKFLOW-012/013 and FR-DECISION-007/008 were built. On 2026-12-11 the remaining open rows were closed as well (FR-TIME-009, FR-ESS-008, FR-ATTR-009); no functional row is Partial. Their limits stay written in REQUIREMENTS.md. | See REQUIREMENTS.md. |

### Decision log

| Date | Decision | By |
|---|---|---|
| 2026-11-24 | RC-001 raised. Shared platform built; Module 4 implementation deferred until confirmation. | The team |
| 2026-11-24 | Module 4 confirmed as the module to implement; implementation started per MODULE4_IMPLEMENTATION_PLAN.md. **Superseded 2026-11-27.** | Project team (relaying instructor answer) |
| 2026-11-27 | Instructor message received: all four HRM modules should be implemented. The 2026-11-24 decision no longer holds. | Instructor (received by the team) |
| 2026-11-28 | Modules 1–3 built, one slice for each PDF item. All four modules are implemented. | The team |
| 2026-12-01 | Updated handout (PDF creation date 1 Dec 2026) says "Implement the whole HRM." RC-001 is superseded by the handout itself. No code change needed. | Instructor (updated handout) |

## RC-002 — Backend language

PDF page 3: "Code should be Python or Go." Resolution: the backend is Python 3.12 with FastAPI. The browser client is TypeScript (React). We treat it as client-side presentation code, not as the "code" that this bullet limits. The instructor may decide that the browser client falls under the bullet. In that case, no server-rendered fallback is planned. We flag this here for transparency.

## RC-003 — Login page "adapted from Project #1"

PDF page 3: "You can adapt your Login Page that was implemented in Project #1." Project #1 was an Argo CD IAM governance layer built with Flask. It had a password and TOTP login, scrypt hashing, lockout, timing-safe handling of unknown users and a hash-chained audit log. PeopleOS adapts four designs to FastAPI: password hashing, lockout, timing equalisation and the audit chain. TOTP MFA is documented as a production recommendation. It is not ported in the prototype (see ADR-005).

## RC-004 — Benchmark meaning

PDF page 3: "Compare (benchmark) your product with the examples in the market." We read this in two ways:

- (a) A feature and architecture comparison with commercial HRM products, based on public documentation.
- (b) Our own measured performance.

Competitor performance figures are not public. We did not invent any.
