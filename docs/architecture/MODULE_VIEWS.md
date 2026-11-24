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
| 1. Core HR | Employee and organisation data (synthetic read-only adapter here) | `backend/app/modules/core_hr` |
| 2. Talent | Architecture only; synthetic skills and course fixture behind `SkillsDirectory` | `backend/app/modules/talent` |
| 3. People Analytics | Architecture only | — |
| 4. HR Experience & Automation | **Implemented**: `workflows`, `copilot` + `providers`, `decision`, `engagement` | `backend/app/modules/experience` |
| Notifications | Outbox, relay, in-app inbox | `backend/app/platform/notifications`, `backend/app/worker.py` |
| Web client | Presentation for all modules | `frontend/src` (`app/`, `layouts/`, `features/<area>/`, `components/ui/`, `services/`) |

Make-or-buy decisions recorded at this level: password hashing uses the Python standard library's scrypt (no third-party crypto); UI primitives bought (Radix); charts and LLMs bought behind ports.

## 2. Uses style

![Uses](../diagrams/rendered/module-uses.svg)

*Relation:* **A uses B** — A's correctness requires a correct B. Solid green edges exist in code and are checked by `backend/tests/architecture/test_module_boundaries.py`; dashed edges are designed.

Rules (executable):

1. Business modules use each other **only through `ports`** (`test_cross_package_imports_use_public_interfaces_only`).
2. The platform never uses a business module (`test_platform_does_not_depend_on_business_modules`).
3. The kernel uses nothing above it (`test_core_kernel_depends_on_nothing_above_it`).
4. No package cycles (`test_no_cycles_between_packages`). This test found an `identity ↔ audit` cycle during development (identity records audit events; audit's router needed identity's auth); fixed by moving the audit router to its own presentation unit `platform/audit_api.py`.
5. ORM models are imported only inside their owning package (`test_only_adapters_and_repositories_touch_other_modules_tables`) — data ownership.

Dependency Structure Matrix (implemented packages; row uses column):

| uses → | core | audit | identity | notifications | catalogue | core_hr | talent | experience |
|---|---|---|---|---|---|---|---|---|
| **core** | — | | | | | | | |
| **audit** | ● | — | | | | | | |
| **identity** | ● | ● | — | | | | | |
| **notifications** | ● | | ● | — | | | | |
| **catalogue** | | | ● | | — | | | |
| **core_hr** | ● | ● | ● | | | — | | |
| **talent** | ● | | | | | | — | |
| **experience** | ● | ● | ● | ● | | ● (ports) | ● (ports) | — |

Lower-triangular in this order: no cycles (also test-enforced). Incremental build order: kernel → audit → identity → notifications / catalogue → Core HR and talent fixtures → Module 4. Module 4 sub-packages (`workflows`, `copilot`, `decision`, `engagement`) form one architectural unit; the Copilot reads `workflows.repository` to report the asker's own requests.

## 3. Layered style

![Layers](../diagrams/rendered/layered.svg)

*Relation:* **allowed to use**, from a higher layer to a lower one. A layer is a set of files inside every module; the layers partition each module completely.

| Layer | Contents | May use | Must not use |
|---|---|---|---|
| Presentation | `api.py`, `deps.py`, Pydantic schemas | Application, Kernel | ORM directly for writes |
| Application | `service.py` | Domain, Infrastructure (repositories/ports), Kernel | FastAPI, Starlette |
| Domain | `permissions.py`, `policy.py`, `ports.py`, `audit/domain.py`; Module 4: `state_machine.py`, `forms.py`, `intents.py`, `text.py`, `knowledge.py`, `scoring.py`, `sentiment.py`, `aggregation.py` | Python stdlib, other domain files | FastAPI, SQLAlchemy, Pydantic, I/O |
| Infrastructure | `models.py`, `repository.py`, `adapters.py` | Domain (implements ports), Kernel | Presentation |
| Kernel | `app/core/*` | stdlib, SQLAlchemy, Starlette | platform, modules |

The browser client is a separate layered unit: `features/*` (pages) → `components/ui` (presentation primitives) → `services/api.ts` (typed HTTP client generated from OpenAPI) → `fetch`. Layer dependencies are **not** network communication; the HTTP boundary between client and server appears in the C&C view.

## 4. Data model style

![ERD](../diagrams/rendered/erd.svg)

Implemented physical schema (Alembic revisions `*_initial_platform_and_core_hr_fixture_.py` and `*_module_4_experience_notifications_and_.py`). Module 4 tables: [erd-module4](../diagrams/rendered/erd-module4.svg). Data dictionary, privacy classes and retention: [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md).

Cross-module references (`identity_user.employee_id → hr_employee.id`, `audit_event.actor_user_id → identity_user.id`) are **logical** (no FK) so each module's tables can be migrated or extracted independently (ADR-004). Integrity is preserved by the owning module's API (accounts are provisioned from HR records) and checked by the seed and tests. Within a module, invariants are database constraints: unique e-mail, unique token hash, `annual_base > 0`, `0 ≤ used_days ≤ entitled_days`, unique `(employee, leave_type, year)`.
