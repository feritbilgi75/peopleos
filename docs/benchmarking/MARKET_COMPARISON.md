# Market Comparison

PDF p.3: "Compare (benchmark) your product with the examples in the market." Interpretation: RC-004.

**Method.** Vendor capabilities are taken only from the vendors' own public pages (all accessed **2026-11-24**). They are vendor claims, not independently verified, and several announced features may still be rolling out. No competitor performance, latency or internal architecture is stated, because none is published. Oracle Fusion Cloud HCM was not researched in this pass and is omitted rather than described from memory.

The comparison is kept in four separate parts so that proposed design, implemented prototype and measured results are never mixed.

## 1. Commercial products — published capabilities

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| AI assistant | Sana orchestrates agents and "brings people in when review, approval, or judgment is needed" [W1] | Joule: navigational, transactional and informational (document Q&A) patterns [S1][S2] | Bamboo AI (open beta); Ask BambooHR answers routine HR questions [B1][B2] | Bob Companion answers questions from live HR data [H1] | Rippling AI, answers limited to what the user may already see [R1] |
| AI permissions model | Agents work "under the same Workday permissions, approvals, and audit trails" [W2] | Login via SAP IAS [S2] | Users must confirm AI output before decisions [B1] | Managers/HR remain responsible for decisions [H1] | AI inherits the asking user's permissions; proposed actions need explicit confirmation [R1][R2] |
| Workflow / approvals | Agent actions logged with approver [W2] | Transactional tasks such as time off in chat [S2] | Configurable approval workflows (time off, promotions) with reminders [B3] | — (not researched) | Permission-governed automations triggered by schedule, data change or event [R2] |
| Employee experience | Learning via Sana [W1] | Mobile Joule [S3] | eNPS with AI-grouped comment themes [B2] | Surveys with AI theme/sentiment analysis, anonymous option, heatmaps [H2] | — |
| Decision support | Performance/talent agents (announced) [W2] | Performance & Goals agent for managers [S3] | — | AI-drafted review summaries [H1] | — |
| Deployment | SaaS | SaaS | SaaS | SaaS | SaaS |

## 2. PeopleOS — proposed architecture (not all implemented)

| Area | Design | Where |
|---|---|---|
| AI assistant | Copilot behind an `LLMProvider` port; deterministic provider default; authorization **before** retrieval, answers cite policy chunks | MODULE4_IMPLEMENTATION_PLAN.md |
| AI permissions | Same principle the vendors describe (assistant inherits user permissions), enforced in deterministic code outside the model | ADR-011 |
| Workflows | Data-defined state machine, outbox, idempotency, optimistic concurrency | ADR-006, BEHAVIOR_VIEWS §4–6 |
| Engagement | Anonymous responses without user link, k ≥ 5 aggregation | QAS-PRIV-2 |
| Decision support | Deterministic, explainable weighted scoring, mandatory human review | ADR-007 |
| Deployment | Self-hostable (Compose / Kubernetes) as well as SaaS | ALLOCATION_VIEWS |

**Differentiators we can argue on design grounds (not superiority claims):** self-hostable deployment with a provider-independent AI layer (customer chooses or disables the LLM); a tamper-evident audit chain that auditors can verify from the UI; explicit, test-enforced module boundaries.

**Where commercial products are far ahead:** breadth (payroll in many countries, ATS, learning, analytics), certifications, scale, mobile apps, integrations ecosystem, actual AI agents in production.

## 3. PeopleOS — actually implemented (this prototype)

Shared platform: sign-in with lockout/rate limiting, server-side sessions, role + relationship-based access control, hash-chained audit with verification UI, directory over a synthetic Core HR adapter, module catalogue, health/metrics.

Module 4 (confirmed RC-001): an HR assistant that answers from the asker's own record and a versioned handbook with citations, and refuses questions about other people; a configurable approval-workflow engine with an outbox-backed notification inbox; explainable skill matching with mandatory human review; anonymous surveys with k = 5 suppression, recognition and lexicon sentiment.

Compared with the products above, these are small versions of the same feature families (Workday/SAP/Rippling assistants, approval flows, engagement surveys). PeopleOS's assistant is rule-based by default rather than a generative model, its skills data is synthetic, and it has no integrations. The differences we can show are in the controls: authorization happens before retrieval, every answer cites its sources, and recommendations cannot change HR records on their own.

## 4. PeopleOS — measured performance

See [PERFORMANCE_RESULTS.md](PERFORMANCE_RESULTS.md). These numbers describe only our prototype on one laptop and are **not comparable** to any vendor (no vendor publishes equivalent figures, and workloads differ).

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
