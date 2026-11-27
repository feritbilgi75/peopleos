# Market Comparison

PDF p.3: "Compare (benchmark) your product with the examples in the market." Interpretation: RC-004.

**Method.** We took vendor capabilities only from the vendors' own public pages. We accessed all of them on **2026-11-24**. These are vendor claims. We did not verify them independently. Some announced features may still be rolling out. We state no competitor performance, latency or internal architecture, because vendors do not publish them. We did not research Oracle Fusion Cloud HCM in this pass. We leave it out instead of describing it from memory.

The comparison has four separate parts. This keeps proposed design, implemented prototype and measured results apart.

## 1. Commercial products — published capabilities

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| AI assistant | Sana orchestrates agents and "brings people in when review, approval, or judgment is needed" [W1] | Joule: navigational, transactional and informational (document Q&A) patterns [S1][S2] | Bamboo AI (open beta); Ask BambooHR answers routine HR questions [B1][B2] | Bob Companion answers questions from live HR data [H1] | Rippling AI, answers limited to what the user may already see [R1] |
| AI permissions model | Agents work "under the same Workday permissions, approvals, and audit trails" [W2] | Login via SAP IAS [S2] | Users must confirm AI output before decisions [B1] | Managers/HR remain responsible for decisions [H1] | AI inherits the asking user's permissions; proposed actions need explicit confirmation [R1][R2] |
| Workflow / approvals | Agent actions logged with approver [W2] | Transactional tasks such as time off in chat [S2] | Configurable approval workflows (time off, promotions) with reminders [B3] | — (not researched) | Permission-governed automations triggered by schedule, data change or event [R2] |
| Employee experience | Learning via Sana [W1] | Mobile Joule [S3] | eNPS with AI-grouped comment themes [B2] | Surveys with AI theme/sentiment analysis, anonymous option, heatmaps [H2] | — |
| Decision support | Performance/talent agents (announced) [W2] | Performance & Goals agent for managers [S3] | — | AI-drafted review summaries [H1] | — |
| Deployment | SaaS | SaaS | SaaS | SaaS | SaaS |

## 2. PeopleOS — design and implementation status

Module 4 is implemented since RC-001 was resolved. The table shows the design idea and what the code does today.

| Area | Design | Status in the prototype | Where |
|---|---|---|---|
| AI assistant | Copilot behind an `LLMProvider` port. The default provider is deterministic. Authorization comes **before** retrieval. Answers cite policy chunks. | Implemented. The optional LLM adapter is off by default and tested only with a fake transport. | MODULE4_IMPLEMENTATION_PLAN.md |
| AI permissions | The same idea the vendors describe: the assistant inherits the user's permissions. We enforce it in plain code outside the model. | Implemented. | ADR-011 |
| Workflows | Data-defined state machine, outbox, idempotency and a **pessimistic row lock**. The lock makes concurrent decisions wait. A second approval gets 409. | Implemented. `instance(for_update=True)` in `workflows/repository.py`. Test: `test_workflow_concurrency.py`. | ADR-006, BEHAVIOR_VIEWS §4–6 |
| Engagement | Anonymous responses with no link to the user. Results for groups under 5 respondents are suppressed (k ≥ 5). | Implemented. | QAS-PRIV-2 |
| Decision support | Simple, explainable weighted scoring. A human must review every recommendation. | Implemented. Recommendations stay proposals until a person accepts or dismisses them. | ADR-007 |
| Deployment | Self-hostable (Compose or Kubernetes) as well as SaaS. | Compose file exists. We did not run it in the session that wrote it. Kubernetes is design only. | ALLOCATION_VIEWS |

**Differentiators we can argue from the design.** These are not claims of superiority.

- Self-hostable deployment with an AI layer that does not depend on one provider. The customer chooses or disables the LLM.
- A tamper-evident audit chain that auditors can verify from the UI.
- Module boundaries that are clear and enforced by tests.

**Where commercial products are far ahead:**

- breadth (payroll in many countries, ATS, learning, analytics);
- certifications;
- scale;
- mobile apps;
- the integration ecosystem;
- AI agents that run in production.

## 3. PeopleOS — actually implemented (this prototype)

**Shared platform:**

- sign-in with lockout and rate limiting;
- server-side sessions;
- access control based on role and relationship;
- hash-chained audit with a verification page in the UI;
- a directory over a synthetic Core HR adapter;
- a module catalogue;
- health checks and metrics.

**Module 4** (RC-001 resolved):

- An HR assistant. It answers from the asker's own record and a versioned handbook, with citations. It refuses questions about other people.
- A configurable approval-workflow engine with a notification inbox that uses the outbox.
- Explainable skill matching with mandatory human review.
- Anonymous surveys with k = 5 suppression, recognition and lexicon-based sentiment.

These are small versions of the same feature families that the products above offer. The comparable families are the Workday, SAP and Rippling assistants, approval flows and engagement surveys.

The differences are as follows:

- The PeopleOS assistant is rule-based by default, not a generative model.
- Its skills data is synthetic.
- It has no integrations.

The differences we can show are in the controls:

- Authorization happens before retrieval.
- Every answer cites its sources.
- Recommendations cannot change HR records on their own.

## 4. PeopleOS — measured performance

See [PERFORMANCE_RESULTS.md](PERFORMANCE_RESULTS.md). These numbers describe only our prototype on one laptop. They are **not comparable** to any vendor. No vendor publishes equivalent figures, and the workloads differ.

## Sources (accessed 2026-11-24)

- [W1] Workday — Sana: https://www.workday.com/en-us/ai-agents/sana.html
- [W2] Workday newsroom, "Workday's Trusted Agent Platform…" (2026-10-13): https://newsroom.workday.com/2026-10-13-Workdays-Trusted-Agent-Platform-Now-Delivers-Headless-Access-to-HR-and-Finance,-Letting-Customers-Build-and-Run-Lawful-AI-Agents ; "Workday Launches Autopilot Agents…" (2026-10-13): https://newsroom.workday.com/2026-10-13-Workday-Launches-Autopilot-Agents-That-Get-Real-Work-Done-Across-HR,-Finance,-and-IT
- [S1] SAP — SuccessFactors solutions, Joule: https://www.sap.com/products/hcm/successfactors-solutions-joule.html
- [S2] SAP Learning — Utilizing Joule in SAP SuccessFactors: https://learning.sap.com/courses/sap-successfactors-employee-central-core-administration/utilizing-joule-in-sap-successfactors
- [S3] SAP Community — What's new with Joule and Joule Agents, 2H 2025: https://community.sap.com/t5/human-capital-management-blog-posts-by-sap/what-s-new-with-sap-business-ai-joule-and-joule-agents-in-the-sap/ba-p/14257508
- [B1] BambooHR Help — Bamboo AI features: https://help.bamboohr.com/s/article/1814975
- [B2] BambooHR Help — AI Security & Compliance FAQ: https://help.bamboohr.com/s/article/1881521
- [B3] BambooHR — Employee experience: https://www.bamboohr.com/platform/employee-experience/
- [H1] HiBob — Practical AI software for HR: https://www.hibob.com/platform/core/ai/
- [H2] HiBob — Driving team change with Bob's surveys: https://www.hibob.com/blog/surveys-driving-team-change/
- [R1] Rippling — Rippling AI: https://www.rippling.com/platform/ai
- [R2] Rippling — Permissions: https://www.rippling.com/platform/permissions ; Automations: https://www.rippling.com/en-IE/platform/automations
