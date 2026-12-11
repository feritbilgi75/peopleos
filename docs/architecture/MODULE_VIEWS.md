# Module Views

Module views show **implementation units** and their static relations (course slides "Module Styles": *is part of*, *depends on / uses / allowed to use*, *is a*). They say nothing about runtime processes or network connections — those are in the C&C and allocation views.

## 1. Decomposition style

![Decomposition](../diagrams/rendered/module-decomposition.svg)

*Elements:* system, subsystems, modules, sub-modules. *Relation:* **is part of** (undirected tree edge from parent to child). *Fill:* implementation status (legend in the diagram).

| Element | Responsible for | Source location |
|---|---|---|
| Shared platform | Cross-cutting services used by every module | `backend/app/core`, `backend/app/platform` |
| Identity & Access | Authentication, sessions, RBAC | `backend/app/platform/identity` |
| Audit | Tamper-evident security log | `backend/app/platform/audit`, `platform/audit_api.py` |
| Module catalogue | Product map + status | `backend/app/platform/catalogue` |
| Kernel | Config, DB, errors, logging, metrics, limiter | `backend/app/core` |
| 1. Core HR | **Implemented** (28 Nov 2026): HRIS, organisation, time and leave, payroll, self-service | `backend/app/modules/core_hr` (`hris/`, `org/`, `attendance/`, `payroll/`, `ess/`) |
| 2. Talent | **Implemented** (28 Nov 2026): recruiting, lifecycle, performance, learning, career. The `SkillsDirectory` port keeps its old shape. | `backend/app/modules/talent` (`recruiting/`, `lifecycle/`, `performance/`, `learning/`, `career/`) |
| 3. People Analytics | **Implemented** (28 Nov 2026): dashboard, planning, attrition, skills, scenarios. Reads other modules through ports. | `backend/app/modules/analytics` (`dashboard/`, `planning/`, `attrition/`, `skills/`) |
| 4. HR Experience & Automation | **Implemented**: `workflows`, `copilot` + `providers`, `decision`, `engagement` | `backend/app/modules/experience` |
| Notifications | Outbox, relay, in-app inbox | `backend/app/platform/notifications`, `backend/app/worker.py` |
| Web client | Presentation for all modules | `frontend/src` (`app/`, `layouts/`, `features/<area>/`, `components/ui/`, `services/`) |

Make-or-buy decisions recorded at this level: password hashing uses the Python standard library's scrypt (no third-party crypto); UI primitives bought (Radix); charts and LLMs bought behind ports.

## 2. Uses style

![Uses](../diagrams/rendered/module-uses.svg)

*Relation:* **A uses B** — A's correctness requires a correct B. Every edge in the diagram exists in code and is checked by `backend/tests/architecture/test_module_boundaries.py`. The diagram `module-uses.svg` was redrawn on 28 Nov 2026 from the dependency matrix and the `ports.py` imports. The table and the matrix below agree with it.

Rules (executable):

1. Business modules use each other **only through `ports`** (`test_cross_package_imports_use_public_interfaces_only`).
2. The platform never uses a business module (`test_platform_does_not_depend_on_business_modules`).
3. The kernel uses nothing above it (`test_core_kernel_depends_on_nothing_above_it`).
4. No package cycles (`test_no_cycles_between_packages`). This test found an `identity ↔ audit` cycle during development. Identity records audit events, and the audit router needed the auth of identity. The fix moved the audit router to its own presentation unit `platform/audit_api.py`.
5. ORM models are imported only inside their owning package (`test_only_adapters_and_repositories_touch_other_modules_tables`) — data ownership.

Dependency Structure Matrix (implemented packages; row uses column):

| uses → | core | audit | identity | notifications | catalogue | core_hr | talent | experience | analytics |
|---|---|---|---|---|---|---|---|---|---|
| **core** | — | | | | | | | | |
| **audit** | ● | — | | | | | | | |
| **identity** | ● | ● | — | | | | | | |
| **notifications** | ● | | ● | — | | | | | |
| **catalogue** | | | ● | | — | | | | |
| **core_hr** | ● | ● | ● | | | — | | | |
| **talent** | ● | ● | ● | ● | | ● (ports) | — | | |
| **experience** | ● | ● | ● | ● | | ● (ports) | ● (ports) | — | |
| **analytics** | ● | ● | ● | | | ● (ports) | ● (ports) | ● (ports) | — |

The dots between business modules come from the dependency matrix in `test_module_boundaries.py` (`MODULE_DEPENDENCIES`): `core_hr` uses no business module, `talent` uses `core_hr`, `experience` uses `core_hr` and `talent`, `analytics` uses the other three. The test fails when a module imports another module outside this matrix. The platform dots come from a search of the imports on 28 Nov 2026: `core_hr` and `analytics` import `audit` and `identity`. `talent` and `experience` also import `notifications`. Module 1 and Module 3 publish no outbox events.

Lower-triangular in this order: no cycles (also test-enforced). Incremental build order: kernel → audit → identity → notifications / catalogue → Core HR → Talent → Module 4 → People Analytics. Module 4 sub-packages (`workflows`, `copilot`, `decision`, `engagement`) form one architectural unit; the Copilot reads `workflows.repository` to report the asker's own requests.

Ports between the business modules, with their consumers, are listed in [`MODULE_CATALOGUE.md`](MODULE_CATALOGUE.md#ports-between-modules-implemented). There are 25 ports (19 on 28 Nov 2026; `JobMoves`, `RecruitmentShortlist` and `StaffingSignals` added on 2026-12-10; `LeaveRequests`, `AccountAdmin` and `BenefitsDirectory` added on 2026-12-11). `AccessProvisioner` is a port inside Module 2 and adds no edge between modules. Five are not yet read by another module (see the catalogue). Five are write ports: `LeaveLedger.book`, `EmployeeLifecycle.hire`/`terminate`, `JobMoves.apply`, `LeaveRequests` (create, cancel and decide) and `AccountAdmin` (close a sign-in, change its e-mail and name). Module 3 uses `RoleMatcher` from Module 4, so the matrix has a dependency from `analytics` to `experience`. `StaffingSignals` is a port that Module 4 owns and Module 3 implements, so it adds no edge from `experience` to `analytics`. `LeaveRequests` works the same way in the other direction: Module 1 owns the contract and Module 4 implements it with the workflow engine (`experience/workflows/adapters.py`, wired in `container.py`), so Module 1 can start and decide leave requests while the matrix still says that `core_hr` uses no business module (dependency inversion). `AccountAdmin` belongs to the platform (`platform/identity/accounts.py`): Modules 1 and 2 use it like any other platform service, and the identity package stays the only writer of `identity_user` and `identity_session`.

## 3. Layered style

![Layers](../diagrams/rendered/layered.svg)

*Relation:* **allowed to use**, from a higher layer to a lower one. A layer is a set of files inside every module; the layers partition each module completely.

| Layer | Contents | May use | Must not use |
|---|---|---|---|
| Presentation | `api.py`, `deps.py`, Pydantic schemas | Application, Kernel | ORM directly for writes |
| Application | `service.py` | Domain, Infrastructure (repositories/ports), Kernel | FastAPI, Starlette |
| Domain | `permissions.py`, `policy.py`, `ports.py`, `audit/domain.py`; Module 4: `state_machine.py`, `forms.py`, `intents.py`, `text.py`, `knowledge.py`, `scoring.py`, `sentiment.py`, `aggregation.py`; Modules 1–3: the pure files of each slice (for example `payroll/calc.py`, `attendance/domain.py`, `recruiting/screening.py`, `performance/cycle.py`, `attrition/ml.py`). `test_module_boundaries.py` lists them in `DOMAIN_FILES` and fails when a pure file is missing from the list. | Python stdlib, other domain files | FastAPI, SQLAlchemy, Pydantic, I/O |
| Infrastructure | `models.py`, `repository.py`, `adapters.py` | Domain (implements ports), Kernel | Presentation |
| Kernel | `app/core/*` | stdlib, SQLAlchemy, Starlette | platform, modules |

The browser client is a separate layered unit: `features/*` (pages) → `components/ui` (presentation primitives) → `services/api.ts` (typed HTTP client generated from OpenAPI) → `fetch`. Layer dependencies are **not** network communication; the HTTP boundary between client and server appears in the C&C view.

## 4. Data model style

![ERD](../diagrams/rendered/erd.svg)

Implemented physical schema: 109 tables in 28 Alembic revisions, with the single head `merge_wave3_heads` (the chain is in [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md)). The diagram `erd.svg` is an overview with the key tables of the platform and of every module. The diagram sources were updated by hand on 2026-12-10 and 2026-12-11 for the new tables, columns and ports: `erd-module1` draws all 26 `hr_` tables (with `hr_overtime_paid_week`), `erd-module3` shows the three new columns of `pa_forecast_run` (`content_hash`, `idempotency_key`, `request_hash`), `erd.svg` counts 109 tables and shows only key tables (`hr_overtime_paid_week` is counted, not drawn there; `identity_activation`, `ta_application_cv`, `ta_access_request`, `ta_lifecycle_file` and `pa_output_entry` are drawn), `module-uses` draws the `LeaveRequests`, `AccountAdmin` and `BenefitsDirectory` arrows, and `cc-full` and `cc-prototype` show the `BenefitsDirectory` port, the optional access webhook and five scheduled jobs (`cc-prototype`: 25 adapters and 109 tables). The wave-3 diagrams (CV file, access request, case files, output entry, BenefitsDirectory) were re-rendered on 2026-12-11 with the WebAssembly build of Graphviz, so their layout can differ a little from the older ones. Per-module diagrams: [erd-module1](../diagrams/rendered/erd-module1.svg) (Core HR, 26 tables in the diagram, 26 in the code), [erd-module2](../diagrams/rendered/erd-module2.svg) (Talent overview, 49 tables in the diagram, 49 in the code) with five sheets ([recruiting](../diagrams/rendered/erd-module2-recruiting.svg), [lifecycle](../diagrams/rendered/erd-module2-lifecycle.svg), [performance](../diagrams/rendered/erd-module2-performance.svg), [learning](../diagrams/rendered/erd-module2-learning.svg), [career](../diagrams/rendered/erd-module2-career.svg)), [erd-module3](../diagrams/rendered/erd-module3.svg) (People Analytics, 8 tables) and [erd-module4](../diagrams/rendered/erd-module4.svg) (HR Experience). The data dictionary lists all of them with owner, keys, constraints and privacy class: [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md).

Table counts by prefix on 2026-12-11, counted from the `__tablename__` lines of the models: `hr_` 26, `ta_` 49, `pa_` 8, `xp_` 19, plus 7 platform tables of identity (3), audit (2) and notifications (2) (109 in all). On 28 Nov 2026 the counts were 24, 45, 7 and 17 (99 in all).

Cross-module references (`identity_user.employee_id → hr_employee.id`, `audit_event.actor_user_id → identity_user.id`) are **logical** (no FK) so each module's tables can be migrated or extracted independently (ADR-004). Integrity is preserved by the owning module's API (accounts are provisioned from HR records) and checked by the seed and tests. Within a module, invariants are database constraints: unique e-mail, unique token hash, `annual_base > 0`, `0 ≤ used_days ≤ entitled_days`, unique `(employee, leave_type, year)`. The new modules add more, for example one active contract per employee and one active attrition model. The data dictionary names each constraint per table.
