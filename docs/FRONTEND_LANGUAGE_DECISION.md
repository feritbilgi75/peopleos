# Frontend language decision: move the PeopleOS interface to Python or Go?

Written on 2026-12-11 from commit `52852e1` (branch `worktree-agent-ad817423fa39894f4`, merged with `main`).

**Who decides:** the team member who owns this question. This document gives facts, options and a suggested order. It does not decide.

**Ground rule:** the team will not ask the instructor for written approval. The risk of the language reading stays with the team. This document does not try to remove that risk. It shows what each choice costs.

**What this document is not:** a prototype. No option was built. Every effort number below is an estimate with a wide error. All other numbers were counted from the repository on 2026-12-11.

## 1. Summary

- The PDF says "Code should be Python or Go." It says nothing about the browser. Two readings are possible (section 2).
- The backend is all Python. The interface is React and TypeScript. By hand-written production lines, TypeScript is about one third of the product: 27,913 lines of TypeScript against 55,972 lines of Python in `backend/app` (section 3.2).
- The interface is mostly a thin client. The business rules live in Python. The browser holds copies of some validation rules, wording, calendar and formatting code, and permission checks for the menu (section 4).
- Every migration option is large. A minimum set (one screen per PDF feature, plus sign-in and shell) is about 20 to 65 person-days. Full parity is about 70 to 200 person-days. These are rough (section 5).
- The code and report deadline in the PDF is 11 December 23:59, which is today. No option can be part of today's submission.
- No option removes all JavaScript. A service worker must be JavaScript. It is the evidence for "mobile portals" (1.2.5). A migration that keeps it still ships 154 lines of JavaScript that we wrote (section 5).
- Doing nothing (option d) costs no work. It keeps the strict reading open as a risk.

## 2. What the PDF says

Source: `docs/requirements/CS411-Project#2-2026.pdf`, four pages, read page by page.

| Where | Text |
|---|---|
| Page 3, Implementation | "Code should be Python or Go." |
| Page 3, Implementation | "You can adapt your Login Page that was implemented in Project #1." |
| Page 1, item 1.2.5 | "...through web and mobile portals." |
| Page 1, intro | "...a modular, API-first architecture..." |

The words front-end, UI, JavaScript and TypeScript do not appear in the PDF.

**Strict reading.** All code of the product is Python or Go. That includes browser code and test code. TypeScript fails this reading.

**Common reading.** The product logic is Python or Go. The browser client may use what browsers run, which is JavaScript or TypeScript. This is the reading in RC-002 (`docs/requirements/REQUIREMENT_CLARIFICATIONS.md`, lines 79 to 81).

The PDF does not say which reading it means. Nothing in the repository settles it.

Other facts:

- Project #1 used Flask with server-rendered templates (`docs/adr/ADR-002-backend-framework.md`, line 6; RC-003). The PDF allows us to adapt its login page. That does not say how the rest of this project must be built.
- The compliance audit of 9 December marked this point "partial". We know this only from `docs/presentation/QA_CHEATSHEET.md`, line 27. The audit file is not in git.
- The strict reading would also reach `frontend/e2e/*.ts` (3,355 lines of TypeScript tests), `vite.config.ts` and `eslint.config.js`. Moving only the screens would not satisfy it.

## 3. Inventory

### 3.1 How the numbers were counted

- Files: `git ls-files frontend/src` (`.ts`, `.tsx`, `.css`). Lines: the number of newline characters, the same as `wc -l`.
- **Production** lines exclude test files (`*.test.ts`, `*.test.tsx`) and test helpers (`src/test/*`, `testHarness.tsx`, `testData.ts`). The generated file `src/types/api.gen.ts` (20,808 lines) is counted apart. It is made by `npm run gen:api`.
- **Components** is approximate. It counts PascalCase `function` and arrow-function declarations in production `.tsx` files, by regular expression. Treat it as plus or minus 10 percent.
- **Routes** come from `frontend/src/app/router.tsx`. A route is one `path`. **Page components** are the distinct components behind them.
- Vitest `it(` calls: `grep` over `*.test.ts(x)`. Playwright `test(` calls: `grep -E '^\s*test\('` over `frontend/e2e`. REST operations: every `get/post/put/patch/delete` entry under `paths` in `backend/openapi.json`.
- The counting scripts are not kept in the repository. Small differences are possible if someone counts with another rule.

### 3.2 Totals

| Item | Count |
|---|---|
| Hand-written production files in `frontend/src` | 214 |
| Hand-written production lines | 27,913 |
| Generated API types (`api.gen.ts`) | 20,808 lines |
| Test files in `frontend/src`, helpers included | 69 files, 11,852 lines |
| Routes in `router.tsx` | 81 (80 with a `path`, plus the index route) |
| Page components | 78 |
| Route guards | 57 `guarded()` calls and 9 direct `<RequirePermission>` groups |
| Components (approximate) | 488 |
| Own UI primitives (`components/ui`) | 13 files |
| Own SVG chart components (`components/charts`) | 18 files, no chart library in `package.json` |
| Vitest test files | 60 |
| Vitest `it(` calls | 715, plus 5 `it.each(` blocks. The last recorded run (`docs/testing/TEST_REPORT.md`, line 29, commit `2f288e1`) shows 758 passed. It was not re-run for this document. |
| Playwright spec files | 18 (plus `helpers.ts`), 110 `test(` calls, 3,355 lines in `frontend/e2e` |
| Backend REST operations | 308 on 252 paths (149 GET, 122 POST, 17 PUT, 13 DELETE, 7 PATCH) |
| Backend Python, `backend/app` | 55,972 lines in 239 files |
| Backend Python, `backend/tests` | 35,544 lines in 152 files |
| Go files in the repository | 0 |
| JavaScript files outside `docs/` | 2 (`frontend/public/sw.js`, `frontend/eslint.config.js`) |

TypeScript share of hand-written production code: 27,913 / (55,972 + 27,913) = 33 percent. Tests and generated code are left out.

### 3.3 By module

Mapping: Module 1 = `people`, `org`, `time`, `payroll`, `me`. Module 2 = `recruiting`, `lifecycle`, `performance`, `learning`, `careers`. Module 3 = `analytics`. Module 4 = `copilot`, `requests`, `policies`, `engagement`, `growth`, `talent`, `admin`. Service clients in `services/hr`, `services/talent` and `services/analytics` go to Modules 1, 2 and 3. Platform = sign-in, overview, directory, audit, system, module guide, and the shared shell code.

| Area | Routes | Pages | Prod lines | Test lines | Prod files | Components | Vitest files | `it(` | e2e tests | REST ops |
|---|---|---|---|---|---|---|---|---|---|---|
| Module 1 Core HR | 21 | 21 | 8,225 | 3,724 | 67 | 139 | 22 | 223 | 38 | 81 |
| Module 2 Talent | 24 | 24 | 9,784 | 3,831 | 54 | 166 | 8 | 187 | 14 | 126 |
| Module 3 Analytics | 12 | 11 | 2,733 | 1,677 | 20 | 59 | 7 | 145 | 6 | 33 |
| Module 4 Experience | 16 | 14 | 2,557 | 311 | 17 | 56 | 4 | 16 | 14 | 48 |
| Platform | 8 | 8 | 4,614 | 2,028 | 56 | 68 | 17 | 130 | 38 | 20 |
| Tests that span features | | | | 281 | | | 2 | 18 | | |
| **Total** | **81** | **78** | **27,913** | **11,852** | **214** | **488** | **60** | **719** | **110** | **308** |

Notes:

- The `it(` column adds up to 719 by the table's rule. A plain `grep` finds 720 (one multi-line `it.each`).
- Platform production lines: sign-in 444, overview/directory/audit/system/modules 841, shell and shared code 3,329 (`app` 784, `layouts` 368, `components` 1,715, `lib` 8, `services/api.ts` 221, `styles` 174, root 59).
- Platform e2e: `a11y` 15, `navigation` 8, `pwa-offline` 6, `integration` 5, `auth` 4. Module 1 e2e includes `ess-mobile` (11).
- REST operations by backend tag: Module 1 `hr-*` 81, Module 2 `talent-*` 126, Module 3 `analytics-*` 33, Module 4 (`workflows` 15, `copilot` 7, `decision support` 16, `engagement` 9, `experience` 1) 48, platform (`system`, `identity`, `catalogue`, `directory`, `audit`, `notifications`) 20. We did not check which operations have a screen.

### 3.4 By feature folder

Routes and pages as `routes/pages`. The `overview` page is the index route.

| Folder | Routes/pages | Prod lines | Test lines | Prod files | Components | Vitest files |
|---|---|---|---|---|---|---|
| `admin` | 1/1 | 221 | 0 | 1 | 2 | 0 |
| `analytics` | 12/11 | 2,615 | 1,560 | 19 | 59 | 6 |
| `audit` | 1/1 | 92 | 0 | 1 | 1 | 0 |
| `auth` | 2/2 | 444 | 192 | 5 | 4 | 2 |
| `careers` | 4/4 | 1,464 | 556 | 7 | 31 | 1 |
| `copilot` | 2/1 | 231 | 0 | 1 | 4 | 0 |
| `directory` | 1/1 | 260 | 73 | 2 | 5 | 1 |
| `engagement` | 4/4 | 383 | 59 | 2 | 10 | 1 |
| `growth` | 1/1 | 402 | 85 | 4 | 11 | 1 |
| `learning` | 5/5 | 1,450 | 461 | 7 | 30 | 1 |
| `lifecycle` | 4/4 | 1,729 | 668 | 9 | 23 | 1 |
| `me` | 6/6 | 1,703 | 1,285 | 14 | 38 | 8 |
| `modules` | 2/2 | 139 | 117 | 3 | 3 | 1 |
| `org` | 3/3 | 1,194 | 263 | 8 | 21 | 1 |
| `overview` | 1/1 | 274 | 70 | 2 | 3 | 1 |
| `payroll` | 5/5 | 1,085 | 434 | 7 | 19 | 5 |
| `people` | 2/2 | 2,157 | 1,077 | 21 | 28 | 4 |
| `performance` | 5/5 | 2,431 | 1,539 | 11 | 47 | 4 |
| `policies` | 2/2 | 160 | 0 | 1 | 5 | 0 |
| `recruiting` | 6/6 | 2,307 | 607 | 15 | 35 | 1 |
| `requests` | 5/4 | 892 | 118 | 7 | 17 | 1 |
| `system` | 1/1 | 76 | 0 | 1 | 2 | 0 |
| `talent` | 1/1 | 268 | 49 | 1 | 7 | 1 |
| `time` | 5/5 | 1,629 | 547 | 12 | 33 | 3 |

Shared code outside `features`: `app` 784 lines (test 296), `components` 1,715 (test 745), `layouts` 368 (test 225), `services` 1,199 (test 235), `styles` 174, `lib` 8, `src/test` helpers 310.

Routes by folder (the screens):

- `analytics`: `analytics`, `indicators/:key`, `forecast`, `attrition`, `attrition/models`, `attrition/:employeeId`, `skills`, `skills/employees/:id`, `scenarios`, `scenarios/compare`, `scenarios/new`, `scenarios/:id`.
- `recruiting`: `recruiting`, `requisitions/new`, `requisitions/:id`, `applications/:id`, `candidates`, `interviews`.
- `performance`: `performance`, `team`, `reviews/:cycleId`, `feedback`, `admin/review-cycles`.
- `learning`: `learning`, `learning/me`, `learning/team`, `certifications`, `admin/courses`.
- `lifecycle`: `lifecycle`, `tasks`, `lifecycle/:id`, `admin/checklists`.
- `careers`: `careers`, `openings`, `potential`, `succession`.
- `time`: `time`, `time/team`, `leave`, `hr/absences`, `hr/leave-admin`.
- `payroll`: `payroll`, `payroll/runs/:id`, `payroll/runs/:id/report`, `payroll/benefits`, `hr/bank-changes`.
- `me`: `me`, `me/profile`, `me/documents`, `me/payslips`, `team`, `hr/profile-changes`.
- `org`: `org`, `org/positions`, `org/headcount`. `people`: `people/new`, `people/:id` (seven tabs in `people/tabs`).
- `requests`: `requests`, `requests/new`, `requests/new/:key`, `requests/:id`, `approvals`. `engagement`: `surveys`, `surveys/:id`, `surveys/:id/results`, `recognition`.
- Single screens: `copilot` (two URLs), `policies` (two URLs), `growth`, `talent`, `admin/request-types`, `directory`, `audit`, `system`, `modules/:key`, `login`, `activate`, `/` (overview), `*` (not found).

### 3.5 Libraries (from `frontend/package.json`)

Runtime (17): React 19, React DOM, React Router 7, TanStack Query 5, React Hook Form, Zod 4, `@hookform/resolvers`, five Radix packages (dialog, dropdown-menu, tabs, toast, tooltip), Radix visually-hidden, `cmdk` (command palette), `lucide-react` (icons), `clsx`, Instrument Sans font package. Build and test: Vite 8, Tailwind 4, Vitest 5, Testing Library, jsdom, Playwright, `@axe-core/playwright`, ESLint, `openapi-typescript`.

TanStack Query is used in 119 files (551 uses of `useQuery`, `useMutation` or `useInfiniteQuery`). Cache calls (`invalidateQueries`, `setQueryData`, `staleTime`, `refetchInterval`) appear 169 times. Only five queries poll: overview (60 s), approvals (30 s), notifications (30 s), system status and metrics (15 s). There is no WebSocket or server-sent event code. There is no drag-and-drop. Optimistic updates appear 5 times.

### 3.6 Motion, PWA and security setup

- Motion is CSS. The spring values are in `styles/motion.css`, with `@keyframes` in `styles/index.css` (4), `components/charts/charts.css` (4) and `motion.css` (1). The only JavaScript timer for display is one clock in `features/time/shared.tsx`. This code survives any move to server-rendered pages.
- PWA: `public/manifest.webmanifest` (18 lines), `public/sw.js` (154 lines), `src/app/pwa.ts` (80), and four small components in `src/app` (`PwaDock`, `OfflineScreen`, `OfflineBanner`, `UpdateToast`). The worker stores only the app shell and never answers `/api/` (ADR-008 note, threat T61). Offline the person sees an offline screen. HR data cannot be read offline.
- The session cookie is HttpOnly. Mutating calls send the double-submit header `X-PeopleOS-CSRF` (`services/api.ts`, lines 67 to 92).
- The nginx policy is `default-src 'self'`, with `style-src 'self' 'unsafe-inline'` (`frontend/nginx.conf`, line 11). Scripts must come from our own origin. Inline scripts are not allowed.

## 4. Decisions made, and where logic is in the browser

### 4.1 Decisions (ADR-008 and related)

- A React SPA, same origin as the API. Vite proxy in development, nginx in Compose. Cookies stay `SameSite=Strict`. CORS stays closed.
- Types come from `backend/openapi.json`. A change in the API shows up as a TypeScript error.
- The server decides every permission. The browser reads the list from `/me` (`app/auth.tsx`, `can: (p) => !!user?.permissions.includes(p)`). It only hides what the person cannot use.
- ADR-008 lists "server-rendered templates (Project #1 style)" as a rejected alternative, with the reason "weaker interaction quality".
- The backend has no template package. `jinja2` is not in `backend/pyproject.toml`.

### 4.2 Where the client is thin

`frontend/src/services` (1,199 lines) is typed `fetch` code. Most pages call it and show the answer. The reports, charts, scores, forecasts, payroll runs, leave balances and approval routes are all computed in Python.

### 4.3 Where logic leaks into the browser

A search for arithmetic (`Math.*`, `reduce`, `toFixed`, `Number(`, `BigInt`) found no domain rule such as pay, leave or scoring. That search is not proof. The places below are real and named.

| # | What | Where | Server copy | Risk if moved |
|---|---|---|---|---|
| 1 | Form validation with Zod in 13 files: lengths, email and phone patterns, required fields, "date not in the future" | `features/auth/{Login,Activate}Page.tsx`, `features/me/{BankAccount,PersonalForm,ProfileChange,UploadDialog}.tsx`, `features/people/HirePage.tsx`, `features/people/tabs/{Contracts,Documents,Job,Pay,Profile,Qualifications}*.tsx` | Pydantic in each module's `api.py` | A server-rendered form can show the server's message. One source, less drift. Instant checks need a round trip. |
| 2 | Password rule: 12 to 128 characters | `features/auth/activationApi.ts`, lines 16 to 17 | `platform/identity/passwords.py`, lines 16 to 17 | The server also demands 5 different characters (`PASSWORD_MIN_DISTINCT`). The browser form does not check it. The server message is shown. |
| 3 | Bank account (IBAN) length | `features/me/BankAccount.tsx`, line 23: at least 15 | `core_hr/ess/api.py`, line 231: at least 10 | The two copies already differ. |
| 4 | Phone pattern, defined twice | `features/me/shared.tsx`, line 154, and `features/people/format.ts`, line 52. Email pattern: `format.ts`, line 54 | not checked | Duplicate inside the frontend. |
| 5 | Skill target limits: level 1 to 5, share 0 to 100 | `features/analytics/SkillsIntelligencePage.tsx`, lines 203 to 204 | not checked | Small. |
| 6 | Money difference between two pay records, in whole hundredths with `BigInt` | `features/people/tabs/payWrites.ts`, `decimalDifference`, used in `PayRecord.tsx`, line 32 | The server stores and computes pay | Display only. A server-side helper or a template filter replaces it. |
| 7 | ISO week maths: current week, week shifts, Monday of a week (126 lines, with wording tables) | `features/time/weeks.ts` | The API takes a week key such as `2026-W48` | Same rule in two places. Week boundaries use UTC in the browser. |
| 8 | Department tree: which rows are visible, and which departments are below one (to stop a move under itself) | `features/org/org-utils.ts` | `core_hr/org/domain.py`, `descendants`, line 128 | Server check exists. The browser copy only filters the picker. |
| 9 | Permission gating for UX: 83 `can(` calls in 40 files, 57 `guarded()` routes, the menu table `app/navigation.ts` (127 lines), the "what you can do" sentences `features/overview/access.ts` (106 lines), a typed list of 52 permission names in `app/auth.tsx` | frontend | `require(Permission.X)` and module policies in the backend | The API enforces it (FR-PLAT-003). In server-rendered pages the same table is needed on the server, close to the templates. |
| 10 | Words for statuses and kinds: `time/weeks.ts`, `org/org-utils.ts`, `requests/labels.ts` (78 lines), `me/alerts.ts` (40 lines; turns a server alert into a pill and a sentence) | frontend | The API sends codes | Moves into Python dictionaries or Jinja filters. |
| 11 | Number, date and currency formats with `Intl` (`en-GB`) | `analytics/format.ts`, `directory/parts.tsx`, `time/weeks.ts` | none | Needs Python equivalents (`babel` or hand-written). Output may differ in small ways. |
| 12 | Copilot answer: reads citation markers and turns them into links | `features/copilot/CopilotPage.tsx`, line 38 | The server sends the markers | Small. |
| 13 | Chart scales, axes and sums for stacked bars | `components/charts/scale.ts`, `StackedBar.tsx`, line 69 | none | Charts must be drawn as SVG on the server. |

Reading of this table: no business rule is in the browser. Items 1 to 3 and 7 are real copies of server rules. Items 9 to 11 are presentation. A migration is mostly rebuilding presentation, not moving rules.

## 5. Migration options

### 5.1 Shared assumptions for the effort numbers

- A person-day is one developer day on this codebase. The developer knows FastAPI. Time to learn an unfamiliar tool is shown where it applies.
- Two scopes. **Minimum**: one screen for each of the 19 PDF features (section 6.2), plus sign-in, activation, overview, the shell and the notification bell. About 22 pages. **Full parity**: all 81 routes and 78 pages.
- Basis: a plain list, detail or form page costs 0.75 to 1.5 days. About 10 dense pages cost 3 to 5 days each: employee file (seven tabs), recruiting pipeline, scenario editor, forecast, attrition, skills, Copilot, workflow builder. The shell and base work cost 8 to 12 days. Rewriting tests for full parity costs 15 to 25 days.
- No option was prototyped. Treat each number as plus or minus 50 percent. For option (b) the error may be plus or minus 100 percent.
- In all options the backend API stays as it is (308 operations). The generated types file is no longer needed.
- Today is the code deadline (11 December 23:59, from the PDF). Every number here is work after today's submission. We do not know whether the instructor reads code after the deadline.

### 5.2 Option (a): FastAPI + Jinja2 + HTMX (server-rendered, Python)

**What it is.** A new presentation package in the Python backend. Routes return HTML from Jinja2 templates. HTMX (a small JavaScript library, vendored as a static file) swaps parts of the page. No Node is needed at runtime.

| Item | Assessment |
|---|---|
| Effort | Minimum: 25 to 45 person-days. Full parity: 90 to 160. |
| Pros | One language and one process. The design tokens and all CSS carry over. Server-side validation replaces the copies in section 4.3. Project #1 used server-rendered pages too. `nginx.conf` still serves the static files. `htmx.org` is at 2.0.11 on npm (lookup of 2026-12-11). |
| Cons | The largest rewrite of presentation code. Radix dialogs, menus, tabs and toasts need native `<dialog>`, `popover` and `aria-live` instead. `cmdk` (command palette) and `lucide-react` icons need a replacement (inline SVG). Charts become server-drawn SVG. Inline scripts are blocked by the CSP, so HTMX needs a small script file to send the CSRF header (`htmx:configRequest`). |
| Architecture | Needs a decision and an ADR. Pages that call service functions directly skip `require(...)` in each `api.py`, so a second copy of the permission checks appears. Pages that call the REST API over localhost keep the API-first design but cost an extra hop. The architecture tests in `backend/tests/architecture` need a rule for the new package. We did not check what fails today if the package is added. |
| Tests | The 60 Vitest files (11,852 lines with helpers) cannot be carried over. They test React in jsdom. Replace them with Python tests on the returned HTML, or with e2e tests only. The 110 Playwright tests drive a browser by role and label and can mostly be reused where the markup keeps the same roles and names. Each spec must be checked. We did not. |
| Accessibility (axe) | `e2e/a11y.spec.ts` (511 lines, 15 tests) is browser-level and runs against any HTML. It must pass again on the new pages. The report states 0 violations on the React pages (`docs/report/sections/06-testing.tex`, line 59). Nothing is known for new pages. |
| PWA | `sw.js`, the manifest and icons carry over. The current worker caches one static HTML page (the SPA shell). Server-rendered pages are per person and must not be cached (ADR-008 note, T61). The worker would cache only static files and an offline page. Opening the app offline would show the offline page, not the shell. Whether this still counts as a "mobile portal" is a judgement. |
| Lost | TanStack Query cache and its background refresh (five polls become `hx-trigger="every 30s"`). Instant client validation. Route-level code splitting (no longer needed). `react-hook-form` and `zod`. |
| Risk | The size of the work. Many small differences in behaviour (focus after a swap, dialog animation, mobile layout at 390 px). The strict reading still sees `sw.js`, `htmx.min.js` and a few lines for CSRF. Tailwind v4 normally builds with Node. A Python-only build would need the Tailwind standalone program. That claim is from general knowledge and was not checked here. |

### 5.3 Option (b): a Python UI framework (for example NiceGUI or Reflex)

**What it is.** Screens are written as Python code. The framework serves the browser side. Both are "to be evaluated". This document does not rank them.

State on 2026-12-11 (lookups of PyPI and the GitHub API today):

| | NiceGUI | Reflex |
|---|---|---|
| Latest version on PyPI | 4.2.0 (released 2026-12-11) | 0.12.0 (released 2026-12-10) |
| PyPI summary | "Create web-based user interfaces with Python." | "Web apps in pure Python." |
| PyPI status classifier | Production/Stable | Beta |
| Python needed | 3.11 or newer | 3.11 or newer |
| GitHub | not archived, pushed 2026-12-11 | not archived, pushed 2026-12-11 |

This says the projects are active. It says nothing about fit for PeopleOS. Not checked: how each tool handles accessibility, our design tokens, same-origin cookies with CSRF, 390 px layouts, and the service worker. Mark all of these **doğrulanamadı (not verified)**. From general knowledge, not checked now: NiceGUI is built on Vue and Quasar, and Reflex builds a React app. If that is right, both ship JavaScript to the browser, so the gain under the strict reading is that no JavaScript is written by us, not that none runs.

| Item | Assessment |
|---|---|
| Effort | Minimum: 20 to 45 person-days. Full parity: 70 to 160. Add 3 to 8 days to learn the tool. Very uncertain. |
| Pros | Screens are Python. No templates and no hand-written JavaScript for the screens. Fewest files for simple pages. |
| Cons | Our design system (tokens, Instrument Sans width axis, navy rail, no uppercase labels) must be rebuilt in the framework's components. Fit is unknown. From general knowledge (not checked now), both frameworks keep screen state on the server over a live connection. That may not fit the cookie session and CSRF header of ADR-005. A pre-1.0 tool (Reflex 0.12.0) can change between versions. |
| Tests | Vitest tests are lost as in (a). Playwright and axe still work on the rendered page. The roles and names come from the framework, so many locators need rework. Not checked. |
| Accessibility (axe) | Unknown. Must be measured on a first screen before any commitment. |
| PWA | Not verified. A service worker and manifest can probably be served as static files. Whether the framework's live connection works with our worker rules, and what the app does offline, is open. |
| Lost | Same as (a), plus the layout control that plain HTML gives. |
| Risk | Highest uncertainty. Lock-in to one framework. A bug in the framework's accessibility cannot be fixed by us as easily as in our own markup. |

### 5.4 Option (c): Go with templ and HTMX, for the interface layer only

**What it is.** A new small Go service renders the pages with `templ` (type-safe HTML templates) and HTMX. It calls the existing Python REST API. The backend is **not** moved to Go. The Python backend, database and worker stay as they are.

State on 2026-12-11: `templ` latest release `v0.3.1118` (2026-11-12, GitHub API). It is 0.x, so pre-1.0. HTMX as in (a).

| Item | Assessment |
|---|---|
| Effort | Minimum: 35 to 65 person-days. Full parity: 120 to 200. Add 5 to 10 days if nobody on the team writes Go. The repository has no Go file today. |
| Pros | Strictly "Python or Go" in source. Clear split: the API is the contract (API-first, as the PDF says). It does not touch the Python architecture tests. The Go service sees only what the API allows, so no server-side permission table is copied (menu hiding still reads `/me`). |
| Cons | Two languages and two services. A new Dockerfile, Compose service, CI job and nginx route. The Go service must pass the session cookie and the CSRF header to the API. Go types for 308 operations come from `openapi.json` with a generator (for example `oapi-codegen`; from general knowledge, not checked). Form validation messages come from the API's 422 answers and must be mapped to fields. |
| Tests | As (a), plus Go tests for handlers. Playwright and axe as in (a). |
| Accessibility (axe) | As (a). |
| PWA | As (a). |
| Lost | As (a). |
| Risk | Highest effort of the three. The team must keep two languages in good shape. The cost of the extra service is paid in every deployment. |

### 5.5 Option (d): do nothing, keep TypeScript

| Item | Assessment |
|---|---|
| Effort | 0 person-days. |
| What stays | Everything: 214 production files, 758 recorded Vitest tests, 110 Playwright tests, the service worker, motion, TanStack Query. |
| Pros | No new defects. Today's submission is the tested state. The documents already describe it (section 7). |
| Cons | The strict reading fails. TypeScript is 33 percent of hand-written production code (section 3.2). The instructor may read the PDF that way. |
| Risk | The team carries the risk of the reading with no written answer (`docs/report/sections/09-limits.tex`, line 21, states this openly). The compliance audit already marked the point "partial". |
| What to write | Keep the current honest wording (section 7). Do not write "the instructor approved". |

### 5.6 Comparison

| | (a) Jinja2 + HTMX | (b) NiceGUI or Reflex | (c) Go templ + HTMX | (d) keep TypeScript |
|---|---|---|---|---|
| Minimum set, person-days | 25 to 45 | 20 to 45 | 35 to 65 | 0 |
| Full parity, person-days | 90 to 160 | 70 to 160 | 120 to 200 | 0 |
| Confidence | medium | low | medium | high |
| Languages in the repository | Python | Python | Python and Go | Python and TypeScript |
| JavaScript we write | `sw.js`, a few lines for CSRF | `sw.js` (if kept) | `sw.js`, a few lines for CSRF | all of it |
| Vitest tests (60 files) | lost | lost | lost | kept |
| Playwright (110) and axe (15) | reusable after checks | reusable after checks | reusable after checks | kept |
| TanStack Query cache | lost | lost | lost | kept |
| Motion (CSS) | kept | partly | kept | kept |
| Service worker | kept, offline page only | not verified | kept, offline page only | kept |
| Main risk | size of the rewrite | unknown fit, accessibility | extra service and language | strict reading |

Extra cost if the strict reading must also cover test code: port the 110 Playwright tests (3,355 lines) to Python. A Python binding of Playwright exists (from general knowledge, not checked now). We estimate 8 to 20 person-days, low confidence. Tailwind's Node build tool would also stay unless replaced.

A partial move (some modules in Python-rendered pages, the rest in React behind the same nginx) is possible. It gives two interfaces to maintain and still leaves TypeScript in the repository. It does not meet the strict reading. It is not recommended as an end state. It is useful only as a path.

## 6. Suggested order, if the team migrates

This is a suggestion. The decision is the team's.

### 6.1 Order of work

1. **Decide the shape first (1 to 2 days).** Write an ADR. Choose where pages live, how they call the API, how the CSRF header is sent, and how the CSP is kept (no inline scripts). Build one login page as a proof. Measure axe on it. Stop here if the result is poor.
2. **Sign-in and activation** (`/login`, `/activate`; 444 production lines, 5 files). Small, self-contained, and the PDF names the login page. Project #1's login was server-rendered.
3. **The shell** (`AppShell`, 340 lines; `navigation.ts`, `breadcrumbs.ts`, notification bell, toasts, offline screen, service worker registration). Nothing else works without it.
4. **The minimum set of 19 screens** (6.2), plus the overview. Module 4 first, because it is the smallest (2,557 lines, 16 routes). Then Module 1, then Module 2, then Module 3 last, because the charts and the scenario editor are the heaviest.
5. **The rest of the 81 routes**, module by module. Admin screens last.
6. **Remove TypeScript** only when the replacement passes the 110 e2e tests and the 15 axe tests. Until then, keep both.
7. **Update the documents** (section 7) in the same change as the code.

### 6.2 Screens that are strictly needed: one per PDF feature

Pick one screen that carries the main action of each feature. The 19 are the PDF's items 1.2.1 to 1.2.5, 2.2.1 to 2.2.5, 3.2.1 to 3.2.5 and 4.2.1 to 4.2.4.

| PDF item | Feature | Minimum screen (route) | Other screens of the feature (later) |
|---|---|---|---|
| 1.2.1 | HRIS | `people/:id` (employee file) | `people/new`, `directory`, `hr/profile-changes` |
| 1.2.2 | Organization and positions | `org` | `org/positions`, `org/headcount` |
| 1.2.3 | Time, attendance, leave | `time` | `time/team`, `leave`, `hr/absences`, `hr/leave-admin` |
| 1.2.4 | Payroll and benefits | `payroll/runs/:id` (with `payroll`) | `payroll/runs/:id/report`, `payroll/benefits`, `hr/bank-changes` |
| 1.2.5 | Employee self-service (web and mobile) | `me`, with manifest and service worker | `me/profile`, `me/documents`, `me/payslips`, `team` |
| 2.2.1 | Recruitment (ATS) | `recruiting/applications/:id` (with `recruiting`) | requisitions, candidates, interviews |
| 2.2.2 | Onboarding and offboarding | `lifecycle/:id` (with `lifecycle`) | `lifecycle/tasks`, `admin/checklists` |
| 2.2.3 | Performance and goals | `performance` | `performance/team`, `performance/reviews/:cycleId`, `performance/feedback`, `admin/review-cycles` |
| 2.2.4 | Learning and development | `learning/me` | `learning`, `learning/team`, `learning/certifications`, `admin/courses` |
| 2.2.5 | Career and succession | `careers` | `careers/openings`, `careers/potential`, `careers/succession` |
| 3.2.1 | Analytics dashboard | `analytics` | `analytics/indicators/:key` |
| 3.2.2 | Forecasting | `analytics/forecast` | |
| 3.2.3 | Attrition prediction | `analytics/attrition` | `attrition/models`, `attrition/:employeeId` |
| 3.2.4 | Skills and talent intelligence | `analytics/skills` | `analytics/skills/employees/:id` |
| 3.2.5 | Scenario analysis | `analytics/scenarios/new` (with `analytics/scenarios`) | `scenarios/:id`, `scenarios/compare` |
| 4.2.1 | HR Copilot | `copilot` | `policies`, `policies/:key` |
| 4.2.2 | Workflow automation | `requests/new` and `approvals` | `requests`, `requests/:id`, `admin/request-types` |
| 4.2.3 | Decision support | `growth` | `talent` |
| 4.2.4 | Engagement | `surveys` | `surveys/:id`, `surveys/:id/results`, `recognition` |

With sign-in, activation and the overview, this is about 22 to 25 pages (some features need two). The other pages follow in section 6.1, step 5. Several features need a second screen for the action to make sense (payroll, recruitment, onboarding, workflow, scenarios). Those are listed in the "minimum screen" column as "with".

## 7. Where "interface language" is written today, and what would change

Checked with `grep` for `TypeScript`, `React`, `JavaScript`, `SPA` and `Python or Go` in `docs`, `README.md`, `PROJECT_STATUS.md` and `CLAUDE.md`. The listing is for the files that state the choice. It is not every use of the word React.

### 7.1 Report and README

| File and line | Current text (short) | If (d) | If migrated |
|---|---|---|---|
| `docs/report/sections/05a-implementation.tex`, line 3 | "The browser client uses React and TypeScript. The assignment asks for Python or Go. We treat the TypeScript client as presentation code, and we logged this reading as RC-002." | No change | Rewrite. State the new interface technology. Drop the RC-002 sentence or turn it into history. |
| `docs/report/sections/09-limits.tex`, line 21 | "We have no written confirmation of ... the language choice (RC-002, a React and TypeScript client) from the instructor." | No change | Reword. The risk becomes the new technology, or the risk is gone. |
| `docs/report/sections/04a-architecture.tex`, line 47 and line 69 | "ADR-008: same-origin React app"; "Client-Server (REST) ... `frontend/src/services/api.ts`" | No change | New ADR name and file path. |
| `docs/report/sections/06-testing.tex`, lines 55, 57, 59 | Frontend checks (`eslint`, `tsc`, `vite build`), Vitest result, e2e result | No change | Replace the frontend rows with the new checks. |
| `docs/report/vars.tex`, lines 7 to 10 | `varE2E` 104, `varE2EFILES` 17, `varVITEST` 706, `varVITESTFILES` 58 | See note below | Replace or remove. |
| `README.md`, line 42 | "React + TypeScript client (`features/`, `layouts/`, `components/ui/`, `services/`, `styles/`)" | No change | New path and description. |
| `README.md`, lines 43 and 44 | Vitest and Playwright rows | No change | Update or remove the Vitest row. |
| `README.md`, line 61 and lines 93 to 99 | "Node 24"; `cd frontend && npm ci && npm run dev`; service worker note | No change | Remove Node (option a and c: only if the CSS no longer needs it). New start steps. |
| `README.md`, lines 137 and 145 | `npm run lint ... npm test`; `npx playwright test` | No change | New commands. |

Note on the counts, outside the language topic: `vars.tex` (lines 9 and 10), `docs/presentation/slides.tex` (lines 417 and 418) and `docs/presentation/DEMO_SCRIPT.md` (line 222) show Vitest 706 in 58 files and Playwright 104 in 17 files. `docs/testing/TEST_REPORT.md` (lines 29 and 32) records 758 in 60 files and 110 in 18 files for commit `2f288e1`. These differ. They need an update whichever option is chosen.

### 7.2 Other documents that state the choice

| File and line | What it says | If (d) | If migrated |
|---|---|---|---|
| `docs/requirements/REQUIREMENT_CLARIFICATIONS.md`, lines 79 to 81 (RC-002) | "The browser client is TypeScript (React). We treat it as client-side presentation code ... In that case, no server-rendered fallback is planned." | No change | Add a dated row. The last sentence is no longer true. |
| `docs/adr/ADR-008-frontend-architecture.md`, lines 1 to 15 | The whole ADR: React SPA, rejected alternative "server-rendered templates" | No change | New ADR that supersedes it. Keep ADR-008 as history. |
| `docs/adr/ADR-002-backend-framework.md`, line 6 | "PDF p.3: Code should be Python or Go. Project #1 used Flask with server-rendered templates." | No change | Possible link to the new ADR. |
| `docs/adr/ADR-010-testing-strategy.md`, lines 8 and 9 | Vitest and Testing Library; Playwright | No change | Update. |
| `docs/architecture/CC_VIEWS.md`, lines 13 and 48; `MODULE_VIEWS.md`, line 23; `ALLOCATION_VIEWS.md`, lines 42, 46, 56; `ARCHITECTURE.md`, line 55 | The "SPA" element, its paths, the `dist/` bundle in the nginx image, the pinned `package-lock.json` | No change | Redraw the C&C, module and allocation views. |
| `docs/security/THREAT_MODEL.md`, line 57 (T2) and the T61 rows | "React escaping"; service worker threat | No change | Rewrite T2 for template auto-escaping. Re-check T61. |
| `docs/testing/TEST_REPORT.md`, lines 29, 32, 92 and the frontend rows | Vitest and Playwright results | No change | New results. Old results stay as history. |
| `PROJECT_STATUS.md`, line 25 (Pending item 2), line 43 (Frontend), line 88 (accessibility), line 184 (Assumptions) | "Written confirmation ... of the language"; the React stack; "A Python backend with a TypeScript browser client satisfies ..." | Pending item 2 no longer matches the decision not to ask. Reword it. | Update lines 43, 88 and 184. |
| `docs/HANDOFF.md`, line 32 | "Ask the instructor in writing whether a React and TypeScript front end is acceptable." | This line conflicts with the decision not to ask. Reword it. | Same. |
| `docs/presentation/QA_CHEATSHEET.md`, lines 26 and 27 | The answer to "why React and TypeScript?" with the line "Onay yoksa 'onay var' denmez." | No change | New answer. |
| `docs/presentation/slides.tex`, line 254 (the "Browser React SPA" box) and lines 417 and 418 | Architecture picture and test numbers | No change | Redraw. |
| `CLAUDE.md` (project), "Frontend principles" and "Commands" | `npm` commands, tokens, 1440/1280/768/390 px review | No change | Rewrite for the new technology. |

The PDF statement does not change. The report cap is 30 pages. `docs/HANDOFF.md`, line 24, says page 30 had about 30 percent free space. A new interface section must fit within it.

## 8. Not verified, and assumptions

- **Not verified:** how NiceGUI and Reflex behave on accessibility, tokens, CSRF, 390 px layout and the service worker (option b). The claim that they ship JavaScript (Vue/Quasar, React) is from general knowledge.
- **Not verified:** that a Python-only Tailwind build (the standalone program) works for our `index.css`. That `oapi-codegen` fits our `openapi.json`. That a Python Playwright binding runs our specs after a port.
- **Not verified:** whether Chrome still needs a service worker to offer install, and whether a manifest alone would count as a "mobile portal".
- **Not verified:** which of the 110 e2e specs depend on React behaviour, such as client-side navigation or toast timing. Each spec must be read.
- **Not verified:** the exact content of the compliance audit of 9 December. It is not in git. Only the cheatsheet cites it.
- **Not run:** the test suites. The Vitest (758) and Playwright (110) results are quoted from `docs/testing/TEST_REPORT.md`. Only the counts of files, lines, routes, tests and REST operations were re-counted for this document.
- **Not checked:** whether the backend rejects each rule that the browser also checks, except the three named in section 4.3 (rows 2, 3 and 8).
- **Assumption:** the PDF deadlines (11 December code and report, 12 December slides) are as the PDF states. We do not know the instructor's behaviour after the deadline.
- **Assumption:** effort numbers use one developer who knows FastAPI and this codebase. Teams of several people shorten the calendar time but not the person-days, and they add coordination.
- **Online lookups of 2026-12-11** (PyPI JSON for `nicegui`, `reflex`, `jinja2`; npm registry for `htmx.org`; GitHub API for `a-h/templ`, `zauberzeug/nicegui`, `reflex-dev/reflex`) sent no project data. These facts can change.
