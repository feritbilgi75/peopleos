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
