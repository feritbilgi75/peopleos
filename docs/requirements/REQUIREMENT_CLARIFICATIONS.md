# Requirement Clarifications

Source of truth: [`CS411-Project#2-2026.pdf`](CS411-Project%232-2026.pdf) (4 pages, CS411 Fall 2026–2027, Project #2).

## RC-001 — "Marketing Automation Module" does not exist in the system definition

**Status:** RESOLVED (2026-11-24) — **Module 4, AI-Powered HR Experience & Process Automation**, is the module to implement (interpretation I-1). Confirmation relayed by the project team in the development session on 2026-11-24; the instructor's original message is not stored in this repository — attach it (e-mail or forum post) here for the report.

### Conflicting statements

| # | Location in PDF | Statement |
|---|---|---|
| A | Page 1, paragraph 2 | "The system is organized into the following four major modules:" followed by 1. Core HR & Workforce Administration, 2. Talent Acquisition & Development, 3. People Analytics & Workforce Intelligence, 4. AI-Powered HR Experience & Process Automation (pages 1–2). |
| B | Page 3, *Implementation* section, bullet 2 | "Implement only Marketing Automation Module: No need to implement whole HRM." |

No module, sub-feature (1.2.x, 2.2.x, 3.2.x, 4.2.x) or sentence elsewhere in the PDF mentions marketing. Statement B therefore references a module that the system definition does not contain.

### Possible interpretations

| ID | Interpretation | Evidence for | Evidence against | Implementation impact |
|---|---|---|---|---|
| I-1 | The intended module is **Module 4 — AI-Powered HR Experience & Process Automation**, and "Marketing Automation" is a leftover from an earlier assignment template. | Module 4 is the only module whose name contains "Automation"; it has four sub-features (4.2.1–4.2.4) matching a team-sized scope. | Not stated anywhere. | HR Copilot, workflow automation, decision support, engagement (see `docs/architecture/MODULE4_IMPLEMENTATION_PLAN.md`). |
| I-2 | The instructor wants a **new, fifth module** for HR marketing (employer branding, recruitment campaigns, internal communications). | Phrase taken literally. | Contradicts "the following four major modules"; no features defined. | Team would have to invent requirements; low traceability to the PDF. |
| I-3 | The intended module is the **recruitment-facing part of Module 2** (ATS / employer branding as "marketing" to candidates). | Recruitment marketing is an industry term. | Module 2 is named "Talent Acquisition & Development", not automation. | ATS pipelines, job requisitions, candidate tracking. |
| I-4 | Teams may **choose one** of the four modules. | "No need to implement whole HRM." | The specific name contradicts free choice. | Team choice. |

### Resolution

I-1 (Module 4) was the working hypothesis because it is the only "Automation" module, and it has been **confirmed**. The report should say that the PDF's "Marketing Automation Module" was clarified to mean Module 4, and cite the confirmation.

### Question to send to the instructor / section TA

> In Project #2, the Implementation section says "Implement only Marketing Automation Module", but the system definition lists four modules and none of them is a Marketing Automation module. Should we implement Module 4 (AI-Powered HR Experience & Process Automation), or a different module?

### Scope categories

| Category | Content | Status |
|---|---|---|
| Architecture scope | All four HRM modules + shared platform (identity, audit, notification, integration). | In progress — not affected by RC-001. |
| Confirmed implementation scope | Product name and logo; login page (adapted from Project #1); shared platform (authentication, RBAC, audit, health, application shell); tests of the above; **Module 4 features 4.2.1–4.2.4** (confirmed 2026-11-24). | Implemented in this repository (see REQUIREMENTS.md for per-requirement status). |
| Future work | Modules 1–3 beyond the synthetic read-only fixtures that the shared platform needs (directory of fictional employees, departments). | Architecture only. |

### Decision log

| Date | Decision | By |
|---|---|---|
| 2026-11-24 | RC-001 raised. Shared platform built; Module 4 implementation deferred until confirmation. | Development session |
| 2026-11-24 | Module 4 confirmed as the module to implement; implementation started per MODULE4_IMPLEMENTATION_PLAN.md. | Project team (relaying instructor answer) |

## RC-002 — Backend language

PDF page 3: "Code should be Python or Go." Resolution: backend in **Python 3.12 / FastAPI**. The browser client is TypeScript (React); this is treated as client-side presentation code, not as the "code" the bullet constrains. If the instructor considers the browser client in scope of that bullet, the server-rendered fallback is not planned; flagged here for transparency.

## RC-003 — Login page "adapted from Project #1"

PDF page 3: "You can adapt your Login Page that was implemented in Project #1." Project #1 (Argo CD IAM governance layer, Flask) implemented password + TOTP login with scrypt hashing, lockout, timing-safe unknown-user handling and a hash-chained audit log. PeopleOS adapts the **password hashing, lockout, timing equalisation and audit chain** designs to FastAPI. TOTP MFA is documented as a production recommendation but not ported in the prototype (see ADR-005).

## RC-004 — Benchmark meaning

PDF page 3: "Compare (benchmark) your product with the examples in the market." Interpreted as both (a) a feature/architecture comparison with commercial HRM products using public documentation, and (b) our own measured performance. Competitor performance figures are not public and are not invented.
