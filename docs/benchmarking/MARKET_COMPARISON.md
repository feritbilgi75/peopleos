# Market Comparison

PDF p.3: "Compare (benchmark) your product with the examples in the market." Interpretation: RC-004.

**Method.** We took vendor capabilities only from the vendors' own public pages (product pages, documentation, newsroom posts and vendor blogs). These are **vendor claims**. We did not verify them independently. Some announced features may still be rolling out. We state no competitor performance, latency, price, customer count or internal architecture, because vendors do not publish comparable figures. Numbers that appear in a cell are quoted from the vendor page named in that cell.

**Access dates.** Each source in the list at the end has its own access date.

- Sources dated **2026-12-10** were read again on that day for this extension (Modules 1 to 3, and the cells that were open).
- Sources dated **2026-11-24** are the first pass (the Module 4 area). We did not read them again, so they keep the old date.

**How to read a cell.**

- A code such as [W4] points to the source list.
- "Not found on pages read" means we read the page named and it does not mention the feature. It does **not** mean the vendor lacks the feature. We did not search the vendor's other pages for it.
- "Could not verify" means we could not read the page. The reason is in the cell.
- We list Oracle Fusion Cloud HCM nowhere. We did not research it, so we leave it out instead of describing it from memory.

**Pages we could not read on 2026-12-10.**

- `www.sap.com` product pages (several URLs and regional variants) returned HTTP 403 to our fetch tool. This includes [S1], which we read on 2026-11-24.
- `community.sap.com` returned HTTP 403, including [S3], which we read on 2026-11-24.
- `help.sap.com` returned only the page title (it needs JavaScript).
- Because of this, our SAP column is thinner than the others. Where a SAP claim depended on a blocked page, the cell says "could not verify".

The comparison has separate parts. This keeps vendor claims, proposed design, implemented prototype and measured results apart.

## 1. Commercial products — published capabilities in the Module 4 area (AI, workflow, engagement)

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| AI assistant | Sana orchestrates agents and "brings people in when review, approval, or judgment is needed" [W1] | Joule: navigational, transactional and informational (document Q&A) patterns [S1][S2] | Bamboo AI (open beta); Ask BambooHR answers routine HR questions [B1][B2] | Bob Companion answers questions from live HR data [H1] | Rippling AI, answers limited to what the user may already see [R1] |
| AI permissions model | Agents work "under the same Workday permissions, approvals, and audit trails" [W2] | Login via SAP IAS [S2] | Users must confirm AI output before decisions [B1] | Managers/HR remain responsible for decisions [H1] | AI inherits the asking user's permissions; proposed actions need explicit confirmation [R1][R2] |
| Workflow / approvals | Agent actions logged with approver [W2] | Transactional tasks such as time off in chat [S2] | Configurable approval workflows (time off, promotions) with reminders [B3] | Lifecycle-triggered workflows, multi-step approval paths, no-code configuration, conditional logic and branching [H5] | Permission-governed automations triggered by schedule, data change or event [R2] |
| Employee experience | Learning via Sana [W1]; Peakon Employee Voice uses sentiment and engagement signals [W15] | Mobile Joule [S3] | eNPS with AI-grouped comment themes [B2] | Surveys with AI theme/sentiment analysis, anonymous option, heatmaps [H2] | Pulse and engagement surveys: anonymous responses, AI sentiment summaries, heat maps, surveys triggered by lifecycle events, manager access by role; eNPS is not named on the page [R4] |
| Decision support | Performance/talent agents (announced) [W2] | Performance & Goals agent for managers [S3] | Bamboo AI flags risks such as burnout or turnover "with recommended next steps"; users should review the output [B11] | AI-drafted review summaries [H1] | Not found on pages read [R17] |
| Deployment | SaaS | SaaS | SaaS | SaaS | SaaS |

## 2. PeopleOS — design and implementation status in the Module 4 area

All four HRM modules are implemented in the prototype (the updated handout says "Implement the whole HRM."). This table covers the **Module 4 area** only, to match section 1. Sections 3 to 5 cover Modules 1 to 3. The table shows the design idea and what the code does today.

| Area | Design | Status in the prototype | Where |
|---|---|---|---|
| AI assistant | Copilot behind an `LLMProvider` port. The default provider is deterministic and rule-based. Authorization comes **before** retrieval. Answers cite policy chunks. | Implemented. The optional LLM adapter is off by default; it is proved on every test run against a fake OpenAI-compatible server and was tried once on a local model (11 Dec 2026). No other language model has been evaluated. Policy retrieval is lexical (BM25), not semantic. For benefits it lists the asker's own active enrolments (port `BenefitsDirectory`) and quotes the policy text; it reads no payslips, cannot book leave and cannot enrol anyone. Turkish questions get Turkish answers around the English policy excerpts; the keyword rules are conservative. | MODULE4_IMPLEMENTATION_PLAN.md |
| AI permissions | The same idea the vendors describe: the assistant inherits the user's permissions. We enforce it in plain code outside the model. | Implemented. | ADR-011 |
| Workflows | Data-defined state machine, outbox, idempotency and a **pessimistic row lock**. The lock makes concurrent decisions wait. A second approval gets 409. | Partial. Leave, document, onboarding and general requests work, with multi-step approvals and a form-based builder. Document processing and cross-department processes (FR-WORKFLOW-012/013) are not built. An approved leave request cannot be cancelled. Notifications are in-app only. | ADR-006, BEHAVIOR_VIEWS §4–6; `test_workflow_concurrency.py` |
| Engagement | Anonymous responses with no link to the user. Results for groups under 5 respondents are suppressed (k ≥ 5). | Implemented. Anonymity does not protect against a database insider (T27). Sentiment is lexicon-based. | QAS-PRIV-2 |
| Decision support | Simple, explainable weighted scoring. A human must review every recommendation. | Partial. Skill-gap analysis, training suggestions and role matching are built. Recruitment recommendations and workforce allocation (FR-DECISION-007/008) are not. Recommendations stay proposals until a person accepts or dismisses them. | ADR-007 |
| Deployment | Self-hostable (Compose or Kubernetes) as well as SaaS. | Compose file exists. The Docker smoke test of our CI passed on 27 Nov 2026, before Modules 1–3 were added. We have not run it on our own machines. Kubernetes is design only. | ALLOCATION_VIEWS |

## 3. Module 1 (Core HR) — vendors and PeopleOS

### 3.1 Commercial products — published capabilities

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| HRIS and org structure | Core HR for "global HR transactions"; Organizational Management is framed around restructuring; org charts are not named on the page [W3][W4] | Employee Central: Foundation Objects "store the company's organization, pay, and job structures"; workflows can route by position [S4] | Employee records with document management and an org chart that gives "a clear view of your company's structure" [B12] | Core: "people data, organizational structure, and everyday HR operations", plus job architecture [H4] | One employee database [R5]; the Global HRIS page describes "one, dynamically updated org chart" [R6] |
| Time and leave | "Track time on any device", smart scheduling, and time-off management with automated approvals [W5] | Time off, deployed in "over 150 countries" (a 2022 vendor claim); Time Tracking with mobile clock-in and anomaly alerts [S10] | PTO requests, approvals and policies; time tracking with overtime calculation and several clock-in options [B5] | Leave management is part of Core (PTO and sick-leave policies); Time and Attendance is a paid add-on with clock-in/out and timesheets [H14] | Time and Attendance with mobile, web or device clock-in, job costing and overtime alerts; PTO policies and accruals are not described on the page [R7] |
| Payroll and benefits | Payroll across "180+ countries" through native and partner systems (vendor claim); benefits "in one place" [W6][W4] | "includes benefit and payroll capabilities in the suite" [S4]; "core HR and Payroll modules" [S13]. Country coverage: could not verify (sap.com blocked) | US payroll with federal, state and local taxes; UK, Australia and New Zealand through integrations; 401(k). Benefits administration for US employees, carrier connections, COBRA through a partner [B6][B14] | UK payroll ("HMRC recognised") and US payroll; benefits administration is part of US payroll [H6][H15] | Payroll that calculates and files taxes; Global Payroll and Employer of Record pages are linked, countries are not stated on the page; open-enrollment tooling [R8][R9] |
| Self-service and mobile | Self-service experience; a mobile app (store links on the page) for time off, payslips, learning and manager approvals [W4][W17] | Role-based employee self-service for personal data [S4]; mobile clock-in for Time Tracking [S10]. General mobile app: could not verify (SAP Help not readable) | Employees update their own data [B12]; a mobile app for time off and time tracking [B5] | Role-based self-service, "Mobile-first workflows" and Bob app store links [H4][H3] | Self-service "from requesting PTO to viewing pay stubs" [R5]; a mobile time clock for iOS and Android [R7] |

### 3.2 PeopleOS — what the code does (all data fictional)

| Capability | What the code does | Known limits | Where |
|---|---|---|---|
| HRIS and org structure | Hire, edit with job history, contracts, qualifications, personnel documents and termination. Department tree, positions with budgeted FTE, reporting lines with loop checks, headcount per department. The org chart shows one person's manager chain and direct reports. Module 4 approval routing follows a changed reporting line. | The org chart is per person, not a whole-company chart. Documents are stored in the database (2 MB per file, 25 files and 25 MB per person) with no virus scan. | `core_hr/hris`, `core_hr/org`; FR-HRIS-001..008, FR-ORG-001..008 |
| Time and leave | Clock in/out or manual hours, weekly timesheets with overtime above 45 hours and manager approval, absences, flexible-work requests, an append-only leave ledger and a yearly entitlement run. Approved Module 4 leave books the ledger. | No public holiday calendar (Monday to Friday). Payroll reads no time data. Leave requests and approval stay in Module 4 on purpose. The ledger race test needs PostgreSQL (partial). | `core_hr/attendance`; FR-TIME-001..008 |
| Payroll and benefits | Pay changes with effective dates, bonuses, deductions, benefit plans and enrolment, monthly runs in ten fixed steps, approval by a second person, payslips, a statutory summary. Pay values never reach logs or audit rows. | Rates and brackets are fictional constants, so it is not a legal payroll engine. Overtime, part-month pay and cuts for unpaid absence exist since 10 Dec 2026, with fictional rates (FR-PAY-009). One country only. Bonuses and deductions cannot be edited. | `core_hr/payroll`; FR-PAY-001..009 |
| Self-service and mobile | "My HR" page, own time, payslips, documents, a bank-change request that HR approves, "My team" for managers. | Responsive, installable web client (an e2e spec checks sideways scroll and 44 px touch targets at 390 px, FR-ESS-008). A service worker keeps the app shell only, so the app opens without a network and offers "Update available" (FR-ESS-010); it never stores an API answer, so there is **no offline reading or writing** of HR data. There is **no native mobile app**. A change of name or work e-mail is approved by HR (FR-ESS-009). | `core_hr/ess`, `frontend/public/sw.js`; FR-ESS-001..010 |

## 4. Module 2 (Talent) — vendors and PeopleOS

### 4.1 Commercial products — published capabilities

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| ATS (recruiting) | "AI-driven recommendations" for candidate review, automatic scheduling of multi-person interviews, pipeline visibility, matching employees to internal jobs [W7] | Recruiting is one of the suite's pillars [S13]; skills reach recruiting through the talent intelligence hub [S8]; generative AI for job descriptions (2023) [S11]. Feature detail: could not verify (sap.com blocked) | Job posting to boards, collaborative candidate review, interview scheduling, offer templates with e-signature, automatic data transfer to the employee record; AI is not mentioned on the page [B7] | Customizable pipelines, candidate self-scheduling, "AI-powered CV matching" with "evidence behind every score"; humans make the hiring decision [H7] | Posting to many boards, AI application review, interview self-booking, and "signing an offer triggers onboarding" [R10] |
| Onboarding and offboarding | Onboarding Plans start once an offer is accepted; offboarding is not mentioned on the page [W11] | One solution for "pre day-one, onboarding, cross-boarding, offboarding, and rehire"; the page gives no offboarding workflow detail [S5] | Customizable onboarding checklists, e-signature paperwork, and "offboarding workflows" [B8] | Lifecycle-triggered onboarding workflows [H5]; offboarding flows with equipment tracking and automatic access removal on the last day [H16] | Onboarding automated "from offer letters to device shipping" [R5]; vendor IT blog: offboarding events cascade once the last day is set, app access is cut, devices can be wiped [R16] |
| Performance and goals | Sana Coach "drafts data-backed reviews, feedback, check-ins, goals"; calibration is not mentioned on the page [W9] | Performance management is a pillar of the suite [S13]; AI help with 360-degree reviews announced for 2H 2024 [S8] | Review cycles, goals, 360 feedback (self, manager, peer, skip-level); calibration is not mentioned [B9] | Review cycles, goals and OKRs, 360 reviews, calibration with a 9-box grid [H12] | Review cycles, goals, 360 feedback, calibration with 9-box grids [R11] |
| Learning | AI-built "individualized learning paths", authoring tools, compliance assignments with audit trails [W10] | "Learning and development" is a pillar [S13]; AI learning recommendations (2023) [S11] | Compliance training library (course count depends on plan), bulk assignment, completion tracking [B13]. A general learning platform: not found on pages read | Courses from PDFs, video or SCORM, learning paths by role, skills-based suggestions [H13] | "80,000+ pre-built courses from our partner Go1" (vendor claim), custom courses, automatic assignment, completion tracking [R12] |
| Career and succession | Succession tools help "develop high-potential individuals before key positions become vacant"; skills-based talent mobility [W9][W8] | Career and Talent Development with "AI-assisted recommendations for career growth" [S8]; the Career Worksheet and Opportunity Marketplace use skills from the talent intelligence hub, and Succession is named as a module [S14] | Not found on pages read [B9][B4] | Succession planning with "AI-suggested successor by skill match" and readiness and retention-risk tracking [H12]; career growth through skills and "personalized insights" [H11][H8] | Succession is not mentioned on the page; only "internal mobility" and "promotion trends" appear [R11] |

### 4.2 PeopleOS — what the code does (all data fictional)

| Capability | What the code does | Known limits | Where |
|---|---|---|---|
| ATS (recruiting) | Requisitions with skills and keywords, HR approval (nobody approves their own), candidate profiles with CVs (typed text, or an uploaded .txt or text-based .pdf file whose text is extracted, FR-ATS-002a), keyword screening with a score and the exact terms behind it (protected attributes excluded), pipeline stages with history, interviews with a panel and structured feedback, a hire decision that starts onboarding and locks the requisition. | CV files: .txt and text-based .pdf only (2 MB, 20 pages; scanned PDFs are refused because there is no OCR; no .docx), with no layout or field parsing, only text for keyword screening. No job-board posting, calendar integration, offer letters or e-signature (the prototype has no integrations). HR erases candidate data by hand after the retention date; no job does it (FR-ATS-009). | `talent/recruiting`; FR-ATS-001..009, FR-ATS-002a |
| Onboarding and offboarding | Checklist templates with versions, onboarding and offboarding cases, approval by a second HR user, tasks for HR, manager, other departments and the person, document status tracking, files attached to tasks and documents (PDF, TXT, PNG, JPG, 2 MB). Approval creates or ends the employee in Module 1 in one transaction. Overdue tasks send one notice. Access grants and revokes go through an access provisioner port: records by default, or a signed webhook (HMAC-SHA256, idempotency key, retries with back-off, HR can retry) to one operator-set URL; a leaver's PeopleOS sign-in is closed by the code. | The webhook is off by default and no real IT system was connected, so by default access grants are records that a person confirms. Uploaded case files are not scanned for malware. Approval is a step inside Module 2 and does not use the Module 4 workflow engine. | `talent/lifecycle`; FR-LIFE-001..015 |
| Performance and goals | Review cycles with fixed phases, a goal tree (objectives, key results, KPIs) with progress roll-up, self and manager reviews, HR calibration and release, anonymous 360 feedback (summary hidden below 5 answers), continuous feedback and recognition. | No job reminds people of late reviews. 360 anonymity does not hold against a database administrator, and comments can reveal their writer. The requirement list has no 9-box grid. | `talent/performance`; FR-PERF-001..009 |
| Learning | Course catalogue and programs, enrolment, pass or fail that can raise a skill level, skill self-ratings and manager assessments, skill gaps against a career step, explained learning suggestions, certifications with expiry reminders. | A course is a catalogue entry with no content and no link to a learning platform. | `talent/learning`; FR-LEARN-001..009 |
| Career and succession | Career paths as ordered steps with required skills, a target step with a readiness view, internal openings and applications, rule-based high-potential suggestions with reasons, manager nominations that HR confirms, succession plans with ranked successors. Potential and succession data never reach employees. | An internal hire sends an `employee.moved` event but does not change the Module 1 record (FR-CAREER-005, partial). High-potential suggestions are rules, not a model. | `talent/career`; FR-CAREER-001..009 |

## 5. Module 3 (People analytics) — vendors and PeopleOS

### 5.1 Commercial products — published capabilities

| Capability | Workday | SAP SuccessFactors | BambooHR | HiBob | Rippling |
|---|---|---|---|---|---|
| Analytics dashboard | Insights "delivered through reports, dashboards, alerts, scenarios, briefs"; Augmented Analytics "monitors and surfaces workforce trends" [W13][W18] | Dashboards and tiles that can include Workforce Analytics data; Story Reports built on SAP Analytics Cloud are "the preferred reporting solution" [S7] | Built-in and customizable reports, your own dashboards and visualizations, AI-powered peer-group benchmarks [B10]; Bamboo AI turns questions into charts and reports [B11] | "Configurable dashboard views", and AI features such as InsightsIQ for real-time analytics [H10] | Reports and dashboards (charts, pivot tables, calculated fields) over Rippling and third-party data; AI builds them from a description [R14] |
| Workforce planning and forecasting | Adaptive from Workday: headcount planning with "driver-based assumptions to model hiring, transfers, and attrition"; the page names no forecasting method [W16] | The suite has "modules for workforce planning and people analytics" [S13]. Detail: could not verify (sap.com and help.sap.com not readable) | Not found on pages read. The reporting page only mentions using benchmarks to "proactively shape your workforce strategy" [B10] | Workforce planning with live headcount and open roles, position management, "Cost and structure forecasting" and a budget view [H9] | Headcount planning with an approval chain for planned and off-plan hires and compensation bands; forecasting is named once in the FAQ and not described [R13] |
| Attrition prediction | Peakon Employee Voice: "Leverage AI to forecast the risk of employee turnover" from sentiment, engagement and HR data; the model is not described [W15] | People Intelligence: AI-enabled applications can help "identify employees at risk of attrition" (2025-09-23 article); the model is not described [S12] | Bamboo AI can "Spot risks like burnout or turnover early"; method not described [B11] | An attrition risk indicator: a colour-coded, rule-based score from indicators such as manager change and time since the last pay rise; the vendor says it "cannot reflect an individual's mindset" (blog) [H17] | Not found on pages read [R14][R17] |
| Skills intelligence | Skills Cloud: AI "automatically infers relationships between skills"; "Gap and Match Scores" [W12] | Talent intelligence hub: an "AI-driven framework" that integrates skills data; machine learning recommends skills to employees; skill-gap feature not described [S6][S9] | Not mentioned on the AI page read [B11] | Skills catalog with AI skill generator and "Organization-wide skills gap detection" [H11] | Not found on pages read [R3][R17] |
| Scenario analysis | Decision Intelligence can "model scenarios"; org modelling in a sandbox; what-if runs on staffing and pay in planning [W13][W14][W16] | Could not verify. SAP's page on attrition simulation returned HTTP 403, and the People Intelligence article read does not mention what-if [S12] | Not mentioned [B10][B11] | "Compare scenarios side by side" and a sandbox for headcount simulations [H9] | Scenario modelling is not mentioned on the headcount page [R13] |

### 5.2 PeopleOS — what the code does (all data fictional)

| Capability | What the code does | Known limits | Where |
|---|---|---|---|
| Analytics dashboard | Twelve workforce indicators built from Modules 1, 2 and 4 through ports, each with a monthly trend and the change against 12 months ago. Values from fewer than 5 people are hidden, with protection against difference attacks. Scope follows the role. HR can freeze month-end values. Output per FTE: HR enters work output (for example revenue or tickets) by hand per month and department, and the dashboard divides it by the FTE, with a breakdown by department and the same small-group hiding. | Most API tests run on synthetic port fakes. Dashboard speed is **not measured** (the target is open). The output is typed in by HR, not read from a business system, and the seeded values are fictional. Goal attainment and the average review rating are labelled "indicator of effort and results", not output. No public holidays in absenteeism. | `analytics/dashboard`; FR-DASH-001..010; ADR-012 |
| Workforce planning and forecasting | Headcount forecasts with two methods (moving average and Holt's linear trend, chosen by holdout error), staffing gap and capacity. | Forecasts run on seeded, synthetic history. Saving the same forecast twice returns the first run (FR-FORECAST-009). | `analytics/planning` |
| Attrition prediction | A logistic regression written in pure Python, trained on job-related features only (protected attributes excluded), with test AUC shown. Scores are explained, are visible to the HR administrator only, every view is audited, and a human records a decision on each score. A weak model cannot be activated. | It learns from **synthetic data** and claims no real accuracy. No group fairness metric is computed (FR-ATTR-009, partial). Training is capped at 8,000 rows. "One training at a time" is a lock in one process. | `analytics/attrition`; FR-ATTR-001..009 |
| Skills intelligence | Skill supply per department and skill, gaps against targets, role coverage, and for one employee the best roles, missing skills and courses that close the gaps. Small groups are hidden. | Skills come from Module 2 ratings, assessments and course results. The requirement list has no automatic skill inference. Role matching at 5,000 employees takes about 1.1 to 1.4 s against a 300 ms target (not met, one measurement). | `analytics/skills`; FR-SKILL-001..009 |
| Scenario analysis | A 12-month simulation with hiring, restructuring and pay-raise levers. Every result states its assumptions. HR saves, reopens and compares 2 to 4 scenarios side by side. Scenarios need cost rights. | A pay-grade raise does not cover hires made by the plan. Inputs are synthetic. | `analytics/planning`; FR-SCEN-001..009 |

## 6. PeopleOS — actually implemented (this prototype)

**Shared platform:**

- sign-in with lockout and rate limiting;
- server-side sessions;
- access control based on role and relationship;
- hash-chained audit with a verification page in the UI;
- a directory over the Core HR tables;
- a module catalogue;
- health checks and metrics.

**Modules 1 to 3** (built on 2026-11-28, one vertical slice for each PDF item): the capabilities in sections 3.2, 4.2 and 5.2.

**Module 4** (built on 2026-11-24):

- An HR assistant. It answers from the asker's own record and a versioned handbook, with citations. It refuses questions about other people.
- A configurable approval-workflow engine with a notification inbox that uses the outbox.
- Explainable skill matching with mandatory human review.
- Anonymous surveys with k = 5 suppression, recognition and lexicon-based sentiment.

**Known limits that apply across the product** (source: `README.md`, `PROJECT_STATUS.md`, `docs/requirements/REQUIREMENTS.md`):

- All data is fictional (company "Corvane Industries") and comes from the seed. The attrition model learns from synthetic data.
- Payroll rates and brackets are fictional. It is not a legal payroll engine.
- The assistant is rule-based by default, not a generative model.
- There is no native mobile app, and no integrations. Notifications are in-app only.
- There is no MFA. The login rate limiter and the Copilot rate limit work in one process only.
- We hold no certifications. Scale has been tested only on one laptop, and only for the platform and Module 4 (section 7).

These modules are small versions of the same feature families that the products above offer. The comparable families are HRIS, time and leave, payroll, recruiting, onboarding, reviews, learning, succession, analytics, forecasting and assistants. The differences we can show are in the controls:

- Authorization happens before retrieval.
- Every assistant answer cites its sources.
- Recommendations and risk scores cannot change HR records on their own. A person reviews them.
- Small groups are hidden in the dashboard, surveys, skill views and 360 summaries.

## 7. PeopleOS — measured performance

See [PERFORMANCE_RESULTS.md](PERFORMANCE_RESULTS.md). These numbers describe only our prototype on one laptop. They are **not comparable** to any vendor. No vendor publishes equivalent figures, and the workloads differ.

## 8. Where PeopleOS is strong and where it is weak

This is a summary of sections 1 to 7. It does not claim that PeopleOS is better than any product.

**Where PeopleOS is relatively strong**

- **One prototype covers every PDF item.** Core HR, talent, analytics and the AI-powered experience share one permission model, one audit log and one data-ownership rule. The vendors also cover these areas, at much larger scale.
- **Explainability and human review are the default.** Screening scores, role matches, learning suggestions and attrition scores show their parts, and a person decides. Individual attrition scores are limited to the HR administrator and every view is audited. Vendor pages describe AI output that people should confirm [B1][H1][R1], but they do not publish model details either.
- **Privacy rules are enforced in code.** Groups under 5 people are hidden in the dashboard, skill views, surveys and 360 summaries.
- **The audit chain can be verified from the UI.** It detects tampering. It cannot prevent it, and it has no external anchor.
- **Deployment is self-hostable, and the language model is optional.** The customer can switch it off.
- **Module boundaries are checked by tests.** The architecture tests enforce them.

**Where PeopleOS is weak or behind**

- **The data and the models are synthetic.** The attrition model makes no accuracy claim. A vendor product runs on real customer data.
- **Payroll is a sketch.** Rates are fictional, one country is covered, and part-month pay, overtime pay and unpaid-absence cuts exist only with fictional rates. Workday, Rippling and BambooHR describe tax filing and payroll across countries or through partners [W6][R8][B6].
- **Breadth inside each area is smaller.** We do not have job-board posting, offer letters, e-signature, learning content or an LMS link, OCR or .docx CV parsing, public holiday calendars, a 9-box grid, or calendar integrations and a connected IT system (the access webhook exists but is off by default and nothing is connected). Several vendors list these [B7][H7][R10][R12][H12]. (The requirement list has no 9-box grid.)
- **No native mobile app and no offline data.** The portal is a responsive, installable web page whose service worker keeps the app shell only. Workday, BambooHR, HiBob and Rippling point to mobile apps [W17][B5][H4][R7].
- **The assistant is rule-based.** The vendor assistants are generative and orchestrate agents [W1][S1][B1][H1][R1]. Ours has not been tested with a real model.
- **Scale and speed are mostly unmeasured.** The load test covers the platform and Module 4 only. Dashboard speed is not measured, and role matching misses its target at 5,000 employees. We hold no certifications.
- **Some vendor features have no counterpart in PeopleOS.** Examples are skills inference from data, Workday-style org modelling in a sandbox, and combined financial and headcount planning [W12][W14][W16].
- **The comparison itself is limited.** It rests on vendor pages. SAP pages could not be read, so the SAP column is the weakest. "Not found on pages read" is not proof that a feature is absent.

## Sources

### Accessed 2026-12-10

Workday

- [W3] Workday — Human capital management: https://www.workday.com/en-us/products/human-capital-management.html
- [W4] Workday — Human resource management: https://www.workday.com/en-us/products/human-resource-management.html
- [W5] Workday — Workforce management: https://www.workday.com/en-us/products/workforce-management.html
- [W6] Workday — Payroll: https://www.workday.com/en-us/products/payroll.html
- [W7] Workday — Talent acquisition: https://www.workday.com/en-us/products/talent-management/talent-acquisition.html
- [W8] Workday — Talent management: https://www.workday.com/en-us/products/talent-management.html
- [W9] Workday — Talent optimization: https://www.workday.com/en-us/products/talent-management/talent-optimization.html
- [W10] Workday — Learning: https://www.workday.com/en-us/products/talent-management/learning.html
- [W11] Workday — Onboarding: https://www.workday.com/en-us/products/talent-management/onboarding.html
- [W12] Workday — Skills Cloud: https://www.workday.com/en-us/products/human-resource-management/skills-cloud.html
- [W13] Workday — Analytics and reporting: https://www.workday.com/en-us/ai-platform/analytics-reporting.html
- [W14] Workday — Organizational development agent: https://www.workday.com/en-us/ai-agents/hr/organizational-development.html
- [W15] Workday — Peakon Employee Voice, employee retention: https://www.workday.com/en-us/products/employee-voice/employee-retention.html
- [W16] Workday — Adaptive workforce planning: https://www.workday.com/en-us/products/adaptive-planning/workforce-planning/overview.html
- [W17] Workday — Workday mobile: https://www.workday.com/en-us/products/platform-product-extensions/workday-mobile.html
- [W18] Workday — Augmented analytics: https://www.workday.com/en-us/ai-platform/augmented-analytics-software.html

SAP SuccessFactors

- [S2] SAP Learning — Utilizing Joule in SAP SuccessFactors (read again on this date): https://learning.sap.com/courses/sap-successfactors-employee-central-core-administration/utilizing-joule-in-sap-successfactors
- [S4] SAP Learning — Overview of SAP SuccessFactors Employee Central: https://learning.sap.com/courses/navigating-the-employee-lifecycle-through-sap-successfactors/overview-of-sap-successfactors-employee-central
- [S5] SAP Learning — Overview of SAP SuccessFactors Onboarding: https://learning.sap.com/courses/navigating-the-employee-lifecycle-through-sap-successfactors/overview-of-sap-successfactors-onboarding
- [S6] SAP Learning — Understanding Talent Intelligence Hub: https://learning.sap.com/courses/sap-successfactors-platform-administration/understanding-talent-intelligence-hub_c2203f9f-21e0-4bbc-a53d-f9fa4b78a470
- [S7] SAP Learning — Understanding Reporting in SAP SuccessFactors: https://learning.sap.com/courses/explore-sap-successfactors-solutions/understanding-sap-successfactors-people-analytics_b7729e22-2b27-41fa-93c7-d59421de6575
- [S8] SAP News Center — SAP SuccessFactors delivers new AI-based innovations (2024-11-07): https://news.sap.com/2024/11/sap-successfactors-delivers-ai-hr-innovations-successconnect/
- [S9] SAP News Center — Making skills a reality in your organization (2024-09-04): https://news.sap.com/2024/09/skills-approach-in-your-organization/
- [S10] SAP News Center — SAP's time management suite (2022-09-08): https://news.sap.com/2022/09/sap-industry-leading-time-management-suite/
- [S11] SAP News Center — New AI capabilities across SAP SuccessFactors (2023-10-03): https://news.sap.com/2023/10/new-ai-sap-successfactors-capabilities-ignite-potential/
- [S12] SAP News Center — Future-proofing your business with People Intelligence (2025-09-23): https://news.sap.com/2025/09/future-proofing-your-business-with-people-intelligence/
- [S13] SAP Learning — Summarizing the SAP SuccessFactors history and modules: https://learning.sap.com/courses/sap-successfactors-platform-introduction-academy/summarizing-the-sap-successfactors-history-and-modules_e11f8449-433a-4934-84f3-b6333a765e57
- [S14] SAP Learning — Managing job architecture in SAP SuccessFactors: https://learning.sap.com/courses/sap-successfactors-career-development-planning-and-mentoring-administration/managing-job-architecture-in-sap-successfactors-1

BambooHR

- [B4] BambooHR — Platform overview: https://www.bamboohr.com/platform/
- [B5] BambooHR — Time and attendance: https://www.bamboohr.com/platform/time-and-attendance/
- [B6] BambooHR — Payroll: https://www.bamboohr.com/platform/payroll/
- [B7] BambooHR — Applicant tracking system: https://www.bamboohr.com/platform/applicant-tracking-system/
- [B8] BambooHR — Onboarding: https://www.bamboohr.com/platform/onboarding/
- [B9] BambooHR — Performance management: https://www.bamboohr.com/platform/performance-management/
- [B10] BambooHR — HR data and reporting: https://www.bamboohr.com/platform/hr-data-and-reporting/
- [B11] BambooHR — Bamboo AI: https://www.bamboohr.com/platform/ai
- [B12] BambooHR — Employee records: https://www.bamboohr.com/platform/hr-data-and-reporting/employee-records
- [B13] BambooHR — Compliance training: https://www.bamboohr.com/platform/compliance/compliance-training
- [B14] BambooHR — Benefits administration: https://www.bamboohr.com/platform/benefits-administration/

HiBob

- [H3] HiBob — Platform overview: https://www.hibob.com/platform/
- [H4] HiBob — Core: https://www.hibob.com/platform/core/
- [H5] HiBob — Workflows and automation: https://www.hibob.com/platform/core/automation/
- [H6] HiBob — UK payroll: https://www.hibob.com/platform/payroll/uk/
- [H7] HiBob — Hiring: https://www.hibob.com/platform/talent/hiring/
- [H8] HiBob — Talent: https://www.hibob.com/platform/talent/
- [H9] HiBob — Workforce planning: https://www.hibob.com/platform/planning/workforce-planning/
- [H10] HiBob — Analytics: https://www.hibob.com/platform/core/analytics/
- [H11] HiBob — Skills: https://www.hibob.com/platform/talent/skills/
- [H12] HiBob — Performance management: https://www.hibob.com/platform/talent/performance-management/
- [H13] HiBob — Learning management: https://www.hibob.com/platform/talent/learning-management/
- [H14] HiBob — Time and attendance: https://www.hibob.com/platform/payroll/time-and-attendance/
- [H15] HiBob — Benefits administration: https://www.hibob.com/platform/payroll/benefits-administration/
- [H16] HiBob — Offboarding: https://www.hibob.com/platform/core/offboarding/
- [H17] HiBob blog — Attrition risk indicator (publication date not checked): https://www.hibob.com/blog/attrition-indicator/

Rippling

- [R3] Rippling — Products: https://www.rippling.com/products
- [R4] Rippling — Surveys: https://www.rippling.com/products/hr/surveys
- [R5] Rippling — HRIS: https://www.rippling.com/products/hr/hris
- [R6] Rippling — Global HRIS: https://www.rippling.com/products/global/global-hris
- [R7] Rippling — Time and attendance: https://www.rippling.com/products/hr/time-and-attendance
- [R8] Rippling — Payroll: https://www.rippling.com/payroll
- [R9] Rippling — Benefits administration: https://www.rippling.com/products/hr/benefits
- [R10] Rippling — Recruiting: https://www.rippling.com/products/hr/recruiting
- [R11] Rippling — Performance management: https://www.rippling.com/products/hr/performance-management
- [R12] Rippling — Learning management: https://www.rippling.com/products/hr/lms
- [R13] Rippling — Headcount planning: https://www.rippling.com/products/hr/headcount-planning
- [R14] Rippling — Analytics: https://www.rippling.com/platform/analytics
- [R16] Rippling blog — How Rippling runs IT, ensuring smooth offboarding (vendor blog): https://www.rippling.com/blog/how-rippling-runs-it-ensuring-smooth-offboarding
- [R17] Rippling — Rippling AI (same URL as [R1], read again on this date for the claims in cells that cite [R17]): https://www.rippling.com/platform/ai

### Accessed 2026-11-24 (first pass, not read again)

- [W1] Workday — Sana: https://www.workday.com/en-us/ai-agents/sana.html
- [W2] Workday newsroom, "Workday's Trusted Agent Platform…" (2026-10-13): https://newsroom.workday.com/2026-10-13-Workdays-Trusted-Agent-Platform-Now-Delivers-Headless-Access-to-HR-and-Finance,-Letting-Customers-Build-and-Run-Lawful-AI-Agents ; "Workday Launches Autopilot Agents…" (2026-10-13): https://newsroom.workday.com/2026-10-13-Workday-Launches-Autopilot-Agents-That-Get-Real-Work-Done-Across-HR,-Finance,-and-IT
- [S1] SAP — SuccessFactors solutions, Joule: https://www.sap.com/products/hcm/successfactors-solutions-joule.html (HTTP 403 on 2026-12-10; could not be read again)
- [S3] SAP Community — What's new with Joule and Joule Agents, 2H 2025: https://community.sap.com/t5/human-capital-management-blog-posts-by-sap/what-s-new-with-sap-business-ai-joule-and-joule-agents-in-the-sap/ba-p/14257508 (HTTP 403 on 2026-12-10; could not be read again)
- [B1] BambooHR Help — Bamboo AI features: https://help.bamboohr.com/s/article/1814975
- [B2] BambooHR Help — AI Security & Compliance FAQ: https://help.bamboohr.com/s/article/1881521
- [B3] BambooHR — Employee experience: https://www.bamboohr.com/platform/employee-experience/
- [H1] HiBob — Practical AI software for HR: https://www.hibob.com/platform/core/ai/
- [H2] HiBob — Driving team change with Bob's surveys: https://www.hibob.com/blog/surveys-driving-team-change/
- [R1] Rippling — Rippling AI: https://www.rippling.com/platform/ai
- [R2] Rippling — Permissions: https://www.rippling.com/platform/permissions ; Automations: https://www.rippling.com/en-IE/platform/automations
