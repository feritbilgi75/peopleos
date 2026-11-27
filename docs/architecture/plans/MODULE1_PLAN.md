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

## 3. Vertical slices

Common rules for all slices:

- All endpoints sit under `/api/v1/hr/...`. Writes need CSRF (`csrf_protect`), like Module 4.
- Every endpoint uses `require(Permission.X)`. The service then applies the resource rule from the slice's `policy` helpers.
- A resource denial writes `access.denied` with a reason, commits, then returns 403. Use the existing `_committing_denials` pattern.
- A missing record returns 404. A record outside the caller's scope also returns 403 with audit, as the directory does today.
- Pay and bank values never reach logs. The log formatter is allow-listed already; no new log fields.
- "HR" below means `hr_specialist` and `hr_admin`. `system_admin` and `auditor` get no Module 1 data permission.
- Same-module FKs are allowed (as today). No FK points to a table of another module.

### 3.1 HRIS: employee information (PDF 1.2.1)

**Stories.**
- As HR, I hire a new employee with a contract, so the record exists from day one.
- As HR, I edit job data. Each change leaves a job history row.
- As HR, I add qualifications and personnel documents to an employee file.
- As HR admin, I terminate an employee. The record stays and is marked terminated.
- As an employee, I see my own contract, job history, qualifications and documents.

**Tables.**

| Table | Columns | Notes |
|---|---|---|
| `hr_employee` (new columns) | `status` (`active`/`terminated`, default `active`), `termination_date` null, `termination_reason` null, `position_id` null | `position_id` is added by WP-1b (org) |
| `hr_contract` | id, employee_id, contract_type (`permanent`/`fixed_term`/`internship`), start_date, end_date null, weekly_hours, probation_end null, status (`active`/`ended`), created_by_user_id, created_at | one `active` contract per employee (partial unique index; on SQLite a service check) |
| `hr_job_history` | id, employee_id, effective_date, change_type (`hire`/`promotion`/`transfer`/`title_change`/`manager_change`/`termination`), job_title, department_id, manager_id null, position_id null, note null, recorded_by_user_id, recorded_at | append-only |
| `hr_qualification` | id, employee_id, kind (`degree`/`certificate`/`language`/`licence`), title, issuer, awarded_on, expires_on null | |
| `hr_document` | id, employee_id, category (`contract`/`id_copy`/`certificate`/`payslip`/`other`), title, filename, content_type, size_bytes, sha256, content (bytes), visibility (`employee`/`hr_only`), uploaded_by_user_id, uploaded_at, deleted_at null | soft delete only |

**API.**

| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/hr/employees` | `employee:write` | hire: employee + contract + `hire` history row in one transaction |
| PATCH | `/hr/employees/{id}` | `employee:write` | job title, department, manager, location, employment type; writes a history row |
| POST | `/hr/employees/{id}/terminate` | `employee:terminate` | date and reason; ends the active contract |
| GET | `/hr/employees/{id}/contracts` | `directory:read` | self or HR |
| POST | `/hr/employees/{id}/contracts` | `employee:write` | new contract ends the previous active one |
| GET | `/hr/employees/{id}/job-history` | `directory:read` | self, line manager chain, or HR |
| GET | `/hr/employees/{id}/qualifications` | `directory:read` | self, manager chain, or HR |
| POST | `/hr/employees/{id}/qualifications` | `employee:write` | |
| DELETE | `/hr/employees/{id}/qualifications/{qid}` | `employee:write` | |
| GET | `/hr/employees/{id}/documents` | `directory:read` | self sees `employee` visibility; HR sees all |
| POST | `/hr/employees/{id}/documents` | `document:manage` | multipart upload |
| GET | `/hr/employees/{id}/documents/{did}` | `directory:read` | download; same rule as list |
| DELETE | `/hr/employees/{id}/documents/{did}` | `document:manage` | soft delete |

**Access rules** (`hris/policy` helpers, built on `core_hr.policy.relationship`).

| Resource | Self | Manager (report) | Other employee | HR |
|---|---|---|---|---|
| Contract | read | no | no | read, write |
| Job history | read | read | no | read |
| Qualifications | read | read | no | read, write |
| Document (`employee`) | read | no | no | read, write |
| Document (`hr_only`) | no | no | no | read, write |
| Terminate | no | no | no | `hr_admin` only |

HR cannot edit their own job record or terminate themselves. That returns 403 with reason `self_change`.

**Audit events.** `hr.employee.hired`, `hr.employee.updated` (changed field names only, no values), `hr.employee.terminated`, `hr.contract.created`, `hr.qualification.added`, `hr.qualification.removed`, `hr.document.uploaded`, `hr.document.downloaded` (non-self reads only), `hr.document.deleted`, plus `access.denied`.

**Screens.**
- `/people/new`: hire form (person, job, contract).
- `/people/:id`: employee file with tabs Profile, Job, Contracts, Qualifications, Documents. It replaces the profile drawer of `/directory` for HR. The directory keeps its list.
- Terminate dialog on the Job tab.

**Validation and failures.**
- Work e-mail unique (409 `email_taken`). Employee number generated by the server.
- `start_date <= end_date`; fixed-term needs `end_date`; permanent must not have one (422).
- Manager must exist, be active and not create a cycle (422 `manager_cycle`).
- Terminate: date not before hire date; already terminated returns 409.
- Upload: max 2 MB, types PDF/PNG/JPEG checked by magic bytes, not by extension (422 `file_type`). Filename stripped of paths.
- Edits on a terminated employee return 409 `terminated`.

**Acceptance.**
- HR hires a person; the person appears in `/directory` search and has one active contract and one `hire` history row.
- An employee cannot read another employee's contract (403 + `access.denied`).
- A manager reads a report's job history but not the report's contract or documents.
- A terminated employee drops out of search but `GET /directory/employees/{id}` still works.

**Tests** (`tests/core_hr/test_hris_api.py`, `tests/core_hr/test_hris_domain.py`).
- `test_hire_creates_employee_contract_and_history`
- `test_hire_rejects_duplicate_work_email`
- `test_fixed_term_contract_requires_end_date`
- `test_update_writes_job_history_row_per_change`
- `test_manager_change_rejects_cycle`
- `test_hr_cannot_edit_own_job_record`
- `test_terminate_requires_hr_admin`
- `test_terminated_employee_excluded_from_search_but_readable`
- `test_employee_reads_own_contract_not_others`
- `test_manager_reads_report_job_history_not_contract`
- `test_document_upload_rejects_wrong_magic_bytes`
- `test_document_upload_rejects_oversize_file`
- `test_hr_only_document_hidden_from_employee`
- `test_document_download_by_hr_is_audited`
- `test_audit_details_never_contain_field_values`

### 3.2 Organisation and positions (PDF 1.2.2)

**Stories.**
- As any employee, I browse the org chart and see who reports to whom.
- As HR admin, I create departments and sub-departments and set the head.
- As HR admin, I define positions with a budgeted headcount and assign people to them.
- As HR or a department head, I see headcount: budgeted, filled and open per department.

**Tables.**

| Table | Columns | Notes |
|---|---|---|
| `hr_department` (new column) | `parent_id` null | self-FK; tree, no cycles |
| `hr_position` | id, code (unique), title, department_id, pay_grade, budgeted_fte (numeric 4,1), reports_to_position_id null, status (`active`/`frozen`/`closed`), created_at | |
| `hr_employee` (new column) | `position_id` null | FK to `hr_position` |

Headcount is computed, not stored: filled FTE = active employees on the position (part-time counts 0.5).

**API.**

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/hr/org/tree` | `directory:read` | departments with parent, head and member count |
| GET | `/hr/org/chart/{employee_id}` | `directory:read` | manager chain up, direct reports down (basic fields only) |
| POST | `/hr/org/departments` | `org:manage` | |
| PATCH | `/hr/org/departments/{id}` | `org:manage` | name, parent, head |
| GET | `/hr/org/positions` | `org:read` | filter by department, status |
| POST | `/hr/org/positions` | `org:manage` | |
| PATCH | `/hr/org/positions/{id}` | `org:manage` | title, grade, FTE, status |
| PUT | `/hr/employees/{id}/position` | `org:manage` | assign; writes `transfer` history row if department changes |
| PUT | `/hr/employees/{id}/manager` | `org:manage` | reporting line change; writes `manager_change` history row |
| GET | `/hr/org/headcount` | `headcount:read` | per department: budgeted, filled, open, variance |

**Access rules.**
- Org tree and chart: every role with `directory:read`. Only basic profile fields.
- Positions: `org:read` (managers and HR). Employees do not see vacancies or grades.
- Headcount: HR sees all departments. A manager sees only departments they head (`hr_department.head_employee_id`). Others get 403 + `access.denied` reason `not_department_head`.
- Writes: `hr_admin` only.

**Audit events.** `hr.department.created`, `hr.department.updated`, `hr.position.created`, `hr.position.updated`, `hr.position.assigned`, `hr.reporting_line.changed`.

**Screens.**
- `/org`: org tree (departments) and a chart panel for one person.
- `/org/positions`: position list with status pills and an edit dialog.
- `/org/headcount`: table per department (no KPI cards).

**Validation and failures.**
- Department parent cannot be itself or a descendant (422 `department_cycle`).
- Department head must be an active employee.
- Position code unique (409). `budgeted_fte` > 0 and ≤ 50.
- Assigning to a `frozen` or `closed` position returns 409 `position_closed`.
- Assigning beyond budget returns 409 `over_budget` unless `allow_over_budget=true` is sent by HR admin. The override is audited.
- Reporting line: no cycle, manager active, not self (422).

**Acceptance.**
- Org tree returns every department exactly once with correct parent.
- Moving an employee to a new manager changes `reports_of()` results for both managers at once. Module 4 approval routing follows the new line with no code change.
- Headcount numbers equal a manual count over seed data.

**Tests** (`tests/core_hr/test_org_api.py`, `tests/core_hr/test_org_domain.py`).
- `test_org_tree_lists_each_department_once`
- `test_department_parent_cycle_rejected`
- `test_chart_shows_chain_and_reports_with_basic_fields_only`
- `test_position_code_unique`
- `test_assign_to_frozen_position_rejected`
- `test_assign_over_budget_needs_override_and_is_audited`
- `test_reporting_line_change_updates_reports_of`
- `test_reporting_line_change_rejects_cycle`
- `test_headcount_matches_manual_count`
- `test_manager_sees_headcount_of_own_department_only`
- `test_employee_cannot_list_positions`
- `test_workflow_routing_follows_new_manager` (in `tests/core_hr`, uses the Module 4 API, no Module 4 test edited)
