# Module 1 implementation plan: Core HR & Workforce Administration

Status: plan, 28 Nov 2026. Deadline: 11 Dec 2026 (14 days).
Source: PDF §1.2.1–1.2.5. On 27 Nov 2026 the instructor asked for all four modules.
This plan turns the `core_hr` fixture into a real module. It does not change Module 4 behaviour.

## 1. Current state

### 1.1 What the fixture provides

The package `backend/app/modules/core_hr` holds four tables. All rows come from `app/seed.py` (seed 411, 240 employees).

| Table | Columns (today) | Notes |
|---|---|---|
| `hr_department` | id, code, name, head_employee_id | head is a plain int, no FK |
| `hr_employee` | number, names, work_email, job_title, department_id, manager_id, location, hire_date, employment_type, birth_date, phone, home_city | FKs to `hr_department` and to itself (same module) |
| `hr_compensation` | employee_id (PK), currency, annual_base, bonus_target_pct, pay_grade, effective_from | one row per employee, no history |
| `hr_leave_balance` | employee_id, leave_type, year, entitled_days, used_days | unique (employee, type, year); check `used_days <= entitled_days` |

Code in the package:

- `ports.py`: DTOs `DepartmentDTO`, `EmployeeDTO`, `CompensationDTO`, `LeaveBalanceDTO`. Protocols `CoreHRDirectory` and `LeaveLedger`. Exception `InsufficientLeave`.
- `adapters.py`: `SqlCoreHRDirectory` and `SqlLeaveLedger`. `book()` locks the balance row with `FOR UPDATE`.
- `policy.py`: `ProfileView` (none/basic/full), `relationship`, `profile_view`, `can_read_compensation`, `can_read_leave`.
- `service.py`: `DirectoryService` (search, profile, compensation, leave, departments). Writes `access.denied` and `data.sensitive_read`.
- `api.py`: read-only router `/api/v1/directory` with five GET endpoints.

There are no write endpoints. Nothing edits an employee, a department or pay after the seed runs.

Existing permissions used: `directory:read`, `employee:read:team`, `employee:read:all`, `compensation:read:all`.

Existing audit event types (`platform/audit/domain.py`): `auth.*`, `access.denied`, `data.sensitive_read`.

Frontend: one page, `features/directory/DirectoryPage.tsx`, at `/directory`. The menu also links `/modules/core-hr` to an "architecture only" page.

### 1.2 How Module 4 depends on it

Module 4 reaches Core HR only through `Ports` in `app/container.py`:

```python
core_hr: Callable[[Session], CoreHRDirectory] = SqlCoreHRDirectory
leave_ledger: Callable[[Session], LeaveLedger] = SqlLeaveLedger
```

| Consumer | Port method used | Purpose |
|---|---|---|
| `experience/workflows/service.py` | `get`, `leave_balances`, `reports_of` | validate leave request; manager scope; approver routing |
| `experience/workflows/service.py` `_book_leave` | `LeaveLedger.book` | deduct days when the final approval lands, same transaction |
| `experience/copilot/service.py` | `search`, `leave_balances`, `compensation` | the asker's own facts; refuse questions about named people |
| `experience/decision/service.py` | `get`, `search`, `reports_of`, `EmployeeDTO` | scope and subjects of talent decisions |
| `experience/engagement/service.py` | `get`, `search`, `departments` | department of respondent; survey audience; recognition target |
| `app/seed.py` `seed_demo_activity` | both adapters | demo requests |
| `tests/module4/test_decision_api.py`, `test_decision_match_equivalence.py` | `SqlCoreHRDirectory` directly | test helpers |

`tests/architecture/test_module_boundaries.py` lets another business module import only the `ports` submodule of `core_hr`. ORM models stay inside the package. `core_hr.policy` and `core_hr.ports` are listed as pure domain files.

## 2. Migration strategy

Goal: turn the fixture into a real module with write paths. Module 4 code and its tests must not change. The 390 existing tests stay green after every work package.

### 2.1 Rules that protect Module 4

1. **Ports are additive only.** `CoreHRDirectory`, `LeaveLedger`, `InsufficientLeave` and the four DTOs keep their names, fields and signatures. New needs get new DTOs and new Protocols in `core_hr/ports.py` (section 8).
2. **Existing tables keep their columns.** New columns on `hr_employee` and `hr_department` are nullable or have a server default. No rename, no drop.
3. **`hr_leave_balance` stays the balance of record.** `SqlLeaveLedger.book()` keeps its signature and its `FOR UPDATE` lock. It also inserts one `hr_leave_entry` row (source `workflow`) in the same transaction.
4. **`search()` keeps its meaning for current data.** Terminated employees drop out of `search()` but `get()` still returns them. The default seed terminates nobody, so Module 4 counts do not move.
5. **The `/api/v1/directory` router stays.** Its five GET endpoints and response shapes do not change. New endpoints live under `/api/v1/hr`.
6. **Leave requests stay in Module 4.** The Module 4 leave workflow already validates and approves leave. Module 1 does not build a second leave approval. It owns balances, the leave ledger, absences, attendance and overtime.
7. **Composition root wiring stays.** `Ports.core_hr` and `Ports.leave_ledger` keep their defaults. New ports are added next to them.

### 2.2 Package layout

`_package()` in the architecture test treats everything under `app.modules.core_hr` as one unit. Sub-packages may import each other freely, as `experience/*` does today.

```
backend/app/modules/core_hr/
  models.py          # existing 4 tables (gains nullable columns only)
  ports.py           # existing + new DTOs and Protocols (additive)
  adapters.py        # existing adapters + adapters for new ports
  policy.py          # existing rules + shared self/team/HR helpers
  service.py, api.py # existing directory service and router, unchanged
  events.py          # Module 1 audit event names (string constants)
  hris/        api.py service.py repository.py models.py domain.py
  org/         api.py service.py repository.py models.py domain.py
  attendance/  api.py service.py repository.py models.py domain.py
  payroll/     api.py service.py repository.py models.py domain.py calc.py
  ess/         api.py service.py   # no own tables
```

`domain.py`, `events.py` and `payroll/calc.py` are pure. WP-0 adds them to `DOMAIN_FILES` in `tests/architecture/test_module_boundaries.py`. WP-0 also imports each new `models.py` in `app/models_registry.py` and mounts each new router in `app/api.py`.

Audit events: `AuditService.record()` takes a plain string, as Module 4's `workflow.*` events show. Module 1 events are string constants in `core_hr/events.py`. The platform enum does not change.

### 2.3 Seed and adapters

- `seed()` keeps its existing random draws in the same order. New data uses a second generator, `random.Random(412)`. Existing values (names, pay, balances) stay identical, so Module 4 tests do not shift.
- Each work package writes one seed function in its own file, for example `core_hr/org/seed.py: seed_org(db, rng, ...)`. Only WP-0 edits `app/seed.py` to call them, after the existing Core HR rows and before `seed_experience`.
- `_reset()` in `app/seed.py` gets the new tables, children first. WP-0 adds them all at once from the list in section 5.
- `SqlCoreHRDirectory` stays the adapter for Module 4. It reads the same tables, so it becomes "real" once write paths exist.
- Docs and UI stop calling the data a fixture. `SYNTHETIC_NOTICE` becomes "Fictional demo data." The data itself stays fictional (CLAUDE.md security rules).

### 2.4 Safety checks per work package

After each work package: `uv run pytest` on SQLite and Postgres, `ruff`, `mypy`, `alembic check`, then frontend `lint`, `typecheck`, `test` and `build`. A work package is not merged if it edits any Module 4 test.
