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

Goal: turn the fixture into a real module with write paths. Module 4 code and its tests must not change. All existing tests (about 390) stay green after every work package.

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
| `hr_employee` (new columns) | `status` (`active`/`terminated`, default `active`), `termination_date` null, `termination_reason` null, `position_id` null | all new columns on existing tables are added by WP-0 (section 5) |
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

### 3.3 Time, attendance and leave (PDF 1.2.3)

Leave *requests* and their approval stay in Module 4 (rule 2.1.6). This slice owns working time, absences, overtime, balances and flexible work.

**Stories.**
- As an employee, I clock in and out, or enter my hours for a day.
- As an employee, I submit my weekly timesheet. My manager approves or rejects it.
- As a manager, I see my team's hours and overtime for a week.
- As HR, I record an absence (sick, unpaid, unexcused). Sick days reduce the sick balance.
- As HR, I adjust a leave balance with a reason, and I run the yearly entitlement for next year.
- As an employee, I ask for a flexible arrangement (remote days, compressed week). My manager decides.
- As an employee, I see every change to my leave balance, not just the total.

**Tables.**

| Table | Columns | Notes |
|---|---|---|
| `hr_time_entry` | id, employee_id, work_date, clock_in null, clock_out null, minutes, source (`clock`/`manual`), timesheet_id null, created_at | at most one open clock entry per employee |
| `hr_timesheet` | id, employee_id, iso_year, iso_week, status (`draft`/`submitted`/`approved`/`rejected`), total_minutes, overtime_minutes, submitted_at null, decided_by_user_id null, decided_at null, decision_note null | unique (employee, iso_year, iso_week) |
| `hr_absence` | id, employee_id, kind (`sick`/`unpaid`/`unexcused`), start_date, end_date, days, note null, recorded_by_user_id, recorded_at | |
| `hr_leave_entry` | id, employee_id, leave_type, year, delta_days (signed), source (`workflow`/`absence`/`adjustment`/`entitlement`), reference null, reason null, created_by_user_id null, created_at | append-only ledger behind `hr_leave_balance` |
| `hr_flex_arrangement` | id, employee_id, kind (`remote_days`/`compressed_week`/`reduced_hours`), weekdays (e.g. `MON,FRI`), weekly_hours null, start_date, end_date null, status (`requested`/`approved`/`rejected`/`ended`), decided_by_user_id null, decided_at null | |

**Rules** (pure, in `attendance/domain.py`).
- Daily minutes = `clock_out - clock_in`, minus a 30-minute break when the span is over 6 hours.
- Weekly overtime = weekly minutes above 45 hours (2,700 minutes). The limit is a named constant; the data is fictional.
- Overtime above 270 hours per year is rejected at timesheet submit (422 `overtime_cap`).
- Balance invariant: `used_days` equals the sum of negative `hr_leave_entry` deltas for that key. A test checks it after every write path. The seed writes one opening entry (source `adjustment`, reason "opening balance") per existing balance, so the invariant holds from the start.
- Yearly entitlement: 14 days under 5 years of service, 20 days from 5 to 15 years, 26 days above 15. Same tenure rule style as the seed today (14/20), extended by one band.

**API.**

| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/hr/time/clock-in` | `time:record` | self only |
| POST | `/hr/time/clock-out` | `time:record` | self only |
| POST | `/hr/time/entries` | `time:record` | manual entry for a past day of an open week |
| GET | `/hr/time/timesheets/{employee_id}?week=YYYY-Www` | `time:record` | self, manager chain, or HR |
| POST | `/hr/time/timesheets/{id}/submit` | `time:record` | owner only |
| POST | `/hr/time/timesheets/{id}/decide` | `time:approve` | approve or reject with note |
| GET | `/hr/time/team?week=YYYY-Www` | `time:approve` | manager: reports; HR: any department via `department_id` |
| POST | `/hr/absences` | `time:manage` | books sick days through the ledger |
| GET | `/hr/absences?employee_id=` | `directory:read` | self, manager chain, or HR; `kind` hidden from managers (shown as "absent") |
| GET | `/hr/leave/{employee_id}/ledger?year=` | `directory:read` | same rule as `can_read_leave` |
| POST | `/hr/leave/adjustments` | `time:manage` | signed delta with reason |
| POST | `/hr/leave/entitlements/run` | `time:manage` | creates next year's balances; idempotent |
| POST | `/hr/flex` | `time:record` | self request |
| POST | `/hr/flex/{id}/decide` | `time:approve` | approve or reject |
| GET | `/hr/flex?employee_id=` | `time:record` | self, manager chain, or HR |

**Access rules.**

| Resource | Self | Manager (report) | Other | HR |
|---|---|---|---|---|
| Time entries, timesheet | read, write (draft only) | read | no | read |
| Timesheet decision | no (never own) | yes | no | yes |
| Absence record | read with kind | read without kind | no | read, write |
| Leave ledger | read | read | no | read, write |
| Flex arrangement | request, read | read, decide | no | read, decide |

A manager cannot decide their own timesheet or flex request (403, reason `self_decision`). This mirrors the Module 4 rule "never on your own request".

**Audit events.** `hr.timesheet.submitted`, `hr.timesheet.approved`, `hr.timesheet.rejected`, `hr.absence.recorded`, `hr.leave.adjusted`, `hr.leave.entitlement_run`, `hr.flex.requested`, `hr.flex.decided`. Clock-in and clock-out are not audited (high volume, not sensitive).

**Screens.**
- `/time`: my week. Clock button, day rows, totals, overtime, submit.
- `/time/team`: manager week view of reports with status pills and approve/reject.
- `/leave`: my balances and the ledger lines (where each change came from). Link to "Request leave" in Module 4.
- `/hr/absences`: HR list and record dialog.
- `/hr/leave-admin`: adjustments and the yearly entitlement run.
- Flexible work: a section on `/time` and in `/time/team`.

**Validation and failures.**
- Clock-in while an entry is open returns 409 `already_clocked_in`. Clock-out without one returns 409.
- No entry in the future. No entry in a week that is submitted or approved (409 `week_locked`).
- A day over 16 hours returns 422.
- Absence dates must not overlap another absence (409). Sick days above the remaining sick balance return 409 `insufficient_balance` through `InsufficientLeave`.
- Adjustment that would make `used_days` negative or above `entitled_days` returns 422 (the existing DB check also guards it).
- Entitlement run for a year that already has balances returns the existing count and creates nothing.

**Acceptance.**
- A 47-hour week shows 120 overtime minutes after approval.
- An approved Module 4 leave request creates one `hr_leave_entry` row with source `workflow` and the same `days`.
- The ledger sum equals `used_days` for every balance after seed and after each write.
- A manager sees "absent" for a report's sick day, not "sick".

**Tests** (`tests/core_hr/test_time_api.py`, `tests/core_hr/test_time_domain.py`, `tests/core_hr/test_leave_ledger.py`).
- `test_daily_minutes_deduct_break_after_six_hours`
- `test_weekly_overtime_above_45_hours`
- `test_overtime_annual_cap_rejected_on_submit`
- `test_double_clock_in_returns_409`
- `test_entry_in_locked_week_rejected`
- `test_manager_approves_report_timesheet`
- `test_manager_cannot_decide_own_timesheet`
- `test_employee_cannot_read_colleague_timesheet`
- `test_sick_absence_books_sick_balance`
- `test_sick_absence_beyond_balance_returns_409`
- `test_manager_sees_absence_without_kind`
- `test_book_writes_ledger_entry_with_workflow_source`
- `test_ledger_sum_equals_used_days_after_seed`
- `test_adjustment_requires_reason_and_is_audited`
- `test_entitlement_run_is_idempotent`
- `test_entitlement_tenure_bands`
- `test_flex_request_decided_by_manager_only`
- `test_concurrent_book_and_adjustment_keep_invariant` (Postgres, in `tests/reliability`)

### 3.4 Payroll and benefits (PDF 1.2.4)

All rates are fictional and simplified. The UI and the report say so. This is not a legal payroll engine.

**Stories.**
- As HR, I change an employee's salary with an effective date. The old value stays in history.
- As HR, I add a one-off bonus or a recurring deduction for an employee.
- As HR, I manage benefit plans and enrol employees.
- As HR, I calculate the monthly payroll run. A second HR person approves it.
- As an employee, I see my payslips once the run is approved.
- As HR admin, I download the statutory summary for a month.

**Tables.**

| Table | Columns | Notes |
|---|---|---|
| `hr_compensation` | unchanged | stays the *current* pay row read by `CompensationDTO` |
| `hr_pay_change` | id, employee_id, effective_from, annual_base, pay_grade, bonus_target_pct, reason, recorded_by_user_id, recorded_at | history; the latest effective row is copied into `hr_compensation` |
| `hr_bonus` | id, employee_id, period (`YYYY-MM`), amount, reason, created_by_user_id, created_at, payroll_run_id null | locked once a run uses it |
| `hr_deduction` | id, employee_id, kind (`advance`/`garnishment`/`union_fee`/`other`), monthly_amount, start_period, end_period null, created_by_user_id | |
| `hr_benefit_plan` | id, code (unique), name, kind (`meal`/`transport`/`health`/`pension`), monthly_value, employer_cost, taxable (bool), active | |
| `hr_benefit_enrollment` | id, employee_id, plan_id, start_period, end_period null | one open enrolment per plan per employee |
| `hr_payroll_run` | id, period (unique), status (`draft`/`calculated`/`approved`), calculated_by_user_id null, calculated_at null, approved_by_user_id null, approved_at null, employee_count, total_gross, total_net, total_employer_cost | |
| `hr_payslip` | id, run_id, employee_id, department_id, gross, taxable_base, employee_ssi, employee_unemployment, income_tax, stamp_tax, other_deductions, net, employer_ssi, employer_unemployment, bank_last4 null | unique (run_id, employee_id); `bank_last4` copied from `hr_bank_account` (3.5) |
| `hr_payslip_line` | id, payslip_id, code, label, kind (`earning`/`deduction`/`employer`), amount | |

**Calculation** (`payroll/calc.py`, pure, `Decimal`, round half up to 0.01).

1. Base pay = `annual_base / 12` from the pay row effective on the first day of the period.
2. Gross = base pay + bonuses of the period + taxable benefit values.
3. Social security base = gross, capped at a ceiling constant.
4. Employee social security 14%, employee unemployment 1% of that base.
5. Income tax base = gross − employee social security − employee unemployment.
6. Income tax uses cumulative yearly brackets: 15%, 20%, 27%, 35%, 40%. Thresholds are named constants. Cumulative base comes from earlier approved runs of the same year.
7. Stamp tax 0.759% of gross.
8. Other deductions = active `hr_deduction` rows for the period. Net may not drop below zero (422 `negative_net`, run stays `draft`).
9. Net = gross − employee contributions − income tax − stamp tax − other deductions. Non-taxable benefits are listed but not added to net pay.
10. Employer cost = gross + employer social security 15.5% + employer unemployment 2% + benefit employer cost.

Unit tests pin each step with hand-worked examples. One example per bracket boundary.

**Statutory summary report.** For one approved run: per department and in total, headcount, gross, social security base, employee and employer social security, employee and employer unemployment, income tax, stamp tax and net. JSON for the screen, CSV for download. Totals equal the sum of payslips to the cent.

**API.**

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/hr/payroll/employees/{id}/pay-history` | `directory:read` | self or HR (`can_read_compensation`) |
| POST | `/hr/payroll/employees/{id}/pay-changes` | `payroll:manage` | |
| POST | `/hr/payroll/bonuses` | `payroll:manage` | |
| POST | `/hr/payroll/deductions` | `payroll:manage` | |
| GET, POST | `/hr/payroll/benefit-plans` | `payroll:read` / `payroll:manage` | |
| PATCH | `/hr/payroll/benefit-plans/{id}` | `payroll:manage` | |
| POST | `/hr/payroll/enrollments` | `payroll:manage` | |
| GET | `/hr/payroll/employees/{id}/benefits` | `directory:read` | self or HR |
| POST | `/hr/payroll/runs` | `payroll:manage` | create draft for a period |
| POST | `/hr/payroll/runs/{id}/calculate` | `payroll:manage` | draft or calculated → calculated; replaces payslips |
| POST | `/hr/payroll/runs/{id}/approve` | `payroll:approve` | four eyes |
| GET | `/hr/payroll/runs` and `/runs/{id}` | `payroll:read` | totals and payslip list |
| GET | `/hr/payroll/runs/{id}/statutory-report` | `payroll:report` | `?format=csv` for download |
| GET | `/hr/payroll/payslips/me` | `directory:read` | own payslips from approved runs only |
| GET | `/hr/payroll/payslips/{id}` | `directory:read` | owner (approved only) or HR |

**Access rules.**
- Managers never see pay data. This keeps the current rule in `can_read_compensation`.
- HR (`payroll:read`, `payroll:manage`) sees every run and payslip. Each non-self payslip or pay-history read writes `data.sensitive_read`.
- Approve needs `payroll:approve` (`hr_admin`) **and** a user other than the one who last calculated the run. Otherwise 403, reason `self_approval`.
- HR cannot add a pay change, bonus or deduction for themselves (403, reason `self_change`).
- Employees see only their own payslips, only from approved runs. A draft payslip returns 404.

**Audit events.** `hr.pay.changed` (no amounts), `hr.bonus.created`, `hr.deduction.created`, `hr.benefit_plan.created`, `hr.benefit_plan.updated`, `hr.benefit.enrolled`, `hr.payroll.calculated`, `hr.payroll.approved`, `hr.payroll.report_exported`, plus `data.sensitive_read` and `access.denied`.

**Screens.**
- `/payroll`: run list with status pills; create run for a period.
- `/payroll/runs/:id`: totals, payslip table, calculate and approve buttons, link to the report.
- `/payroll/runs/:id/report`: statutory summary table and CSV download.
- `/payroll/benefits`: plans and enrolments.
- `/people/:id` gets a Pay tab for HR: pay history, bonuses, deductions, benefits.
- `/me/payslips`: my payslips and one payslip detail view (self-service, see 3.5).

**Validation and failures.**
- Period format `YYYY-MM`; only one run per period (409 `run_exists`).
- Calculate or edit after approve returns 409 `run_locked`. Bonuses and deductions used by an approved run cannot change.
- Runs must be approved in period order within a year (409 `previous_run_open`), so cumulative tax is correct.
- Pay change `annual_base > 0` (DB check exists); `effective_from` not before hire date.
- Enrolment in an inactive plan returns 409. Duplicate open enrolment returns 409.
- Terminated employees are paid only for periods that start before the termination date.

**Acceptance.**
- A hand-worked example payslip matches the API to the cent.
- Report totals equal the payslip sums for every column.
- Demo flow: the HR specialist (Selin) calculates and the HR admin approves. If the HR admin recalculates, the same admin can no longer approve that run.
- An employee sees their payslip after approval and gets 404 before it.
- A manager gets 403 on a report's payslip, and the denial is in the audit log.

**Tests** (`tests/core_hr/test_payroll_calc.py`, `tests/core_hr/test_payroll_api.py`).
- `test_gross_includes_bonus_and_taxable_benefits`
- `test_social_security_base_capped_at_ceiling`
- `test_income_tax_crosses_bracket_with_cumulative_base`
- `test_stamp_tax_on_gross`
- `test_net_never_negative`
- `test_non_taxable_benefit_not_in_gross`
- `test_rounding_half_up_to_cent`
- `test_employer_cost_components`
- `test_pay_change_updates_current_compensation_and_keeps_history`
- `test_hr_cannot_change_own_pay`
- `test_run_calculation_creates_one_payslip_per_active_employee`
- `test_terminated_employee_excluded_after_termination`
- `test_calculator_cannot_approve_own_run`
- `test_approved_run_is_locked`
- `test_runs_approved_in_period_order`
- `test_statutory_report_totals_equal_payslip_sums`
- `test_statutory_report_csv_download_is_audited`
- `test_employee_sees_only_own_approved_payslips`
- `test_manager_denied_report_payslip_and_audited`
- `test_payroll_logs_contain_no_amounts` (in `tests/security`)

### 3.5 Employee self-service (PDF 1.2.5)

ESS is the self and team view over 3.1–3.4. It adds a few self-service transactions of its own. "Submit requests" reuses the Module 4 request catalogue; ESS links to it. "Mobile portal" means the same web app, verified at 390 px. A native app is out of scope (risk R6).

**Stories.**
- As an employee, I open "My HR" and see my job, contract, manager, balances, latest payslip and open requests on one page.
- As an employee, I update my phone, home city and emergency contact myself.
- As an employee, I ask to change my bank account. HR approves it before payroll uses it.
- As an employee, I upload a personal document (for example a certificate) to my file and download my own documents.
- As a manager, I open "My team" and see my reports' leave, timesheets and pending decisions.

**Tables.** ESS owns no tables. The bank tables live in `payroll/models.py` because payroll reads them.

| Table | Columns | Notes |
|---|---|---|
| `hr_employee` (new columns, WP-0) | `emergency_contact_name` null, `emergency_contact_phone` null | restricted class |
| `hr_bank_account` | employee_id (PK), iban, holder_name, updated_at | confidential class; payroll reads it |
| `hr_bank_change` | id, employee_id, iban, holder_name, status (`pending`/`approved`/`rejected`), requested_by_user_id, requested_at, decided_by_user_id null, decided_at null, note null | |

**API.**

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/hr/me` | `ess:use` | summary built from the ports of 3.1–3.4 |
| PATCH | `/hr/me/personal` | `ess:use` | phone, home city, emergency contact only |
| GET | `/hr/me/bank-account` | `ess:use` | IBAN masked to last 4 characters |
| POST | `/hr/me/bank-account/changes` | `ess:use` | creates a `pending` change |
| GET | `/hr/bank-changes?status=pending` | `payroll:manage` | HR queue (IBAN masked) |
| POST | `/hr/bank-changes/{id}/decide` | `payroll:manage` | approve or reject; never your own |
| GET | `/hr/me/documents` | `ess:use` | own documents with `employee` visibility |
| POST | `/hr/me/documents` | `ess:use` | category `certificate` or `other` only |
| GET | `/hr/team` | `employee:read:team` | reports with balances, timesheet status, pending items |

**Access rules.**
- Every `/hr/me` endpoint uses `principal.employee_id`. There is no employee id in the path, so there is nothing to tamper with.
- A user without an employee record (system admin, auditor) gets 404 `no_employee_record` on `/hr/me`.
- `/hr/team` returns only `reports_of(principal.employee_id)` and only fields the manager may see per 3.1–3.4 (no pay, no absence kind).
- Bank change: HR cannot decide their own change (403, reason `self_decision`). The full IBAN is never returned by any endpoint.

**Audit events.** `hr.personal.updated` (field names only), `hr.bank_change.requested`, `hr.bank_change.approved`, `hr.bank_change.rejected`, `hr.document.uploaded` (shared with 3.1).

**Screens.**
- `/me`: "My HR" summary, one column on phone.
- `/me/profile`: personal details form and bank account card.
- `/me/documents`: my documents, upload and download.
- `/me/payslips`: from 3.4.
- `/team`: manager view.
- `/hr/bank-changes`: HR approval queue.

**Validation and failures.**
- Phone: E.164-like pattern, max 32 characters. Home city max 80. Unknown fields in the PATCH body return 422 (Pydantic `extra="forbid"`), so a user cannot set their own job title or pay.
- IBAN: `TR` + 24 digits, mod-97 checksum (422 `iban_invalid`). Holder name must match the employee's name, case-insensitive (422 `holder_mismatch`).
- Only one pending bank change per employee (409 `change_pending`).
- Upload limits as in 3.1.

**Acceptance.**
- An employee changes their phone; the directory shows the new value to HR and to the employee.
- A PATCH with `job_title` in the body returns 422 and nothing changes.
- A bank change is invisible to payroll until HR approves it. After approval, the next payroll run uses the new account (last 4 shown on the payslip).
- All `/me` pages work at 390 px without horizontal scroll.

**Tests** (`tests/core_hr/test_ess_api.py`; frontend `features/me/*.test.tsx`; e2e `e2e/module1-ess.spec.ts`).
- `test_me_summary_uses_session_employee`
- `test_me_without_employee_record_is_404`
- `test_personal_patch_rejects_unknown_fields`
- `test_personal_patch_updates_phone_and_audits_field_names_only`
- `test_iban_checksum_validated`
- `test_bank_change_needs_hr_approval_before_payroll_uses_it`
- `test_hr_cannot_approve_own_bank_change`
- `test_iban_always_masked_in_responses`
- `test_team_view_lists_reports_only_without_pay`
- `test_employee_upload_limited_to_own_file_and_categories`
- frontend: `MyHrPage renders summary sections`, `ProfileForm shows server field errors`
- e2e: `employee updates phone and sees it on My HR at 390 px`

## 4. New permissions (single list)

Existing Core HR permissions stay as they are: `directory:read`, `employee:read:team`, `employee:read:all`, `compensation:read:all`. Module 2, Module 3 and the scaffold agent should read this table. WP-0 adds all of them to `Permission` and `ROLE_PERMISSIONS` in one commit.

| Enum name | Value | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used in |
|---|---|---|---|---|---|---|---|---|
| `EMPLOYEE_WRITE` | `employee:write` | — | — | ✔ | ✔ | — | — | 3.1 hire, edit, contracts, qualifications |
| `EMPLOYEE_TERMINATE` | `employee:terminate` | — | — | — | ✔ | — | — | 3.1 terminate |
| `DOCUMENT_MANAGE` | `document:manage` | — | — | ✔ | ✔ | — | — | 3.1 upload/delete in any employee file |
| `ORG_READ` | `org:read` | — | ✔ | ✔ | ✔ | — | — | 3.2 positions list |
| `ORG_MANAGE` | `org:manage` | — | — | — | ✔ | — | — | 3.2 departments, positions, reporting lines |
| `HEADCOUNT_READ` | `headcount:read` | — | ✔ (departments they head) | ✔ | ✔ | — | — | 3.2 headcount |
| `TIME_RECORD` | `time:record` | ✔ | ✔ | ✔ | ✔ | — | — | 3.3 own time, timesheet, flex request |
| `TIME_APPROVE` | `time:approve` | — | ✔ (reports) | ✔ | ✔ | — | — | 3.3 timesheet and flex decisions, team week |
| `TIME_MANAGE` | `time:manage` | — | — | ✔ | ✔ | — | — | 3.3 absences, leave adjustments, entitlement run |
| `PAYROLL_READ` | `payroll:read` | — | — | ✔ | ✔ | — | — | 3.4 runs, payslips, plans |
| `PAYROLL_MANAGE` | `payroll:manage` | — | — | ✔ | ✔ | — | — | 3.4 pay changes, bonuses, deductions, benefits, runs; 3.5 bank changes |
| `PAYROLL_APPROVE` | `payroll:approve` | — | — | — | ✔ | — | — | 3.4 approve a run (four eyes) |
| `PAYROLL_REPORT` | `payroll:report` | — | — | — | ✔ | — | — | 3.4 statutory summary |
| `ESS_USE` | `ess:use` | ✔ | ✔ | ✔ | ✔ | — | — | 3.5 `/hr/me/*` |

Fourteen new permissions. System admins and auditors get none: least privilege stays as documented in `PERMISSION_MATRIX.md`.

Self-scoped reads (own contract, own payslip, own ledger) use `directory:read` plus the resource rule, as `/directory/.../compensation` does today.

## 5. Alembic migrations

Tests build the schema with `metadata.create_all` (`tests/conftest.py`). Migrations matter for Postgres and for `alembic check`. Current head: `20261127_e0cb7010ca5e_workflow_instance_request_hash`.

| Order | Revision slug | Owner | Changes |
|---|---|---|---|
| 1 | `m1_core_columns` | WP-0 | `hr_employee`: `status` (server default `active`), `termination_date`, `termination_reason`, `position_id`, `emergency_contact_name`, `emergency_contact_phone`. `hr_department`: `parent_id`. Index on `hr_employee.status`. |
| 2 | `m1_org` | WP-1b | `hr_position`; FK `hr_employee.position_id → hr_position.id` |
| 3 | `m1_hris` | WP-1a | `hr_contract`, `hr_job_history`, `hr_qualification`, `hr_document` |
| 4 | `m1_time` | WP-1c | `hr_time_entry`, `hr_timesheet`, `hr_absence`, `hr_leave_entry`, `hr_flex_arrangement` |
| 5 | `m1_payroll` | WP-1d | `hr_pay_change`, `hr_bonus`, `hr_deduction`, `hr_benefit_plan`, `hr_benefit_enrollment`, `hr_bank_account`, `hr_bank_change`, `hr_payroll_run`, `hr_payslip`, `hr_payslip_line` |

Chain rule. WP-0 merges first. WP-1a..1d each write their revision with `down_revision` = `m1_core_columns`. The chef merges them in the order above. When merging the second and later ones, the chef sets `down_revision` to the current head (one line) and runs `uv run alembic upgrade head` and `uv run alembic check` on Postgres. WP-1e adds no migration.

Each migration has a working `downgrade()`. A test upgrades to head and back to `e0cb7010ca5e` on Postgres (`test_module1_migrations_round_trip`).

## 6. Frontend pages and routes

New feature folders: `features/people`, `features/org`, `features/time`, `features/payroll`, `features/me`. Each route uses `RequirePermission` in `app/router.tsx`, like today. The server still enforces every rule.

| Route | Page component | Permission gate | Slice |
|---|---|---|---|
| `/people/new` | `people/HirePage.tsx` | `employee:write` | 3.1 |
| `/people/:id` | `people/EmployeeFilePage.tsx` (tabs Profile, Job, Contracts, Qualifications, Documents, Pay) | `directory:read` (tabs hidden by role; server decides) | 3.1, 3.4 |
| `/org` | `org/OrgPage.tsx` | `directory:read` | 3.2 |
| `/org/positions` | `org/PositionsPage.tsx` | `org:read` | 3.2 || `/org/headcount` | `org/HeadcountPage.tsx` | `headcount:read` | 3.2 |
| `/time` | `time/MyTimePage.tsx` | `time:record` | 3.3 |
| `/time/team` | `time/TeamTimePage.tsx` | `time:approve` | 3.3 |
| `/leave` | `time/MyLeavePage.tsx` | `directory:read` | 3.3 |
| `/hr/absences` | `time/AbsencesPage.tsx` | `time:manage` | 3.3 |
| `/hr/leave-admin` | `time/LeaveAdminPage.tsx` | `time:manage` | 3.3 |
| `/payroll` | `payroll/RunsPage.tsx` | `payroll:read` | 3.4 |
| `/payroll/runs/:id` | `payroll/RunDetailPage.tsx` | `payroll:read` | 3.4 |
| `/payroll/runs/:id/report` | `payroll/StatutoryReportPage.tsx` | `payroll:report` | 3.4 |
| `/payroll/benefits` | `payroll/BenefitsPage.tsx` | `payroll:read` | 3.4 |
| `/me` | `me/MyHrPage.tsx` | `ess:use` | 3.5 |
| `/me/profile` | `me/MyProfilePage.tsx` | `ess:use` | 3.5 |
| `/me/documents` | `me/MyDocumentsPage.tsx` | `ess:use` | 3.5 |
| `/me/payslips` | `me/MyPayslipsPage.tsx` | `ess:use` | 3.4, 3.5 |
| `/team` | `me/MyTeamPage.tsx` | `employee:read:team` | 3.5 |
| `/hr/bank-changes` | `payroll/BankChangesPage.tsx` | `payroll:manage` | 3.5 |

Navigation (`app/navigation.ts`): a new "Core HR" group with My HR, My time, Leave, Team, Org chart, Payroll. The entry `/modules/core-hr` changes `scope` from `architecture_only` to `implemented`. `/directory` stays and links rows to `/people/:id`.

UI rules: reuse the existing `components/ui` primitives (`DataTable`, `Dialog`, `Fields`, `StatusPill`, `Page`, `States`, `Toast`). Tokens only, sentence case, no KPI-card grids, every pill has text. Check each page at 1440, 1280, 768 and 390 px.

## 7. Work packages and file ownership

One owner per file. Hot files (permissions, router, navigation, seed entry point, composition root) belong only to WP-0 and WP-1f.

| WP | Scope | Backend files (owner) | Frontend files (owner) | Tests (owner) |
|---|---|---|---|---|
| **WP-0** foundation | permissions, new columns, wiring, empty shells | `platform/identity/permissions.py`; `core_hr/models.py`; `core_hr/ports.py` (all new DTOs and Protocols of section 8); `core_hr/events.py`; `core_hr/adapters.py` (`search()` skips `terminated`; no effect until 3.1 terminates someone); `core_hr/{hris,org,attendance,payroll,ess}/__init__.py`, empty `api.py` routers and empty `seed.py` functions; `app/api.py`; `app/models_registry.py`; `app/seed.py` (`_reset` and the call list only); migration `m1_core_columns`; `tests/architecture/test_module_boundaries.py` (`DOMAIN_FILES`) | `app/router.tsx`; `app/navigation.ts`; one placeholder component per page of section 6 | `tests/core_hr/__init__.py`, `tests/core_hr/conftest.py`; `tests/unit/test_policy.py` (rows for new permissions) |
| **WP-1a** HRIS | 3.1 | `core_hr/hris/*`; migration `m1_hris` | `features/people/*` | `tests/core_hr/test_hris_*.py` |
| **WP-1b** Org | 3.2 | `core_hr/org/*`; migration `m1_org` | `features/org/*` | `tests/core_hr/test_org_*.py` |
| **WP-1c** Time | 3.3 | `core_hr/attendance/*`; `core_hr/adapters.py` (`SqlLeaveLedger.book` also writes `hr_leave_entry`); migration `m1_time` | `features/time/*` | `tests/core_hr/test_time_*.py`, `tests/core_hr/test_leave_ledger.py`, `tests/reliability/test_leave_ledger_concurrency.py` |
| **WP-1d** Payroll | 3.4 and the bank tables of 3.5 | `core_hr/payroll/*` (incl. `calc.py` and bank models); migration `m1_payroll` | `features/payroll/*`, `features/me/MyPayslipsPage.tsx` | `tests/core_hr/test_payroll_*.py`, `tests/security/test_payroll_log_privacy.py` |
| **WP-1e** ESS | 3.5 | `core_hr/ess/*` | `features/me/*` except `MyPayslipsPage.tsx` | `tests/core_hr/test_ess_api.py`, `frontend/e2e/module1-ess.spec.ts` |
| **WP-1f** integration | wiring, docs, e2e | `app/container.py` (new `Ports` fields); `core_hr/api.py` (`SYNTHETIC_NOTICE` text) | `features/directory/DirectoryPage.tsx` (rows link to `/people/:id`); `features/modules/*` (scope label) | `frontend/e2e/module1.spec.ts`; `tests/core_hr/test_migrations.py`; `tests/core_hr/test_seed_unchanged.py` |

WP-1f also owns the docs: `docs/requirements/REQUIREMENTS.md`, `docs/testing/TEST_REPORT.md`, `docs/security/PERMISSION_MATRIX.md`, `docs/architecture/DATA_DICTIONARY.md`, `MODULE_CATALOGUE.md`, `MODULE_VIEWS.md` and `PROJECT_STATUS.md`. Each WP sends its doc facts (endpoints, tables, test counts) in its report.

Shared rules:
- `frontend/src/types/api.gen.ts` is generated. Each WP regenerates it with `scripts/export_openapi.sh`. On a merge conflict the chef regenerates it after the merge. Nobody edits it by hand.
- Each WP fills its own `core_hr/<slice>/seed.py`. WP-0 creates them empty and calls them from `app/seed.py`.
- WP-1e reads data only through the Protocols in `core_hr/ports.py`. It starts with in-memory fakes before 1a, 1c and 1d merge.

**Order and dates** (today 28 Nov; deadline 11 Dec).

| Days | Work | Parallel? |
|---|---|---|
| 28–29 Nov | WP-0 | alone; everything waits for it |
| 30 Nov – 5 Dec | WP-1a, WP-1b, WP-1c, WP-1d | yes, four in parallel |
| 2–6 Dec | WP-1e (fakes first, real adapters after merges) | yes |
| on finish | merge order WP-1b → WP-1a → WP-1c → WP-1d → WP-1e | chef, `merge --no-ff`, migration chain per section 5 |
| 7–9 Dec | WP-1f | alone |
| 10 Dec | full run on SQLite and Postgres, e2e, screenshots, review | — |
| 11 Dec | buffer and submission | — |

Cut line if time runs short, last item first: flexible arrangements UI (keep the API), statutory CSV (keep JSON), qualification delete, entitlement run UI. Each PDF item keeps at least one working, tested write path.

## 8. Ports offered to other modules

All ports live in `core_hr/ports.py` and stay pure (dataclasses and Protocols only). They carry no authorization. The consuming module applies its own permission and policy, as Module 4 does today. Adapters live in the owning sub-package. WP-1f wires them into `Ports` in `app/container.py`.

Existing and unchanged: `CoreHRDirectory` (`search`, `get`, `reports_of`, `compensation`, `leave_balances`, `departments`) and `LeaveLedger.book`.

New DTOs:

```python
@dataclass(frozen=True)
class DepartmentNodeDTO:
    id: int
    code: str
    name: str
    parent_id: int | None
    head_employee_id: int | None

@dataclass(frozen=True)
class PositionDTO:
    id: int
    code: str
    title: str
    department_id: int
    pay_grade: str
    budgeted_fte: Decimal
    status: str  # active | frozen | closed

@dataclass(frozen=True)
class HeadcountDTO:
    department_id: int
    budgeted_fte: Decimal
    filled_fte: Decimal
    open_fte: Decimal

@dataclass(frozen=True)
class EmployeeFactDTO:
    """Analytics-safe fields only: no names, birth date, phone or city."""
    employee_id: int
    department_id: int
    position_id: int | None
    pay_grade: str | None
    employment_type: str
    hire_date: date
    termination_date: date | None
    status: str

@dataclass(frozen=True)
class JobEventDTO:
    employee_id: int
    effective_date: date
    change_type: str  # hire | promotion | transfer | title_change | manager_change | termination
    department_id: int

@dataclass(frozen=True)
class QualificationDTO:
    employee_id: int
    kind: str
    title: str
    awarded_on: date
    expires_on: date | None

@dataclass(frozen=True)
class AbsenceFactDTO:
    employee_id: int
    department_id: int
    kind: str
    start_date: date
    end_date: date
    days: Decimal

@dataclass(frozen=True)
class OvertimeFactDTO:
    employee_id: int
    department_id: int
    iso_year: int
    iso_week: int
    overtime_minutes: int

@dataclass(frozen=True)
class DepartmentPayTotalsDTO:
    """Aggregates of one approved run. Never per-employee pay."""
    period: str
    department_id: int
    headcount: int
    total_gross: Decimal
    total_net: Decimal
    total_employer_cost: Decimal

@dataclass(frozen=True)
class HireCommand:
    first_name: str
    last_name: str
    work_email: str
    job_title: str
    department_id: int
    manager_id: int | None
    position_id: int | None
    location: str
    employment_type: str
    contract_type: str
    start_date: date
    end_date: date | None
```

New Protocols:

```python
class OrgDirectory(Protocol):
    def department_tree(self) -> list[DepartmentNodeDTO]: ...
    def positions(self, *, department_id: int | None, status: str | None) -> list[PositionDTO]: ...
    def manager_chain(self, employee_id: int) -> list[int]: ...  # nearest manager first
    def headcount(self, as_of: date) -> list[HeadcountDTO]: ...

class EmployeeLifecycle(Protocol):
    """Write port for Module 2 (hire from ATS, offboarding)."""
    def hire(self, cmd: HireCommand, *, actor_user_id: int) -> EmployeeDTO: ...
    def terminate(self, employee_id: int, on: date, reason: str, *, actor_user_id: int) -> None: ...

class QualificationDirectory(Protocol):
    def qualifications(self, employee_id: int) -> list[QualificationDTO]: ...

class WorkforceFacts(Protocol):
    """Read port for Module 3 analytics."""
    def employees_as_of(self, as_of: date) -> list[EmployeeFactDTO]: ...
    def job_events(self, start: date, end: date) -> list[JobEventDTO]: ...

class TimeFacts(Protocol):
    def absences(self, start: date, end: date) -> list[AbsenceFactDTO]: ...
    def overtime(self, start: date, end: date) -> list[OvertimeFactDTO]: ...
    def leave_usage(self, year: int) -> list[LeaveBalanceDTO]: ...

class PayrollTotals(Protocol):
    def department_totals(self, period: str) -> list[DepartmentPayTotalsDTO]: ...
    # Returns [] when the period has no approved run.
```

`EmployeeLifecycle.hire` and `terminate` run the same service code as the HTTP endpoints of 3.1. They write the same audit events, with the calling module's actor.

| Consumer | Port | Need |
|---|---|---|
| Module 2 recruitment | `EmployeeLifecycle.hire`, `OrgDirectory.positions` | open positions for requisitions; create the employee on `candidate.hired` |
| Module 2 onboarding and offboarding | `EmployeeLifecycle`, `CoreHRDirectory.get`, `OrgDirectory.manager_chain` | start and end dates; who to notify |
| Module 2 performance and learning | `CoreHRDirectory.reports_of`, `QualificationDirectory` | review scope; existing certificates |
| Module 3 workforce analytics | `WorkforceFacts`, `OrgDirectory.headcount` | headcount, hires, exits, attrition, tenure |
| Module 3 time analytics | `TimeFacts` | absence rate, overtime trend, leave usage |
| Module 3 cost analytics | `PayrollTotals` | payroll cost per department and month |

Module 3 must apply its own minimum group size (k ≥ 5, as Module 4 surveys do) before it shows a breakdown from these ports.

## 9. Risks

| ID | Risk | Effect | Mitigation |
|---|---|---|---|
| R1 | Scope is large for 14 days | items half built | four WPs in parallel; cut line in section 7; each PDF item keeps one tested write path |
| R2 | Module 4 regression | demo breaks | rules in 2.1; full suite on both DBs per merge; no WP edits a Module 4 test |
| R3 | Seed values shift | seed-dependent tests fail | second generator `Random(412)`; `test_seed_existing_values_unchanged` compares a hash of existing rows before and after |
| R4 | Parallel Alembic heads | `alembic check` fails | chain rule in section 5; chef fixes `down_revision` at merge |
| R5 | Hot file conflicts | lost edits | hot files owned by WP-0 and WP-1f only; `api.gen.ts` regenerated, never hand-merged |
| R6 | "Mobile portal" read as a native app | lost marks | responsive web verified at 390 px; the choice is stated in the report and an ADR |
| R7 | Payroll read as legal advice | credibility | fictional rates as named constants; UI and report label them; hand-worked tests |
| R8 | Pay data leaks into logs or audit details | privacy rule broken | audit details hold field names only; `test_payroll_logs_contain_no_amounts`; allow-listed formatter |
| R9 | `search()` hides terminated employees | Module 4 lookups change | `get()` unchanged; default seed has no terminated employees; tested in 3.1 |
| R10 | SQLite and Postgres differ (partial unique index, `FOR UPDATE`) | green locally, red on Postgres | service-level check plus DB constraint on Postgres; run both DBs |
| R11 | Documents stored as bytes grow the database | slow backups | 2 MB cap, demo volume only; a storage port can move files out later |
| R12 | Payroll run time for 240 employees | slow demo | one transaction, bulk insert; target under 2 s, measured in `TEST_REPORT.md` |
| R13 | Module 3 shows small groups from fact ports | re-identification | ports return raw facts; Module 3 enforces k ≥ 5 (section 8) |
| R14 | One HR admin in the seed | four-eyes payroll and bank approval cannot be demoed | specialist calculates or requests, admin approves; documented in 3.4 |
