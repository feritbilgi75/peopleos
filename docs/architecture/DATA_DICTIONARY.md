# Data Dictionary, Ownership and Privacy Classification

Privacy classes: **P** is public-internal (any employee). **R** is restricted personal (self, line managers, HR). **C** is confidential (self and HR, audited). **S** is secret (never returned by any API).

This file lists all 109 tables: `hr_` 26, `ta_` 49, `pa_` 8, `xp_` 19 and 7 platform tables (`identity_` 3, `audit_` 2, `ntf_` 2). The count comes from the `__tablename__` lines of the models in `backend/app` (109 distinct names; the metadata of the running app gives the same number). On 2026-11-28 the dictionary held 99 tables; the four tables added on 2026-12-10 are `hr_profile_change`, `ta_internal_move`, `xp_workflow_document` and `xp_staffing_recommendation`. The tables added on 2026-12-11 are `hr_overtime_paid_week`, `identity_activation`, `ta_application_cv`, `ta_access_request`, `ta_lifecycle_file` and `pa_output_entry`. Three columns were also added on 2026-12-11, all on `pa_forecast_run` (see Module 3 planning). Each column is named once, under its table.

How to read it:

- The first row of each table has the word `table` in the Type column. It gives the owner, the purpose, the primary key, unique constraints, check constraints, indexes and foreign keys.
- Types and keys come from the SQLAlchemy models (PostgreSQL type names). Under Migration strategy, a check against the Alembic migrations is described.
- In a row with several columns, the Type cell lists the distinct types of those columns. A type ending in `null` is nullable.
- Foreign keys exist only inside one module (ADR-004). A column that points to another table without a foreign key is marked "logical, no FK".
- Class S means no response model or endpoint returns the column. When a note names a file, that file was checked.
- Some audiences are wider or narrower than the class text. The notes say so.
- All rows in the demo database are fictional. Columns marked PII would hold personal data in a real system.

### Platform: identity

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| identity_user | table | Identity | P | Login accounts. employee_id points to the Core HR employee without a foreign key. PK id. Unique employee_id; email. |
| identity_user.id | int | Identity | P |  |
| identity_user.email | varchar(254) | Identity | P | lower-cased; PII; unique |
| identity_user.display_name | varchar(120) | Identity | P | PII |
| identity_user.password_hash | varchar(255) | Identity | S | scrypt string; never serialised. A sign-in made for a joiner, or reopened, holds no usable password until the person sets one with an activation link, so the generic 401 answers every attempt |
| identity_user.role | varchar(32) | Identity | P | one of six roles |
| identity_user.employee_id | int null | Identity | P | no FK (ADR-004); unique; → hr_employee.id (logical, no FK) |
| identity_user.is_active / created_at | bool / timestamptz | Identity | S | login check and bookkeeping; platform/identity/api.py returns neither |
| identity_user.failed_attempts / locked_until | int / timestamptz null | Identity | S | lockout state |
| identity_session | table | Identity | S | Cookie sessions. Rows are deleted with the user (ON DELETE CASCADE). PK id. Unique token_hash. Index user_id. FK user_id → identity_user.id. |
| identity_session.id / user_id | int | Identity | S | not returned; user_id: FK → identity_user.id |
| identity_session.token_hash | varchar(64) | Identity | S | SHA-256 of cookie token; unique |
| identity_session.created_at / last_seen_at / expires_at / revoked_at | timestamptz / timestamptz null | Identity | S | proposed retention: purge 30 days after expiry |
| identity_session.client_ip | varchar(45) null | Identity | R | PII |
| identity_activation | table | Identity | S | One-time link that lets a new or reopened sign-in set its own password (FR-LIFE-012, FR-LIFE-013; added 2026-12-11). Only the SHA-256 of the token is stored; the token is shown once to HR, who hands it to the person (there is no e-mail delivery). A link ends when it is used, after 72 hours, or when a newer link or a closed sign-in revokes it. Rows are deleted with the user (ON DELETE CASCADE). PK id. Unique token_hash. Index user_id. FK user_id → identity_user.id. |
| identity_activation.id / user_id | int | Identity | S | not returned; user_id: FK → identity_user.id |
| identity_activation.token_hash | varchar(64) | Identity | S | SHA-256 of the one-time token; unique; never logged or audited |
| identity_activation.created_at / expires_at / used_at / revoked_at | timestamptz / timestamptz null | Identity | S | bookkeeping of the link's life |
| identity_activation.created_by_user_id | int null | Identity | S | the HR user who issued the link; written for the audit trail; → identity_user.id (same module, no FK) |

### Platform: audit

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| audit_event | table | Audit | R | Hash-chained audit log. Append-only; proposed retention 7 years (configurable per jurisdiction). PK id. Unique hash. Index event_type; occurred_at; actor_user_id. |
| audit_event.id / occurred_at / event_type / outcome / actor_user_id / actor_label / target / request_id / client_ip / details | int / timestamptz / varchar(64) / varchar(16) / int null / varchar(254) null / varchar(128) null / varchar(64) null / varchar(45) null / json | Audit | R | details never contain values of C/S fields; client_ip is PII; actor_user_id: → identity_user.id (logical, no FK) |
| audit_event.prev_hash / hash | varchar(64) | Audit | P | chain integrity; hash: unique |
| audit_chain_head | table | Audit | P | Single row. It is locked while an event is appended, so the chain cannot fork. PK id. |
| audit_chain_head.id / last_event_id / last_hash | int / int null / varchar(64) | Audit | P | single row; last_event_id: → audit_event.id (same module, no FK) |

### Platform: notifications

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ntf_outbox_event | table | Notifications | R | Transactional outbox. The relay delivers each event at least once. No API returns outbox rows: the relay copies them into ntf_notification. PK id. Index available_at; event_type; published_at. |
| ntf_outbox_event.id / event_type / payload / created_at | int / varchar(64) / json / timestamptz | Notifications | R | JSON payload holds recipients and title/body; proposed retention: delete 30 days after publication |
| ntf_outbox_event.available_at / attempts / published_at / last_error | timestamptz / int / timestamptz null / varchar(120) null | Notifications | S | relay bookkeeping; no API returns outbox rows (platform/notifications/api.py lists ntf_notification only) |
| ntf_notification | table | Notifications | R | In-app notification, owner-only. (event_id, recipient_user_id) is unique, so a re-delivered event adds no duplicate. PK id. Unique (event_id, recipient_user_id). Index recipient_user_id; event_id. FK event_id → ntf_outbox_event.id. |
| ntf_notification.id / title / body / link / created_at / read_at | int / varchar(160) / varchar(400) / varchar(200) null / timestamptz / timestamptz null | Notifications | R | owner-only; the API returns read_at only as a read yes/no flag |
| ntf_notification.event_id / recipient_user_id | int | Notifications | S | not in NotificationDTO (platform/notifications/service.py); event_id: FK → ntf_outbox_event.id; recipient_user_id: → identity_user.id (logical, no FK) |

### Core HR: directory

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_department | table | Core HR / directory | P | Departments. parent_id builds the department tree. Demo data only. PK id. Unique code. FK parent_id → hr_department.id. |
| hr_department.id / code / name / head_employee_id / parent_id | int / varchar(16) / varchar(120) / int null | Core HR / directory | P | Module 1 added parent_id (migration m1_core_columns); code: unique; head_employee_id: → hr_employee.id (same module, no FK); parent_id: FK → hr_department.id |
| hr_employee | table | Core HR / directory | P | Employees. Demo data only. Module 1 added status, termination, position and emergency contact columns. PK id. Unique employee_number; work_email. Index manager_id; department_id; status; position_id; last_name. FK department_id → hr_department.id; manager_id → hr_employee.id; position_id → hr_position.id. |
| hr_employee.id | int | Core HR / directory | P |  |
| hr_employee.first_name / last_name / work_email / job_title / department_id / manager_id / location | varchar(80) / varchar(254) / varchar(120) / int / int null | Core HR / directory | P | PII (name, work e-mail); work_email: unique; department_id: FK → hr_department.id; manager_id: FK → hr_employee.id |
| hr_employee.status | varchar(16) | Core HR / directory | P | active or terminated; in the basic view (hris/api.py EmployeeFileOut); Module 1 column |
| hr_employee.employee_number / hire_date / employment_type | varchar(16) / date / varchar(24) | Core HR / directory | R | PII; employee_number: unique |
| hr_employee.birth_date / phone / home_city | date / varchar(32) / varchar(80) | Core HR / directory | R | PII; protected attributes, never used by analytics models |
| hr_employee.position_id / emergency_contact_name / emergency_contact_phone | int null / varchar(120) null / varchar(32) null | Core HR / directory | R | full view only (core_hr/policy.py); PII; Module 1 columns; position_id: FK → hr_position.id |
| hr_employee.termination_date / termination_reason | date null / varchar(255) null | Core HR / directory | C | HR only, and only for terminated people (hris/service.py employee_file); Module 1 columns |
| hr_compensation | table | Core HR / directory | C | Current pay. Pay value. The latest hr_pay_change row is copied here. Reads by non-self are audited. PK employee_id. Check annual_base > 0. FK employee_id → hr_employee.id. |
| hr_compensation.employee_id / currency / annual_base / bonus_target_pct / pay_grade / effective_from | int / varchar(3) / numeric(12,2) / numeric(5,2) / varchar(8) / date | Core HR / directory | C | pay value; employee_id: PK, FK → hr_employee.id |
| hr_leave_balance | table | Core HR / directory | R | Leave balance per person, type and year. The ledger hr_leave_entry backs it. PK id. Unique (employee_id, leave_type, year). Check used_days >= 0 AND used_days <= entitled_days. Index employee_id. FK employee_id → hr_employee.id. |
| hr_leave_balance.id / employee_id / leave_type / year / entitled_days / used_days | int / varchar(24) / numeric(5,1) | Core HR / directory | R | employee_id: FK → hr_employee.id |

### Core HR: organisation

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_position | table | Core HR / organisation | R | Budgeted positions. Listing needs org:read (managers and HR). PK id. Unique code. Check budgeted_fte > 0 AND budgeted_fte <= 50. Check status IN ('active', 'frozen', 'closed'). Index department_id. FK department_id → hr_department.id; reports_to_position_id → hr_position.id. |
| hr_position.id / code / title / department_id / pay_grade / budgeted_fte / reports_to_position_id / status | int / varchar(24) / varchar(120) / varchar(8) / numeric(4,1) / int null / varchar(16) | Core HR / organisation | R | code: unique; department_id: FK → hr_department.id; reports_to_position_id: FK → hr_position.id |
| hr_position.created_at | timestamptz | Core HR / organisation | S | not in OrgPositionOut (core_hr/org/api.py) |

### Core HR: HRIS

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_contract | table | Core HR / HRIS | C | Employment contracts. Self and HR only (hris/domain.py read_denial). One active contract per employee. PK id. Unique (employee_id) where status = 'active'. Check contract_type IN ('permanent', 'fixed_term', 'internship'). Check status IN ('active', 'ended'). Check weekly_hours > 0 AND weekly_hours <= 60. Index employee_id. FK employee_id → hr_employee.id. |
| hr_contract.id / employee_id / contract_type / start_date / end_date / weekly_hours / probation_end / status | int / varchar(16) / date / date null / numeric(4,1) / varchar(12) | Core HR / HRIS | C | PII; employee_id: FK → hr_employee.id |
| hr_contract.created_by_user_id / created_at | int null / timestamptz | Core HR / HRIS | S | not in ContractOut (core_hr/hris/api.py); created_by_user_id: → identity_user.id (logical, no FK) |
| hr_job_history | table | Core HR / HRIS | R | Append-only job history: the service has no update or delete path. Self, line managers and HR read it. PK id. Check change_type IN ('hire', 'promotion', 'transfer', 'title_change', 'manager_change', 'termination'). Index employee_id, effective_date. FK employee_id → hr_employee.id; department_id → hr_department.id; manager_id → hr_employee.id. |
| hr_job_history.id / employee_id / effective_date / change_type / job_title / department_id / manager_id / note / termination_type | int / date / varchar(16) / varchar(120) / int null / varchar(500) null / varchar(16) null | Core HR / HRIS | R | termination_type is voluntary or involuntary (Module 3 label); employee_id: FK → hr_employee.id; department_id: FK → hr_department.id; manager_id: FK → hr_employee.id |
| hr_job_history.position_id / source / recorded_by_user_id / recorded_at | int null / varchar(16) / timestamptz | Core HR / HRIS | S | not in JobHistoryOut (core_hr/hris/api.py); source is user or synthetic_seed; position_id: → hr_position.id (same module, no FK); recorded_by_user_id: → identity_user.id (logical, no FK) |
| hr_qualification | table | Core HR / HRIS | R | Degrees, certificates, languages and licences. Self, line managers and HR read them. PK id. Check kind IN ('degree', 'certificate', 'language', 'licence'). Index employee_id. FK employee_id → hr_employee.id. |
| hr_qualification.id / employee_id / kind / title / issuer / awarded_on / expires_on | int / varchar(16) / varchar(160) / date / date null | Core HR / HRIS | R | PII; employee_id: FK → hr_employee.id |
| hr_document | table | Core HR / HRIS | C | Personnel file documents. Soft delete: deleted_at hides a row and the bytes stay. Non-self downloads are audited. PK id. Check visibility IN ('employee', 'hr_only'). Check category IN ('contract', 'id_copy', 'certificate', 'payslip', 'other'). Index employee_id. FK employee_id → hr_employee.id. |
| hr_document.id / employee_id / category / title / filename / content_type / size_bytes / sha256 / visibility / uploaded_at | int / varchar(16) / varchar(160) / varchar(64) / timestamptz | Core HR / HRIS | C | PII; visibility employee or hr_only; category can be id_copy or payslip; employee_id: FK → hr_employee.id |
| hr_document.content | bytea | Core HR / HRIS | C | PII; file bytes (PDF, PNG or JPEG, at most 2 MB); returned only by the download endpoint, never in DocumentOut |
| hr_document.uploaded_by_user_id | int null | Core HR / HRIS | S | only an uploaded_by_me yes/no flag is returned (core_hr/ess/service.py); → identity_user.id (logical, no FK) |
| hr_document.deleted_at | timestamptz null | Core HR / HRIS | S | soft delete marker |

### Core HR: time and attendance

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_timesheet | table | Core HR / time | R | One timesheet per employee and ISO week. Own time, a report's time (managers) or anyone's (HR). PK id. Unique (employee_id, iso_year, iso_week). Check status IN ('draft','submitted','approved','rejected'). Index employee_id. FK employee_id → hr_employee.id. |
| hr_timesheet.id / employee_id / iso_year / iso_week / status / total_minutes / overtime_minutes / decided_at / decision_note | int / varchar(12) / timestamptz null / varchar(500) null | Core HR / time | R | employee_id: FK → hr_employee.id |
| hr_timesheet.submitted_at / decided_by_user_id | timestamptz null / int null | Core HR / time | S | written on submit and decision; no response model returns them; decided_by_user_id: → identity_user.id (logical, no FK) |
| hr_time_entry | table | Core HR / time | R | Clock or manual time entries. At most one open clock entry per employee. PK id. Unique (employee_id) where clock_out IS NULL. Check source IN ('clock','manual'). Check minutes >= 0. Index employee_id, work_date; timesheet_id. FK employee_id → hr_employee.id; timesheet_id → hr_timesheet.id. |
| hr_time_entry.id / employee_id / work_date / clock_in / clock_out / minutes / source / timesheet_id / created_at | int / date / timestamptz null / varchar(8) / int null / timestamptz | Core HR / time | R | employee_id: FK → hr_employee.id; timesheet_id: FK → hr_timesheet.id |
| hr_absence | table | Core HR / time | R | Absence records. HR records sick, unpaid and unexcused days. Taken leave appears in demo history. PK id. Check end_date >= start_date. Check days > 0. Index start_date; employee_id, start_date. FK employee_id → hr_employee.id. |
| hr_absence.id / employee_id / start_date / end_date / days / recorded_at | int / date / numeric(5,1) / timestamptz | Core HR / time | R | employee_id: FK → hr_employee.id |
| hr_absence.kind / note | varchar(12) / varchar(255) null | Core HR / time | C | sick kind and free text can reveal health: special category; managers see sick, unpaid and unexcused only as absent (attendance/domain.py absence_kind_shown) |
| hr_absence.recorded_by_user_id | int null | Core HR / time | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_leave_entry | table | Core HR / time | R | Append-only ledger behind hr_leave_balance. A positive delta grants days, a negative delta consumes days. PK id. Check source IN ('workflow','absence','adjustment','entitlement'). Index employee_id, year, leave_type. FK employee_id → hr_employee.id. |
| hr_leave_entry.id / employee_id / leave_type / year / delta_days / source / reference / reason / created_at | int / varchar(24) / numeric(5,1) / varchar(12) / varchar(64) null / varchar(255) null / timestamptz | Core HR / time | R | reference is free text such as absence:12 or the year; employee_id: FK → hr_employee.id |
| hr_leave_entry.created_by_user_id | int null | Core HR / time | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_flex_arrangement | table | Core HR / time | R | Flexible work requests: remote days, compressed week or reduced hours. PK id. Check kind IN ('remote_days','compressed_week','reduced_hours'). Check status IN ('requested','approved','rejected','ended'). Index employee_id. FK employee_id → hr_employee.id. |
| hr_flex_arrangement.id / employee_id / kind / weekdays / weekly_hours / start_date / end_date / status / requested_at / decided_at / decision_note | int / varchar(16) / varchar(32) / numeric(4,1) null / date / date null / varchar(12) / timestamptz / timestamptz null / varchar(500) null | Core HR / time | R | employee_id: FK → hr_employee.id |
| hr_flex_arrangement.decided_by_user_id | int null | Core HR / time | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |

### Core HR: payroll

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_pay_change | table | Core HR / payroll | C | Pay history. The latest effective row is copied into hr_compensation. Self and HR only; non-self reads are audited. PK id. Check annual_base > 0. Index employee_id. FK employee_id → hr_employee.id. |
| hr_pay_change.id / employee_id / effective_from / annual_base / pay_grade / bonus_target_pct / reason / recorded_at | int / date / numeric(12,2) / varchar(8) / numeric(5,2) / varchar(200) / timestamptz | Core HR / payroll | C | pay value; employee_id: FK → hr_employee.id |
| hr_pay_change.recorded_by_user_id | int null | Core HR / payroll | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_bonus | table | Core HR / payroll | C | One-off bonuses. payroll_run_id is set when a run uses the bonus; an approved run locks it. PK id. Check amount > 0. Index employee_id; period. FK employee_id → hr_employee.id; payroll_run_id → hr_payroll_run.id. |
| hr_bonus.id / employee_id / period / amount / reason / created_at / payroll_run_id | int / varchar(7) / numeric(12,2) / varchar(200) / timestamptz / int null | Core HR / payroll | C | pay value; employee_id: FK → hr_employee.id; payroll_run_id: FK → hr_payroll_run.id |
| hr_bonus.created_by_user_id | int null | Core HR / payroll | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_deduction | table | Core HR / payroll | C | Monthly deductions: advance, garnishment, union fee or other. PK id. Check monthly_amount > 0. Index employee_id. FK employee_id → hr_employee.id. |
| hr_deduction.id / employee_id / kind / monthly_amount / start_period / end_period | int / varchar(16) / numeric(12,2) / varchar(7) / varchar(7) null | Core HR / payroll | C | pay value; kind can show a garnishment or union membership: special category; employee_id: FK → hr_employee.id |
| hr_deduction.created_by_user_id | int null | Core HR / payroll | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_benefit_plan | table | Core HR / payroll | R | Benefit plan catalogue: meal, transport, health or pension. Listing needs payroll:read. PK id. Unique code. Check monthly_value >= 0 AND employer_cost >= 0. |
| hr_benefit_plan.id / code / name / kind / monthly_value / employer_cost / taxable / active | int / varchar(16) / varchar(80) / numeric(12,2) / bool | Core HR / payroll | R | code: unique |
| hr_benefit_enrollment | table | Core HR / payroll | C | Employee enrolment in a benefit plan. Self and HR only (payroll/domain.py can_read_pay_record). PK id. Index employee_id; plan_id. FK employee_id → hr_employee.id; plan_id → hr_benefit_plan.id. |
| hr_benefit_enrollment.id / employee_id / plan_id / start_period / end_period | int / varchar(7) / varchar(7) null | Core HR / payroll | C | a health plan can reveal health: special category; employee_id: FK → hr_employee.id; plan_id: FK → hr_benefit_plan.id |
| hr_bank_account | table | Core HR / payroll | C | The account payroll pays into. It changes only through an approved hr_bank_change. PK employee_id. FK employee_id → hr_employee.id. |
| hr_bank_account.employee_id / holder_name / updated_at | int / varchar(160) / timestamptz | Core HR / payroll | C | bank data; PII; employee_id: PK, FK → hr_employee.id |
| hr_bank_account.iban | varchar(34) | Core HR / payroll | S | bank account number; stored in full, but the API returns only a masked form (payroll/domain.py mask_iban; ess/api.py, payroll/api.py) |
| hr_bank_change | table | Core HR / payroll | C | Bank account change requests. Status is pending, approved or rejected. PK id. Index status; employee_id. FK employee_id → hr_employee.id. |
| hr_bank_change.id / employee_id / holder_name / status / requested_at / decided_at / note | int / varchar(160) / varchar(16) / timestamptz / timestamptz null / varchar(200) null | Core HR / payroll | C | bank data; PII; employee_id: FK → hr_employee.id |
| hr_bank_change.iban | varchar(34) | Core HR / payroll | S | bank account number; the API returns iban_masked only (payroll/api.py BankChangeOut) |
| hr_bank_change.requested_by_user_id / decided_by_user_id | int null | Core HR / payroll | S | used for the four-eyes check; not returned; requested_by_user_id: → identity_user.id (logical, no FK); decided_by_user_id: → identity_user.id (logical, no FK) |
| hr_payroll_run | table | Core HR / payroll | C | One payroll run per month. A second run for the same period is impossible. Approval must name the reviewed version. PK id. Unique period. |
| hr_payroll_run.id / period / status / version / calculated_by_user_id / calculated_at / approved_by_user_id / approved_at / employee_count / total_gross / total_net / total_employer_cost / created_at | int / varchar(7) / varchar(16) / int null / timestamptz null / numeric(12,2) / timestamptz | Core HR / payroll | C | pay value (totals); period: unique; calculated_by_user_id: → identity_user.id (logical, no FK); approved_by_user_id: → identity_user.id (logical, no FK) |
| hr_payroll_run.created_by_user_id | int null | Core HR / payroll | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| hr_payslip | table | Core HR / payroll | C | One payslip per employee and run. The employee reads it only after the run is approved. Non-self reads are audited. PK id. Unique (run_id, employee_id). Check net >= 0. Index run_id; employee_id. FK run_id → hr_payroll_run.id; employee_id → hr_employee.id. |
| hr_payslip.id / run_id / employee_id / gross / ssi_base / taxable_base / employee_ssi / employee_unemployment / income_tax / stamp_tax / other_deductions / net / employer_ssi / employer_unemployment / employer_cost | int / numeric(12,2) | Core HR / payroll | C | pay value; ssi_base and employee_ssi relate to social security contributions; run_id: FK → hr_payroll_run.id; employee_id: FK → hr_employee.id |
| hr_payslip.department_id | int | Core HR / payroll | C | copy of the employee's department at calculation time; → hr_department.id (same module, no FK) |
| hr_payslip.bank_last4 | varchar(4) null | Core HR / payroll | C | last four IBAN characters; shown as **** nnnn |
| hr_payslip_line | table | Core HR / payroll | C | Lines of a payslip. kind is earning, deduction or employer. PK id. Index payslip_id. FK payslip_id → hr_payslip.id. |
| hr_payslip_line.id / payslip_id / code / label / kind / amount | int / varchar(24) / varchar(80) / varchar(12) / numeric(12,2) | Core HR / payroll | C | pay value; payslip_id: FK → hr_payslip.id |
| hr_overtime_paid_week | table | Core HR / payroll | C | Which payroll run paid the overtime of an employee's ISO week (FR-PAY-009, added 2026-12-11). It is the guard that pays a week once: a week approved after its own month's run is brought forward to the next open run, and this row stops a second run from paying it again. A calculation replaces the rows of its own run, so a draft calculated twice gives the same rows; an approved run's rows stay. Self and HR payroll roles only, through payslips; no response returns the table itself. PK id. Unique (employee_id, week_start). Check overtime_minutes > 0. Index run_id. FK employee_id → hr_employee.id; run_id → hr_payroll_run.id. |
| hr_overtime_paid_week.id / employee_id / week_start / iso_year / iso_week / run_id / overtime_minutes / brought_forward | int / date / int / int / int / int / int / boolean | Core HR / payroll | C | working-time data that sets a pay value; week_start is the Monday of the ISO week; brought_forward is true when the week belongs to an earlier, already approved period; employee_id: FK → hr_employee.id; run_id: FK → hr_payroll_run.id |

### Core HR: self-service

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| hr_profile_change | table | Core HR / self-service | R | A request to change the first name, the last name or the work e-mail (FR-ESS-009). The employee asks, HR decides, and the employee record changes only on approval. A column that is NULL is not part of the request. Only the HRIS record is updated: `identity_user` keeps the sign-in e-mail and display name. PK id. Index employee_id; status. FK employee_id → hr_employee.id. Added by migration `ess_profile_change`. |
| hr_profile_change.id / employee_id / status / requested_at / decided_at | int / varchar(16) / timestamptz / timestamptz null | Core HR / self-service | R | status is pending, approved or rejected; employee_id: FK → hr_employee.id |
| hr_profile_change.first_name / last_name / work_email | varchar(80) null / varchar(80) null / varchar(254) null | Core HR / self-service | R | PII: the proposed values; seen by the employee and by HR (`employee:write`). Audit events hold the change id and the field names, never these values. |
| hr_profile_change.requested_by_user_id / decided_by_user_id | int null | Core HR / self-service | S | used for the self-decision check; not returned; → identity_user.id (logical, no FK) |
| hr_profile_change.note | varchar(200) null | Core HR / self-service | R | HR's note on the decision |

### Talent: skills catalogue

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_skill | table | Talent / skills | P | Skills catalogue. Fictional demo data. PK key. |
| ta_skill.key / name / category | varchar(40) / varchar(80) | Talent / skills | P | key: PK |
| ta_skill.keywords | json null | Talent / skills | P | synonyms the CV screening matches on (JSON list); Module 2 column |
| ta_course | table | Talent / skills | P | Course catalogue. Fictional demo data. PK key. Index skill_key. FK skill_key → ta_skill.key. |
| ta_course.key / title / skill_key / target_level / hours | varchar(40) / varchar(120) / int | Talent / skills | P | key: PK; skill_key: FK → ta_skill.key |
| ta_course.active / provider / delivery / capacity | bool / varchar(80) null / varchar(20) null / int null | Talent / skills | P | Module 2 columns (migration dc5861ba95a3) |
| ta_employee_skill | table | Talent / skills | R | Current skill level per employee. Fictional demo data. Self, line managers and HR read levels (learning/policy.py). Module 4 decision support reads levels through SkillsDirectory. PK (employee_id, skill_key). Check level BETWEEN 1 AND 5. FK skill_key → ta_skill.key. |
| ta_employee_skill.employee_id / skill_key / level | int / varchar(40) | Talent / skills | R | level 1 to 5; employee_id: PK part, → hr_employee.id (logical, no FK); skill_key: PK part, FK → ta_skill.key |
| ta_employee_skill.source / assessed_at | varchar(20) / timestamptz null | Talent / skills | R | who set the level; Module 2 columns (migration dc5861ba95a3) |

### Talent: recruiting

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_requisition | table | Talent / recruiting | R | Job requisition. HR sees all. A hiring manager sees own and reports' (recruiting/policy.py). Internal openings read visibility. PK id. Unique (created_by_user_id, idempotency_key). Check status IN ('draft','pending','open','on_hold','closed','cancelled'). Check visibility IN ('external','internal','both'). Check headcount BETWEEN 1 AND 50. Index status; department_id; hiring_manager_employee_id. |
| ta_requisition.id / title / department_id / position_id / hiring_manager_employee_id / headcount / status / visibility / rejection_reason / created_by_user_id / created_at / opened_at / closed_at | int / varchar(120) / int null / varchar(12) / varchar(10) / varchar(500) null / timestamptz / timestamptz null | Talent / recruiting | R | created_by_user_id is used for scope and four-eyes checks; department_id: → hr_department.id (logical, no FK); position_id: → hr_position.id (logical, no FK); hiring_manager_employee_id: → hr_employee.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK) |
| ta_requisition.approved_by_user_id / idempotency_key | int null / varchar(64) null | Talent / recruiting | S | written only; never read back; approved_by_user_id: → identity_user.id (logical, no FK) |
| ta_requisition_skill | table | Talent / recruiting | R | Skills a requisition asks for. Same audience as the requisition. PK (requisition_id, skill_key). Check weight BETWEEN 1 AND 5. Check min_level BETWEEN 1 AND 5. FK requisition_id → ta_requisition.id; skill_key → ta_skill.key. |
| ta_requisition_skill.requisition_id / skill_key / min_level / weight / required | int / varchar(40) / bool | Talent / recruiting | R | requisition_id: PK part, FK → ta_requisition.id; skill_key: PK part, FK → ta_skill.key |
| ta_requisition_keyword | table | Talent / recruiting | R | Extra CV keywords with a weight. Same audience as the requisition. PK id. Unique (requisition_id, term). Check weight BETWEEN 1 AND 5. Index requisition_id. FK requisition_id → ta_requisition.id. |
| ta_requisition_keyword.id / requisition_id / term / weight | int / varchar(60) | Talent / recruiting | R | requisition_id: FK → ta_requisition.id |
| ta_candidate | table | Talent / recruiting | R | A person outside the company. Candidates never sign in. HR and the hiring manager of the requisition see candidates. PK id. Unique email. Check source IN ('referral','job_board','agency','internal','other'). |
| ta_candidate.id / display_name / source / created_at | int / varchar(120) / varchar(12) / timestamptz | Talent / recruiting | R | PII. After an erasure `display_name` holds the placeholder "Erased candidate". `source` is not personal and stays, because hire statistics group by it. |
| ta_candidate.email | varchar(254) | Talent / recruiting | C | PII: candidate contact data; HR only, hidden from a hiring manager (recruiting/service.py CandidateView); unique. After an erasure it holds the placeholder `erased-<id>@erased.invalid`. |
| ta_candidate.retain_until | date null | Talent / recruiting | R | the keep-until date. HR lists candidates past it (`GET /talent/recruiting/candidates?retention=ended`) and erases them by hand. No scheduled job erases data. Cleared on erasure (FR-ATS-009). |
| ta_candidate.erased_at | timestamptz null | Talent / recruiting | R | set when HR erased the personal data (name, e-mail, CV text and CV file, stage reasons, interview notes, CV snippets). The row stays, so pipeline counts and hire statistics keep their numbers. Added by migration `m2_erasure_moves`. Cannot be undone. |
| ta_application | table | Talent / recruiting | R | An application. Exactly one of candidate_id and employee_id is set (internal mobility). HR and the hiring manager see it. PK id. Unique (created_by_user_id, idempotency_key); (candidate_id, requisition_id); (employee_id, requisition_id). Check length(cv_text) <= 20000. Check stage IN ('applied','screening','interview','offer','hired','rejected','withdrawn'). Check (candidate_id IS NULL) <> (employee_id IS NULL). Index candidate_id; requisition_id, stage. FK candidate_id → ta_candidate.id; requisition_id → ta_requisition.id. |
| ta_application.id / candidate_id / employee_id / requisition_id / stage / applied_at / updated_at | int / int null / varchar(12) / timestamptz | Talent / recruiting | R | candidate_id: FK → ta_candidate.id; employee_id: → hr_employee.id (logical, no FK); requisition_id: FK → ta_requisition.id |
| ta_application.cv_text | text | Talent / recruiting | C | PII: CV as plain text, at most 20000 characters; typed in, or extracted from an uploaded CV file (see `ta_application_cv`) and correctable by HR or the hiring manager; read by HR, the hiring manager and interview panelists; reads of the text are not audited |
| ta_application_cv | table | Talent / recruiting | C | The CV file of one application (.txt or text-based .pdf, at most 2 MB; added 2026-12-11, migration `ta_application_cv`). PK id. Unique application_id (one file per application; a new upload replaces it). Check content_type IN ('text/plain','application/pdf'). Check size_bytes BETWEEN 1 AND 2097152. FK application_id → ta_application.id. Deleted by `DELETE /applications/{id}/cv` and by candidate erasure (FR-ATS-002a, FR-ATS-009). |
| ta_application_cv.id / application_id / filename / content_type / size_bytes / pages / text_truncated / uploaded_at | int / int / varchar(100) / varchar(20) / int / int null / bool / timestamptz | Talent / recruiting | C | PII: the file name may hold a person's name; application_id: FK → ta_application.id; pages is set for a PDF; text_truncated is true when the extracted text was cut at 20000 characters |
| ta_application_cv.data | bytea | Talent / recruiting | C | PII: the uploaded file itself. Returned only by `GET /applications/{id}/cv` (attachment, `nosniff`, `no-store`; audited as `application.cv_downloaded`); never in a list or a view |
| ta_application_cv.uploaded_by_user_id | int | Talent / recruiting | S | written for the audit trail; not returned; → identity_user.id (logical, no FK) |
| ta_application.created_by_user_id / idempotency_key | int null / varchar(64) null | Talent / recruiting | S | not in ApplicationView (recruiting/service.py); created_by_user_id: → identity_user.id (logical, no FK) |
| ta_application_event | table | Talent / recruiting | R | Append-only stage history of an application. PK id. Index application_id. FK application_id → ta_application.id. |
| ta_application_event.id / application_id / from_stage / to_stage / reason / at | int / varchar(12) null / varchar(12) / varchar(500) null / timestamptz | Talent / recruiting | R | application_id: FK → ta_application.id |
| ta_application_event.actor_user_id | int null | Talent / recruiting | S | not in EventView (recruiting/service.py); → identity_user.id (logical, no FK) |
| ta_screening_result | table | Talent / recruiting | C | One CV scoring run. History is kept, so an old score stays explainable. A score is a rating of a person. PK id. Index application_id. FK application_id → ta_application.id. |
| ta_screening_result.id / application_id / score / explanation / rules_version / computed_at | int / float / json / varchar(20) / timestamptz | Talent / recruiting | C | explanation is JSON with matched terms and snippets of the CV; application_id: FK → ta_application.id |
| ta_interview | table | Talent / recruiting | R | Scheduled interview. Duration 15 to 240 minutes. PK id. Check status IN ('scheduled','completed','cancelled'). Check duration_min BETWEEN 15 AND 240. Check kind IN ('screening_call','technical','panel','culture'). Index application_id. FK application_id → ta_application.id. |
| ta_interview.id / application_id / kind / scheduled_at / duration_min / status | int / varchar(16) / timestamptz / varchar(10) | Talent / recruiting | R | application_id: FK → ta_application.id |
| ta_interview.created_by_user_id | int null | Talent / recruiting | S | not in InterviewView (recruiting/service.py); → identity_user.id (logical, no FK) |
| ta_interview_panelist | table | Talent / recruiting | R | Who sits on an interview panel. PK (interview_id, employee_id). Index employee_id. FK interview_id → ta_interview.id. |
| ta_interview_panelist.interview_id / employee_id | int | Talent / recruiting | R | interview_id: PK part, FK → ta_interview.id; employee_id: PK part, → hr_employee.id (logical, no FK) |
| ta_interview_feedback | table | Talent / recruiting | C | Panelist feedback on a candidate: ratings, recommendation and notes. One per panelist and interview. PK id. Unique (interview_id, panelist_employee_id). Check recommendation IN ('strong_yes','yes','no','strong_no'). Index interview_id. FK interview_id → ta_interview.id. |
| ta_interview_feedback.id / interview_id / panelist_employee_id / ratings / recommendation / notes / submitted_at | int / json / varchar(10) / text / timestamptz | Talent / recruiting | C | HR and the hiring manager read all; a panelist reads only their own (recruiting/policy.py); interview_id: FK → ta_interview.id; panelist_employee_id: → hr_employee.id (logical, no FK) |
| ta_hire_decision | table | Talent / recruiting | C | Hire or reject decision with a reason. One per application. PK id. Unique application_id. Check outcome IN ('hire','reject'). FK application_id → ta_application.id. |
| ta_hire_decision.id / application_id / outcome / reason / start_date / decided_at | int / varchar(8) / varchar(1000) / date null / timestamptz | Talent / recruiting | C | application_id: unique, FK → ta_application.id |
| ta_hire_decision.decided_by_user_id | int | Talent / recruiting | S | not in DecisionView (recruiting/service.py); → identity_user.id (logical, no FK) |

### Talent: lifecycle

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_checklist_template | table | Talent / lifecycle | R | Checklist templates. Versions are immutable rows: a change adds a row with the next version in the same family_id. PK id. Unique (family_id, version). Check kind IN ('onboarding','offboarding'). Index family_id. |
| ta_checklist_template.id / family_id / kind / name / department_id / active / version / created_by_user_id / created_at | int / varchar(12) / varchar(80) / int null / bool / timestamptz | Talent / lifecycle | R | HR configuration, no personal data; department_id: → hr_department.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK) |
| ta_checklist_template_item | table | Talent / lifecycle | R | Items of a checklist template. PK id. Check category IN ('task','document','access_grant','access_revoke'). Check owner_kind IN ('hr','manager','self','department'). Index template_id. FK template_id → ta_checklist_template.id. |
| ta_checklist_template_item.id / template_id / position / title / category / owner_kind / owner_department_id / offset_days / system_key / document_type | int / varchar(120) / varchar(14) / varchar(10) / int null / varchar(40) null | Talent / lifecycle | R | HR configuration, no personal data; template_id: FK → ta_checklist_template.id; owner_department_id: → hr_department.id (logical, no FK) |
| ta_access_system | table | Talent / lifecycle | R | Systems a person may need access to. Demo systems only: with the default `recorded` adapter nothing connects to them, and with the optional webhook one operator-set URL receives the signed requests (FR-LIFE-014). PK key. |
| ta_access_system.key / name / owner_department_id | varchar(40) / varchar(80) / int null | Talent / lifecycle | R | key: PK; owner_department_id: → hr_department.id (logical, no FK) |
| ta_lifecycle_case | table | Talent / lifecycle | R | An onboarding or offboarding case. HR, the team manager and (once active) the person see it. A leaver's draft stays private. PK id. Unique application_id; (created_by_user_id, idempotency_key); (employee_id, kind) where status IN ('draft','pending_approval','active'). Check status IN ('draft','pending_approval','active','completed','cancelled','rejected'). Check kind IN ('onboarding','offboarding'). Index status; employee_id; department_id; manager_employee_id. FK template_id → ta_checklist_template.id. |
| ta_lifecycle_case.id / kind / employee_id / application_id / position_id / department_id / manager_employee_id / effective_date / template_id / template_version / status / created_by_user_id / submitted_by_user_id / decided_by_user_id / decided_at / rejection_reason / termination_applied / created_at / activated_at / closed_at | int / varchar(12) / int null / date / varchar(16) / timestamptz null / varchar(500) null / bool / timestamptz | Talent / lifecycle | R | one case per application; one open case per person and kind; employee_id: → hr_employee.id (logical, no FK); application_id: unique, → ta_application.id (same module, no FK); position_id: → hr_position.id (logical, no FK); department_id: → hr_department.id (logical, no FK); manager_employee_id: → hr_employee.id (logical, no FK); template_id: FK → ta_checklist_template.id; created_by_user_id: → identity_user.id (logical, no FK); submitted_by_user_id: → identity_user.id (logical, no FK); decided_by_user_id: → identity_user.id (logical, no FK) |
| ta_lifecycle_case.person_name / job_title | varchar(120) null | Talent / lifecycle | R | PII: name and job of a joiner before an employee record exists |
| ta_lifecycle_case.exit_reason | varchar(20) null | Talent / lifecycle | C | reason for leaving |
| ta_lifecycle_case.idempotency_key | varchar(64) null | Talent / lifecycle | S | written only; never read back |
| ta_lifecycle_task | table | Talent / lifecycle | R | Tasks of a case. Assigned to one employee or to the HR group, never both. PK id. Check category IN ('task','access_grant','access_revoke'). Check (assignee_employee_id IS NULL) <> (assignee_role IS NULL). Check status IN ('open','done','blocked','skipped'). Index status, due_date; assignee_employee_id; case_id. FK case_id → ta_lifecycle_case.id. |
| ta_lifecycle_task.id / case_id / title / category / assignee_employee_id / assignee_role / due_date / status / note / system_key / done_at | int / varchar(120) / varchar(14) / int null / varchar(8) null / date / varchar(8) / varchar(500) null / varchar(40) null / timestamptz null | Talent / lifecycle | R | case_id: FK → ta_lifecycle_case.id; assignee_employee_id: → hr_employee.id (logical, no FK) |
| ta_lifecycle_task.done_by_user_id / overdue_notified_at | int null / timestamptz null | Talent / lifecycle | S | no response model returns them; done_by_user_id: → identity_user.id (logical, no FK) |
| ta_lifecycle_document | table | Talent / lifecycle | R | Document tracking: a status. Files sent for it sit in `ta_lifecycle_file`. PK id. Check status IN ('missing','received','verified','waived'). Index case_id. FK case_id → ta_lifecycle_case.id. |
| ta_lifecycle_document.id / case_id / document_type / status / due_date / note / checked_at | int / varchar(40) / varchar(10) / date / varchar(300) null / timestamptz null | Talent / lifecycle | R | case_id: FK → ta_lifecycle_case.id |
| ta_lifecycle_document.checked_by_user_id | int null | Talent / lifecycle | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| ta_access_grant | table | Talent / lifecycle | R | Access to a demo system. HR or a manager above the person sees it. It tracks a task and its proof, not a real account. PK id. Check status IN ('requested','active','revoked'). Index employee_id, status. FK system_key → ta_access_system.key; case_id → ta_lifecycle_case.id; granted_task_id → ta_lifecycle_task.id; revoked_task_id → ta_lifecycle_task.id. |
| ta_access_grant.id / employee_id / system_key / case_id / status / granted_at / revoked_at | int / varchar(40) / int null / varchar(10) / timestamptz null | Talent / lifecycle | R | employee_id: → hr_employee.id (logical, no FK); system_key: FK → ta_access_system.key; case_id: FK → ta_lifecycle_case.id |
| ta_access_grant.granted_task_id / revoked_task_id | int null | Talent / lifecycle | S | link to the task that granted or revoked; not returned; granted_task_id: FK → ta_lifecycle_task.id; revoked_task_id: FK → ta_lifecycle_task.id |
| ta_access_request | table | Talent / lifecycle | R | One call to the access provisioner for one access grant (grant or revoke; added 2026-12-11, migration `lifecycle_access_files`). Written in the same transaction as the case change, then delivered after commit (outbox pattern, ADR-006). PK id. Unique idempotency_key (`uq_ta_access_request_key`). Check action IN ('grant','revoke'). Check mode IN ('recorded','webhook'). Check status IN ('requested','provisioned','revoked','failed','recorded'). Index (status, next_attempt_at); grant_id; task_id. FK grant_id → ta_access_grant.id; task_id → ta_lifecycle_task.id; case_id → ta_lifecycle_case.id. No secret, no signature and no request body is stored. |
| ta_access_request.id / grant_id / task_id / case_id / action / mode / status / attempts / next_attempt_at / created_at / updated_at / delivered_at | int / int / int null / int null / varchar(8) / varchar(10) / varchar(12) / int / timestamptz null / timestamptz | Talent / lifecycle | R | ids and codes only; grant_id, task_id and case_id: FK inside Talent; next_attempt_at: not sent before this moment (a leaver's revoke waits for the last working day) |
| ta_access_request.idempotency_key | varchar(64) | Talent / lifecycle | S | sent as the `Idempotency-Key` header on every attempt; not returned by the API |
| ta_access_request.last_error | varchar(40) null | Talent / lifecycle | R | a short error code of the last failed attempt; never a response body or a URL |
| ta_lifecycle_file | table | Talent / lifecycle | C | A file on a joiner or leaver task or document (PDF, TXT, PNG or JPG, at most 2 MB, at most 10 per item; fictional demo files only; added 2026-12-11, migration `lifecycle_access_files`). PK id. Check (task_id IS NULL) <> (document_id IS NULL). Check content_type IN ('application/pdf','text/plain','image/png','image/jpeg'). Index case_id; task_id; document_id. FK case_id → ta_lifecycle_case.id; task_id → ta_lifecycle_task.id; document_id → ta_lifecycle_document.id. Deleted by `DELETE /files/{id}`, at once when the case is cancelled, and by the worker job `lifecycle_file_retention` `PEOPLEOS_LIFECYCLE_FILE_RETENTION_DAYS` days (365 by default) after a completed case closed (FR-LIFE-015). |
| ta_lifecycle_file.id / case_id / task_id / document_id / filename / content_type / size_bytes / sha256 / uploaded_at | int / int / int null / int null / varchar(120) / varchar(32) / int / varchar(64) / timestamptz | Talent / lifecycle | C | PII: the file name may hold a person's name; the sha256 is of the content |
| ta_lifecycle_file.content | bytea | Talent / lifecycle | C | PII: the file itself; loaded only when a file is downloaded (`GET /files/{id}`, attachment, `nosniff`, `no-store`, audited) |
| ta_lifecycle_file.uploaded_by_user_id | int | Talent / lifecycle | S | written for the audit trail; not returned; → identity_user.id (logical, no FK) |

### Talent: performance

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_review_cycle | table | Talent / performance | P | Review cycle: name, period, status and due dates. Every employee sees cycles (performance:use). PK id. Check period_end > period_start. Check status IN ('draft','goal_setting','self_review','manager_review','calibration','released'). Index status. |
| ta_review_cycle.id / name / period_start / period_end / status / self_due / manager_due / released_at | int / varchar(80) / date / varchar(16) / timestamptz null | Talent / performance | P |  |
| ta_review_cycle.created_by_user_id / created_at | int null / timestamptz | Talent / performance | S | not in CycleView (talent/performance/service.py); created_by_user_id: → identity_user.id (logical, no FK) |
| ta_goal | table | Talent / performance | P | Goals. Company and department goals are P. Person goals are R: owner, managers and HR (performance/policy.py goal_visible). PK id. Check owner_kind IN ('company','department','person'). Check status IN ('active','done','dropped'). Check weight > 0. Check kind IN ('objective','key_result','kpi'). Index cycle_id, owner_employee_id; cycle_id; parent_goal_id. FK cycle_id → ta_review_cycle.id; parent_goal_id → ta_goal.id. |
| ta_goal.id / cycle_id / owner_kind / owner_employee_id / owner_department_id / parent_goal_id / kind / title / description / unit / baseline / target / current / weight / status / due_on | int / varchar(12) / int null / varchar(120) / varchar(500) null / varchar(16) null / float null / float / varchar(8) / date null | Talent / performance | P | P for owner_kind company or department, R for person; cycle_id: FK → ta_review_cycle.id; owner_employee_id: → hr_employee.id (logical, no FK); owner_department_id: → hr_department.id (logical, no FK); parent_goal_id: FK → ta_goal.id |
| ta_goal.created_by_user_id / created_at / updated_at | int null / timestamptz | Talent / performance | S | not in GoalView; created_by_user_id: → identity_user.id (logical, no FK) |
| ta_goal_checkin | table | Talent / performance | R | Append-only measurements of a goal. The goal's current value is the latest value. PK id. Index goal_id. FK goal_id → ta_goal.id. |
| ta_goal_checkin.id / goal_id / value / note / at | int / float / varchar(500) null / timestamptz | Talent / performance | R | goal_id: FK → ta_goal.id |
| ta_goal_checkin.by_user_id | int null | Talent / performance | S | not in CheckinView; → identity_user.id (logical, no FK) |
| ta_review | table | Talent / performance | C | Self and manager reviews with ratings. The employee sees the manager review only after release. A manager draft is never visible to the employee. PK id. Unique (cycle_id, employee_id, kind). Check calibrated_overall IS NULL OR calibrated_overall BETWEEN 1 AND 5. Check overall IS NULL OR overall BETWEEN 1 AND 5. Check final_overall IS NULL OR final_overall BETWEEN 1 AND 5. Check status IN ('draft','submitted'). Check kind IN ('self','manager'). Index cycle_id; employee_id. FK cycle_id → ta_review_cycle.id. |
| ta_review.id / cycle_id / employee_id / kind / ratings / overall / comments / status / submitted_at / calibrated_overall / calibration_note / final_overall / released_at | int / varchar(8) / json / int null / text null / varchar(10) / timestamptz null / varchar(500) null | Talent / performance | C | performance rating and written feedback; a released rating never changes; cycle_id: FK → ta_review_cycle.id; employee_id: → hr_employee.id (logical, no FK) |
| ta_review.reviewer_employee_id | int null | Talent / performance | C | returned as reviewer_name, not as an id (ReviewView); → hr_employee.id (logical, no FK) |
| ta_review.calibrated_by_user_id / calibrated_at | int null / timestamptz null | Talent / performance | S | not in ReviewView; calibrated_by_user_id: → identity_user.id (logical, no FK) |
| ta_feedback_request | table | Talent / performance | R | Who still owes a 360 answer. It keeps no answer time and no key to the answer, so anonymity holds. PK id. Unique (cycle_id, subject_employee_id, provider_employee_id). Check status IN ('requested','answered'). Index provider_employee_id; subject_employee_id; cycle_id. FK cycle_id → ta_review_cycle.id. |
| ta_feedback_request.id / cycle_id / subject_employee_id / provider_employee_id / status / due_on | int / varchar(10) / date null | Talent / performance | R | the requester sees the names of the people asked; nobody sees who answered what; cycle_id: FK → ta_review_cycle.id; subject_employee_id: → hr_employee.id (logical, no FK); provider_employee_id: → hr_employee.id (logical, no FK) |
| ta_feedback_request.requested_by_user_id / created_on | int null / date | Talent / performance | S | used only to find requests sent by me; requested_by_user_id: → identity_user.id (logical, no FK) |
| ta_feedback_response | table | Talent / performance | C | One anonymous 360 answer. Random UUID id, no provider column and no time. A summary needs at least 3 answers. PK id. Index subject_employee_id; cycle_id. FK cycle_id → ta_review_cycle.id. |
| ta_feedback_response.id / cycle_id / subject_employee_id / ratings / comments | varchar(36) / int / json / text null | Talent / performance | C | 360 feedback; no link to the rater; id is a UUID in varchar(36); cycle_id: FK → ta_review_cycle.id; subject_employee_id: → hr_employee.id (logical, no FK) |
| ta_feedback_response.submitted_on | date | Talent / performance | S | calendar date only; never returned, so times cannot line up |
| ta_feedback_note | table | Talent / performance | R | Continuous feedback between colleagues: a note or a recognition. PK id. Check kind IN ('note','recognition'). Check visibility IN ('private','shared'). Index to_employee_id; created_at; from_employee_id. |
| ta_feedback_note.id / from_employee_id / to_employee_id / kind / text / visibility / created_at | int / varchar(12) / varchar(1000) / varchar(8) / timestamptz | Talent / performance | R | private notes: sender, recipient and the recipient's managers; shared notes: everyone (P); from_employee_id: → hr_employee.id (logical, no FK); to_employee_id: → hr_employee.id (logical, no FK) |

### Talent: learning

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_training_program | table | Talent / learning | P | Training programs: an ordered list of courses. PK key. |
| ta_training_program.key / title / description / active | varchar(40) / varchar(120) / text / bool | Talent / learning | P | key: PK |
| ta_program_course | table | Talent / learning | P | Courses of a program, in order. PK (program_key, course_key). Unique (program_key, position). Check position >= 1. FK program_key → ta_training_program.key; course_key → ta_course.key. |
| ta_program_course.program_key / course_key / position | varchar(40) / int | Talent / learning | P | program_key: PK part, FK → ta_training_program.key; course_key: PK part, FK → ta_course.key |
| ta_enrolment | table | Talent / learning | R | Course enrolment. One open enrolment per person and course. PK id. Unique (employee_id, course_key) where status = 'enrolled'. Check status IN ('enrolled','completed','withdrawn'). Check outcome IS NULL OR outcome IN ('pass','fail'). Index course_key; employee_id, status. FK course_key → ta_course.key; program_key → ta_training_program.key. |
| ta_enrolment.id / employee_id / course_key / program_key / status / enrolled_at / completed_at / outcome | int / varchar(40) / varchar(40) null / varchar(12) / timestamptz / timestamptz null / varchar(4) null | Talent / learning | R | self, line managers and HR (learning/policy.py); employee_id: → hr_employee.id (logical, no FK); course_key: FK → ta_course.key; program_key: FK → ta_training_program.key |
| ta_enrolment.enrolled_by_user_id / completed_by_user_id | int null | Talent / learning | S | written for the audit trail; no response model returns it; enrolled_by_user_id: → identity_user.id (logical, no FK); completed_by_user_id: → identity_user.id (logical, no FK) |
| ta_competency_assessment | table | Talent / learning | R | Append-only history of skill assessments. The current level lives in ta_employee_skill. PK id. Check source IN ('self','manager','course','certification'). Check level BETWEEN 1 AND 5. Index employee_id, skill_key. FK skill_key → ta_skill.key. |
| ta_competency_assessment.id / employee_id / skill_key / level / source / note / assessed_at / assessor_user_id | int / varchar(40) / varchar(14) / varchar(500) null / timestamptz / int null | Talent / learning | R | assessor is returned as a display name, not an id; employee_id: → hr_employee.id (logical, no FK); skill_key: FK → ta_skill.key; assessor_user_id: → identity_user.id (logical, no FK) |
| ta_certification_type | table | Talent / learning | P | Certification catalogue. Fictional demo data. PK key. Check grants_level IS NULL OR grants_level BETWEEN 1 AND 5. Check validity_months IS NULL OR validity_months BETWEEN 1 AND 120. FK skill_key → ta_skill.key. |
| ta_certification_type.key / name / skill_key / grants_level / validity_months | varchar(40) / varchar(120) / varchar(40) null / int null | Talent / learning | P | key: PK; skill_key: FK → ta_skill.key |
| ta_employee_certification | table | Talent / learning | R | Certificates held by employees. Self, line managers and HR read them. PK id. Unique (employee_id, type_key, issued_on). Check expires_on IS NULL OR expires_on >= issued_on. Index expires_on; employee_id. FK type_key → ta_certification_type.key. |
| ta_employee_certification.id / employee_id / type_key / issued_on / expires_on / evidence_ref / revoked_at | int / varchar(40) / date / date null / varchar(200) null / timestamptz null | Talent / learning | R | evidence_ref is a free-text reference, no file; employee_id: → hr_employee.id (logical, no FK); type_key: FK → ta_certification_type.key |
| ta_employee_certification.verified_by_user_id | int null | Talent / learning | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| ta_certification_reminder | table | Talent / learning | S | One row per certification and threshold. It makes each reminder exactly-once. PK (certification_id, threshold_days). FK certification_id → ta_employee_certification.id. |
| ta_certification_reminder.certification_id / threshold_days / sent_at | int / timestamptz | Talent / learning | S | ledger; no API returns it; certification_id: PK part, FK → ta_employee_certification.id; threshold_days: PK part |

### Talent: career

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| ta_career_path | table | Talent / career | P | Career paths. Fictional demo data. PK key. |
| ta_career_path.key / name / description / active | varchar(40) / varchar(120) / text / bool | Talent / career | P | key: PK |
| ta_career_step | table | Talent / career | P | Steps of a career path, in order. PK id. Unique (path_key, position). Check position >= 1. Index path_key. FK path_key → ta_career_path.key. |
| ta_career_step.id / path_key / position / title / summary | int / varchar(40) / varchar(120) / text | Talent / career | P | path_key: FK → ta_career_path.key |
| ta_career_step_skill | table | Talent / career | P | Skills a career step needs. PK (step_id, skill_key). Check weight BETWEEN 1 AND 5. Check required_level BETWEEN 1 AND 5. FK step_id → ta_career_step.id; skill_key → ta_skill.key. |
| ta_career_step_skill.step_id / skill_key / required_level / weight | int / varchar(40) | Talent / career | P | step_id: PK part, FK → ta_career_step.id; skill_key: PK part, FK → ta_skill.key |
| ta_career_target | table | Talent / career | R | The career step a person aims for. One target each. PK employee_id. Index step_id. FK step_id → ta_career_step.id. |
| ta_career_target.employee_id / step_id / set_at | int / timestamptz | Talent / career | R | the person sees their own target (career/policy.py); employee_id: PK, → hr_employee.id (logical, no FK); step_id: FK → ta_career_step.id |
| ta_critical_position | table | Talent / career | R | A position HR marked as critical. Only these get a succession plan. PK position_id. Index department_id. |
| ta_critical_position.position_id / department_id / reason / marked_at | int / varchar(300) / timestamptz | Talent / career | R | department_id is copied when the position is marked; position_id: PK, → hr_position.id (logical, no FK); department_id: → hr_department.id (logical, no FK) |
| ta_critical_position.marked_by_user_id | int | Talent / career | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| ta_potential_nomination | table | Talent / career | C | A person put forward as high potential. It counts only after HR confirms it. One open nomination per person. PK id. Unique (employee_id) where status IN ('nominated','confirmed'). Check status IN ('nominated','confirmed','declined','withdrawn'). Index employee_id. FK cycle_id → ta_review_cycle.id. |
| ta_potential_nomination.id / employee_id / cycle_id / rule_snapshot / status / nominated_by_user_id / reason / decided_by_user_id / decided_at / decision_note / created_at | int / int null / json / varchar(12) / varchar(500) / timestamptz null / varchar(500) null / timestamptz | Talent / career | C | potential flag; HR and the person's managers see it; the person never sees it, not even their own (career/policy.py); employee_id: → hr_employee.id (logical, no FK); cycle_id: FK → ta_review_cycle.id; nominated_by_user_id: → identity_user.id (logical, no FK); decided_by_user_id: → identity_user.id (logical, no FK) |
| ta_potential_nomination.rule_version / nominated_by_employee_id | varchar(20) / int null | Talent / career | S | written only; never read back; nominated_by_employee_id: → hr_employee.id (logical, no FK) |
| ta_succession_plan | table | Talent / career | C | Succession plan for a critical position. HR only; a person never sees succession plans, not even their own. PK id. Unique position_id. Check risk_of_loss IN ('low','medium','high'). FK target_step_id → ta_career_step.id. |
| ta_succession_plan.id / position_id / incumbent_employee_id / target_step_id / risk_of_loss / created_at / updated_at | int / int null / varchar(6) / timestamptz | Talent / career | C | risk_of_loss is low, medium or high; position_id: unique, → hr_position.id (logical, no FK); incumbent_employee_id: → hr_employee.id (logical, no FK); target_step_id: FK → ta_career_step.id |
| ta_succession_plan.owner_user_id | int | Talent / career | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| ta_successor | table | Talent / career | C | Named successors of a plan, ranked 1 to 5. A person never sees these rows. PK (plan_id, employee_id). Unique (plan_id, rank). Check readiness IN ('ready_now','one_to_two_years','later'). Check rank BETWEEN 1 AND 5. Index employee_id. FK plan_id → ta_succession_plan.id. |
| ta_successor.plan_id / employee_id / readiness / rank / note | int / varchar(16) / varchar(300) | Talent / career | C | plan_id: PK part, FK → ta_succession_plan.id; employee_id: PK part, → hr_employee.id (logical, no FK) |
| ta_internal_application | table | Talent / career | R | What career knew about an internal applicant at application time (a snapshot). PK application_id. Index employee_id. FK application_id → ta_application.id. |
| ta_internal_application.application_id / employee_id / from_department_id / from_job_title / created_at | int / varchar(120) / timestamptz | Talent / career | R | application_id: PK, FK → ta_application.id; employee_id: → hr_employee.id (logical, no FK); from_department_id: → hr_department.id (logical, no FK) |
| ta_internal_notice | table | Talent / career | S | Ledger of stage changes the internal mobility scan already handled. The key makes each change count once. PK application_event_id. FK application_event_id → ta_application_event.id. |
| ta_internal_notice.application_event_id / handled_at | int / timestamptz | Talent / career | S | ledger; no API returns it; application_event_id: PK, FK → ta_application_event.id |
| ta_internal_move | table | Talent / career | R | Ledger of internal hires that HR applied to the Module 1 employee record through the `JobMoves` port (FR-CAREER-005). The primary key makes each hire apply once: a second request finds the row and changes nothing. A refusal by Module 1 rolls the row back. PK application_id. Index employee_id. FK application_id → ta_application.id. Added by migration `m2_erasure_moves`. |
| ta_internal_move.application_id / employee_id / effective_date / kind / change_types | int / int / date / varchar(10) / varchar(80) | Talent / career | R | kind is promotion or lateral; change_types lists the job-history change types Module 1 wrote (comma separated); application_id: PK, FK → ta_application.id; employee_id: → hr_employee.id (logical, no FK) |
| ta_internal_move.applied_by_user_id / applied_at | int / timestamptz | Talent / career | S | the HR person who applied the move; not returned as an id; → identity_user.id (logical, no FK) |

### People Analytics: dashboard

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| pa_metric_snapshot | table | People Analytics / dashboard | R | Frozen month-end value of one indicator. department_id NULL means the company. Aggregate only. PK id. Unique (month, department_id, metric_key). |
| pa_metric_snapshot.id / month / department_id / metric_key / value / n / suppressed / created_at / created_by_user_id | int / date / int null / varchar(40) / numeric(14,4) null / bool / timestamptz | People Analytics / dashboard | R | value is NULL when the group has fewer people than k; labour_cost_month and labour_cost_per_fte are pay-based (class C, need analytics:cost:read; dashboard/metrics.py); department_id: → hr_department.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK) |
| pa_output_entry | table | People Analytics / dashboard | R | Work output that HR enters by hand: one measure, one month, one department (or the whole company). The dashboard divides it by the month's FTE (output per FTE, FR-DASH-010; added 2026-12-11, migration `pa_output_entry`). PK id. Unique (month, department_id, measure_key); a second unique index on (month, measure_key) where department_id IS NULL, because SQL treats NULLs as distinct. Index month. HR only (`analytics:plan` and `analytics:read:all`). |
| pa_output_entry.id / month / department_id / measure_key / measure_name / unit / value / created_at / updated_at | int / date / int null / varchar(60) / varchar(60) / varchar(24) / numeric(18,2) / timestamptz | People Analytics / dashboard | R | month is the first day of the month; measure_key is the name trimmed, with inner spaces collapsed and case folded, so "Revenue" and "revenue " are one measure; department_id NULL means the whole company and is → hr_department.id (logical, no FK); no personal data |
| pa_output_entry.created_by_user_id / updated_by_user_id | int null | People Analytics / dashboard | S | written for the audit trail; not returned; → identity_user.id (logical, no FK) |

### People Analytics: planning

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| pa_forecast_run | table | People Analytics / planning | R | A saved forecast. Needs analytics:read:all; the labour_cost target also needs analytics:cost:read (planning/policy.py). PK id. Unique content_hash; unique (created_by_user_id, idempotency_key). Index created_at. |
| pa_forecast_run.content_hash / idempotency_key / request_hash | varchar(64) null | People Analytics / planning | R | added 2026-12-11 (FR-FORECAST-009). content_hash is a SHA-256 digest of the scope, the method used, the parameters, the 36-month history and the result, without the name or the owner; it is unique (`uq_pa_forecast_run_content`), so saving the same forecast twice gives one run. NULL for runs saved before the column existed. idempotency_key is the optional `Idempotency-Key` header, unique per user (`uq_pa_forecast_run_idem`); request_hash is the hash of the request body that the key was first used with, so the same key with another request is refused (422). No personal data. |
| pa_forecast_run.id / name / target / department_id / method / params / horizon / mape / points / data_label / created_at / created_by_user_id | int / varchar(120) / varchar(24) / int null / json / varchar(16) / timestamptz | People Analytics / planning | R | aggregate numbers; labour_cost target is pay-based (class C); data_label is synthetic; department_id: → hr_department.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK) |
| pa_scenario | table | People Analytics / planning | C | A saved what-if scenario. Needs analytics:read:all and analytics:cost:read. Owner or HR admin may change it. PK id. Index owner_user_id. |
| pa_scenario.id / name / levers / result / as_of / owner_user_id / created_at / updated_at | int / varchar(120) / json / date / timestamptz | People Analytics / planning | C | pay-based results; owner_user_id: → identity_user.id (logical, no FK) |

### People Analytics: attrition

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| pa_model_run | table | People Analytics / attrition | R | One trained attrition model. At most one row has status active. Managing needs attrition:model:manage. PK id. Unique (status) where status = 'active'. |
| pa_model_run.id / status / algorithm / features / coefficients / metrics / n_train / n_test / data_label / threshold / trained_at / trained_by_user_id / activated_at | int / varchar(16) / varchar(32) / json / float / timestamptz / timestamptz null | People Analytics / attrition | R | model card and coefficients are returned (attrition/api.py AttritionModelRunOut); trained_by_user_id: → identity_user.id (logical, no FK) |
| pa_model_run.seed / means / stds / intercept | int / json / float | People Analytics / attrition | S | model internals; not in AttritionModelRunOut (attrition/api.py) |
| pa_risk_score | table | People Analytics / attrition | C | Attrition risk score per person and model run. HR admin only (attrition:read). PK (model_run_id, employee_id). FK model_run_id → pa_model_run.id. |
| pa_risk_score.model_run_id / employee_id / probability / band / contributions | int / float / varchar(8) / json | People Analytics / attrition | C | attrition risk score; contributions are returned as top factors; model_run_id: PK part, FK → pa_model_run.id; employee_id: PK part, → hr_employee.id (logical, no FK) |
| pa_risk_score.scored_at | timestamptz | People Analytics / attrition | S | never read back |
| pa_risk_review | table | People Analytics / attrition | C | A human review of a risk score: a decision and a note. Visible with the score (HR admin). PK id. Index employee_id, created_at. FK model_run_id → pa_model_run.id. |
| pa_risk_review.id / model_run_id / employee_id / reviewer_user_id / decision / note / created_at | int / varchar(16) / text / timestamptz | People Analytics / attrition | C | free-text note about a person; model_run_id: FK → pa_model_run.id; employee_id: → hr_employee.id (logical, no FK); reviewer_user_id: → identity_user.id (logical, no FK) |

### People Analytics: skills

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| pa_skill_target | table | People Analytics / skills | P | HR's target level and share per department. It replaces the planned pa_skill_supply: supply is computed live from the skills port. PK (department_id, skill_key). |
| pa_skill_target.department_id / skill_key / target_level / target_share / updated_at | int / varchar(40) / numeric(5,2) / timestamptz | People Analytics / skills | P | department_id: PK part, → hr_department.id (logical, no FK); skill_key: PK part, → ta_skill.key (logical, no FK) |
| pa_skill_target.updated_by_user_id | int | People Analytics / skills | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |

### Module 4: workflows

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| xp_workflow_definition | table | Module 4 / workflows | P | Versioned request types. Old versions are kept while instances reference them. PK id. Unique (key, version). Index key. |
| xp_workflow_definition.id / key / version / name / description / category / fields / fulfilment_group / fulfilment_name / is_active / created_at / created_by_user_id | int / varchar(40) / varchar(80) / varchar(300) / varchar(24) / json / varchar(24) null / varchar(80) null / bool / timestamptz / int null | Module 4 / workflows | P | JSON fields; created_by_user_id: → identity_user.id (logical, no FK) |
| xp_workflow_step | table | Module 4 / workflows | P | Steps of a definition. PK id. Unique (definition_id, position). FK definition_id → xp_workflow_definition.id. |
| xp_workflow_step.id / definition_id / position / name / assignee | int / varchar(80) / varchar(24) | Module 4 / workflows | P | definition_id: FK → xp_workflow_definition.id |
| xp_workflow_instance | table | Module 4 / workflows | R | A running or finished request. Visible to the requester, assignees, the manager chain and HR. PK id. Unique (requester_user_id, idempotency_key). Index state; requester_user_id. FK definition_id → xp_workflow_definition.id. |
| xp_workflow_instance.id / definition_id / requester_user_id / requester_employee_id / title / state / current_step / created_at / updated_at | int / int null / varchar(160) / varchar(24) / timestamptz | Module 4 / workflows | R | definition_id: FK → xp_workflow_definition.id; requester_user_id: → identity_user.id (logical, no FK); requester_employee_id: → hr_employee.id (logical, no FK) |
| xp_workflow_instance.payload | json | Module 4 / workflows | R | JSON form answers (e.g. leave dates, notes); visible to requester, assignees, manager chain, HR |
| xp_workflow_instance.idempotency_key | varchar(64) null | Module 4 / workflows | S | unique per requester |
| xp_workflow_instance.request_hash | varchar(64) null | Module 4 / workflows | R | SHA-256 of the definition key and the submitted payload. Set only when an idempotency key is sent. A reused key with a different hash gets 422 `idempotency_key_reused`. Rows from before migration `e0cb7010ca5e` have NULL and keep the old behaviour. |
| xp_workflow_task | table | Module 4 / workflows | R | Approval and fulfilment tasks. Audit trail of decisions and comments; proposed retention 7 years. PK id. Index assignee_group; instance_id; assignee_employee_id; status. FK instance_id → xp_workflow_instance.id. |
| xp_workflow_task.id / instance_id / kind / position / name / assignee_employee_id / assignee_group / status / decided_by_user_id / decided_at / comment / created_at | int / varchar(16) / varchar(80) / int null / varchar(24) null / timestamptz null / varchar(500) null / timestamptz | Module 4 / workflows | R | instance_id: FK → xp_workflow_instance.id; assignee_employee_id: → hr_employee.id (logical, no FK); decided_by_user_id: → identity_user.id (logical, no FK) |
| xp_workflow_history | table | Module 4 / workflows | R | State changes of an instance. Audit trail of decisions and comments; proposed retention 7 years. PK id. Index instance_id. FK instance_id → xp_workflow_instance.id. |
| xp_workflow_history.id / instance_id / from_state / to_state / action / actor_label / comment / at | int / varchar(24) null / varchar(24) / varchar(16) / varchar(120) / text null / timestamptz | Module 4 / workflows | R | instance_id: FK → xp_workflow_instance.id |
| xp_workflow_history.actor_user_id | int null | Module 4 / workflows | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| xp_workflow_document | table | Module 4 / workflows | C | A file attached to a request, with the rule-based reading of it (FR-WORKFLOW-012). .txt, .csv and text-based .pdf (since 2026-12-11; no OCR), 2 MB per file, 5 per request, 20 files or 10 MB per user. `suggested_*` is what the rules read; `confirmed_*` is what an approver accepted or corrected. Until then the reading is shown as "suggested, not verified". The audience is wider than class C: the requester, people who hold a step on the request and HR (`workflow:read:all`). Others get 403 and an `access.denied` event. PK id. Index instance_id; uploaded_by_user_id. FK instance_id → xp_workflow_instance.id. Added by migration `m4_workflow_documents`. |
| xp_workflow_document.id / instance_id / size_bytes | int | Module 4 / workflows | R | instance_id: FK → xp_workflow_instance.id |
| xp_workflow_document.filename / content_type / sha256 | varchar(120) / varchar(40) / varchar(64) | Module 4 / workflows | C | the file name loses any path; audit rows never hold it |
| xp_workflow_document.content | bytea | Module 4 / workflows | C | the file bytes, stored in the database. Downloads are attachments with `nosniff`. No virus scan. Threat T51. |
| xp_workflow_document.suggested_kind / matched_keywords / suggested_fields | varchar(24) / json / json | Module 4 / workflows | C | the rule-based reading: a kind, the keywords that matched, and dates, amounts and reference numbers found. Not verified. |
| xp_workflow_document.review_status / confirmed_kind / confirmed_fields | varchar(16) / varchar(24) null / json null | Module 4 / workflows | C | review_status is suggested, confirmed or corrected; the original suggestion is kept next to the confirmed values |
| xp_workflow_document.uploaded_by_user_id / reviewed_by_user_id / reviewed_at / uploaded_at | int / int null / timestamptz null / timestamptz | Module 4 / workflows | S | who uploaded and who reviewed; not returned as ids; → identity_user.id (logical, no FK) |

### Module 4: copilot

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| xp_policy_document | table | Module 4 / copilot | P | Fictional handbook documents. All versions are kept. PK id. Unique (key, version). Index key; is_current. |
| xp_policy_document.id / key / version / title / category / visibility / summary / body / is_current / published_at | int / varchar(60) / varchar(120) / varchar(24) / varchar(16) / varchar(300) / text / bool / timestamptz | Module 4 / copilot | P / R / C by `visibility` | `all`, `managers` or `hr`; fictional handbook; all versions kept |
| xp_policy_document.published_by_user_id | int null | Module 4 / copilot | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| xp_policy_chunk | table | Module 4 / copilot | P | Searchable text chunks of a policy document. visibility is copied from the document so retrieval filters in one query. PK id. Index document_id; is_current; visibility. FK document_id → xp_policy_document.id. |
| xp_policy_chunk.id / document_id / ordinal / heading / text / visibility / is_current | int / varchar(160) / text / varchar(16) / bool | Module 4 / copilot | P / R / C by `visibility` | fictional handbook; all versions kept; document_id: FK → xp_policy_document.id |
| xp_conversation | table | Module 4 / copilot | R | Copilot conversations. Owner only. Proposed retention 90 days. PK id. Index owner_user_id. |
| xp_conversation.id / owner_user_id / title / created_at / updated_at | int / varchar(120) / timestamptz | Module 4 / copilot | R | owner only; owner_user_id: → identity_user.id (logical, no FK) |
| xp_message | table | Module 4 / copilot | R | Copilot messages. Owner only. Question text is never logged or audited. Proposed retention 90 days. PK id. Index conversation_id. FK conversation_id → xp_conversation.id. |
| xp_message.id / conversation_id / role / intent / provider / citations / refused / fallback / created_at | int / varchar(16) / varchar(24) null / varchar(32) null / json / bool / timestamptz | Module 4 / copilot | R | owner only; conversation_id: FK → xp_conversation.id |
| xp_message.content | text | Module 4 / copilot | R | owner only; question text never logged or audited |
| xp_message.facts_used | json | Module 4 / copilot | P | JSON labels only (e.g. "Annual leave"), never values; copilot/service.py writes it and no code reads it back |
| xp_message.latency_ms | int null | Module 4 / copilot | S | copilot/service.py writes it; no code reads it back |

### Module 4: decision support

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| xp_role_requirement | table | Module 4 / decision support | P | Job requirements only. PK id. Unique key. |
| xp_role_requirement.id / key / title / description / skills / is_active / updated_at | int / varchar(40) / varchar(120) / varchar(300) / json / bool / timestamptz | Module 4 / decision support | P | skills is JSON: skill_key, level, weight; key: unique |
| xp_role_requirement.updated_by_user_id | int null | Module 4 / decision support | S | written for the audit trail; no response model returns it; → identity_user.id (logical, no FK) |
| xp_recommendation | table | Module 4 / decision support | C | A proposal for a human to review. Score, breakdown and review. Scoped to the reporting line and HR. PK id. Index subject_employee_id; status. |
| xp_recommendation.id / kind / subject_employee_id / role_key / score / breakdown / courses / explanation / status / created_by_user_id / created_at / reviewed_by_user_id / reviewed_at / review_note | int / varchar(16) / varchar(40) / float / json / varchar(600) / timestamptz / int null / timestamptz null / varchar(500) null | Module 4 / decision support | C | scoped to reporting line / HR; subject_employee_id: → hr_employee.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK); reviewed_by_user_id: → identity_user.id (logical, no FK) |
| xp_recommendation.role_version_at | timestamptz | Module 4 / decision support | S | written only; never read back |
| xp_staffing_recommendation | table | Module 4 / decision support | C | A recruitment shortlist or a workforce allocation proposal for a human to review (FR-DECISION-007 and FR-DECISION-008). Its subject is a requisition or a team, not one employee. Accepting it records a decision only: no application changes stage and nobody moves team. HR sees all rows. The hiring manager of the requisition sees only the rows of own requisitions (`owner_employee_id`). The proposer cannot review it. PK id. Index kind; owner_employee_id; status. Added by migration `m4_staffing_rec`. |
| xp_staffing_recommendation.id / kind / subject_ref / subject_label / status | int / varchar(16) / varchar(80) / varchar(200) / varchar(16) | Module 4 / decision support | C | kind is recruitment or allocation; subject_ref reads like `requisition:12` or `department:3:skill:sql`; status is proposed, accepted or dismissed |
| xp_staffing_recommendation.details / reasons | json / json | Module 4 / decision support | C | the ranked application ids with their scores and the matched or missing requisition terms (recruitment) or the counts per team and skill (allocation). No candidate name or e-mail, no employee name and no pay is stored. |
| xp_staffing_recommendation.owner_employee_id | int null | Module 4 / decision support | C | the hiring manager of the requisition; → hr_employee.id (logical, no FK) |
| xp_staffing_recommendation.created_by_user_id / created_at / reviewed_by_user_id / reviewed_at / review_note | int / timestamptz / int null / timestamptz null / varchar(500) null | Module 4 / decision support | C | review trail; created_by_user_id and reviewed_by_user_id: → identity_user.id (logical, no FK) |

### Module 4: engagement

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| xp_survey | table | Module 4 / engagement | P | Surveys. PK id. Index status. |
| xp_survey.id / title / description / anonymous / status / audience_department_id / created_by_user_id / created_at / opened_at / closed_at | int / varchar(120) / varchar(500) / bool / varchar(16) / int null / timestamptz / timestamptz null | Module 4 / engagement | P | audience_department_id: → hr_department.id (logical, no FK); created_by_user_id: → identity_user.id (logical, no FK) |
| xp_survey_question | table | Module 4 / engagement | P | Survey questions. kind is scale or text. PK id. Index survey_id. FK survey_id → xp_survey.id. |
| xp_survey_question.id / survey_id / ordinal / kind / prompt | int / varchar(8) / varchar(300) | Module 4 / engagement | P | survey_id: FK → xp_survey.id |
| xp_survey_participation | table | Module 4 / engagement | R | Who took part. One row per survey and user. No timestamp and no link to responses. PK (survey_id, user_id). FK survey_id → xp_survey.id. |
| xp_survey_participation.survey_id / user_id | int | Module 4 / engagement | R | who took part; no timestamp, no link to responses; survey_id: PK part, FK → xp_survey.id; user_id: PK part, → identity_user.id (logical, no FK) |
| xp_survey_response | table | Module 4 / engagement | R (aggregate-only) | One response. UUID id (varchar(36)). It has no key to xp_survey_participation. PK id. Index survey_id. FK survey_id → xp_survey.id. |
| xp_survey_response.id / survey_id / department_id / respondent_user_id / submitted_on | varchar(36) / int / int null / date | Module 4 / engagement | R (aggregate-only) | `respondent_user_id` NULL when anonymous; `submitted_on` date only; reported only for groups ≥ 5; survey_id: FK → xp_survey.id; department_id: → hr_department.id (logical, no FK); respondent_user_id: → identity_user.id (logical, no FK) |
| xp_survey_answer | table | Module 4 / engagement | R (aggregate-only) | One answer. UUID id (varchar(36)). PK id. Index response_id; question_id. FK response_id → xp_survey_response.id; question_id → xp_survey_question.id. |
| xp_survey_answer.id / response_id / question_id / score / text / sentiment_label / sentiment_score | varchar(36) / int / int null / text null / varchar(8) null / float null | Module 4 / engagement | R (aggregate-only) | reported only for groups ≥ 5; sentiment_score is stored but the code reads only sentiment_label; response_id: FK → xp_survey_response.id; question_id: FK → xp_survey_question.id |
| xp_recognition | table | Module 4 / engagement | P | Recognition posts. Visible to all employees by design. PK id. Index created_at; to_employee_id; from_user_id. |
| xp_recognition.id / from_user_id / to_employee_id / value / message / created_at | int / varchar(24) / varchar(500) / timestamptz | Module 4 / engagement | P | visible to all employees by design; from_user_id: → identity_user.id (logical, no FK); to_employee_id: → hr_employee.id (logical, no FK) |

### Cross-module references

A module never joins another module's tables. It stores the other module's id as a plain number and reads the data through a port in `ports.py`. The table below lists every column that points to another module without a foreign key. A script built it from the models by matching column names such as `employee_id`, `department_id`, `position_id`, user ids and `skill_key`. The port text comes from the consumer search described under the table.

| Points to | From | Columns (no FK) | Port or reader |
|---|---|---|---|
| hr_department.id | pa_ | pa_forecast_run.department_id, pa_metric_snapshot.department_id, pa_output_entry.department_id, pa_skill_target.department_id | CoreHRDirectory.departments (core_hr/ports.py), used by the dashboard, planning and skills slices. |
| hr_department.id | ta_ | ta_access_system.owner_department_id, ta_checklist_template.department_id, ta_critical_position.department_id, ta_requisition.department_id, ta_checklist_template_item.owner_department_id, ta_goal.owner_department_id, ta_lifecycle_case.department_id, ta_internal_application.from_department_id | CoreHRDirectory.departments and OrgDirectory (core_hr/ports.py). |
| hr_department.id | xp_ | xp_survey.audience_department_id, xp_survey_response.department_id | CoreHRDirectory.departments (core_hr/ports.py). |
| hr_employee.id | identity_ | identity_user.employee_id | none. Identity stores the id only. Core HR stays the owner of the employee. |
| hr_employee.id | pa_ | pa_risk_review.employee_id, pa_risk_score.employee_id | CoreHRDirectory, EmploymentHistory, AbsenceRecords and PayrollAggregates (attrition, dashboard, planning); CoreHRDirectory (skills). All in core_hr/ports.py. |
| hr_employee.id | ta_ | ta_feedback_note.from_employee_id, ta_feedback_note.to_employee_id, ta_requisition.hiring_manager_employee_id, ta_application.employee_id, ta_competency_assessment.employee_id, ta_employee_skill.employee_id, ta_feedback_request.subject_employee_id, ta_feedback_request.provider_employee_id, ta_feedback_response.subject_employee_id, ta_goal.owner_employee_id, ta_lifecycle_case.employee_id, ta_lifecycle_case.manager_employee_id, ta_potential_nomination.employee_id, ta_potential_nomination.nominated_by_employee_id, ta_review.employee_id, ta_review.reviewer_employee_id, ta_career_target.employee_id, ta_employee_certification.employee_id, ta_enrolment.employee_id, ta_internal_application.employee_id, ta_lifecycle_task.assignee_employee_id, ta_succession_plan.incumbent_employee_id, ta_access_grant.employee_id, ta_interview_feedback.panelist_employee_id, ta_interview_panelist.employee_id, ta_successor.employee_id, ta_internal_move.employee_id | CoreHRDirectory and OrgDirectory (recruiting, performance); CoreHRDirectory (learning); CoreHRDirectory and EmployeeLifecycle (lifecycle); CoreHRDirectory, OrgDirectory and WorkforceFacts (career). All in core_hr/ports.py. `JobMoves` (core_hr/ports.py) writes the move into the employee record. |
| hr_employee.id | xp_ | xp_recognition.to_employee_id, xp_recommendation.subject_employee_id, xp_workflow_instance.requester_employee_id, xp_workflow_task.assignee_employee_id, xp_staffing_recommendation.owner_employee_id | CoreHRDirectory (core_hr/ports.py), used by workflows, copilot, decision and engagement; LeaveLedger for leave bookings. |
| hr_position.id | ta_ | ta_critical_position.position_id, ta_requisition.position_id, ta_lifecycle_case.position_id, ta_succession_plan.position_id | OrgDirectory.positions (core_hr/ports.py), used by recruiting, performance and career. |
| identity_user.id | audit_ | audit_event.actor_user_id | none. The audit log stores the actor id. |
| identity_user.id | hr_ | hr_payroll_run.created_by_user_id, hr_payroll_run.calculated_by_user_id, hr_payroll_run.approved_by_user_id, hr_absence.recorded_by_user_id, hr_bank_change.requested_by_user_id, hr_bank_change.decided_by_user_id, hr_bonus.created_by_user_id, hr_contract.created_by_user_id, hr_deduction.created_by_user_id, hr_document.uploaded_by_user_id, hr_flex_arrangement.decided_by_user_id, hr_job_history.recorded_by_user_id, hr_leave_entry.created_by_user_id, hr_pay_change.recorded_by_user_id, hr_timesheet.decided_by_user_id, hr_profile_change.requested_by_user_id, hr_profile_change.decided_by_user_id | none for the id. Services that show names use AccountDirectory (platform/identity/accounts.py), a platform class and not a port. |
| identity_user.id | ntf_ | ntf_notification.recipient_user_id | none. Notifications deliver to a user id. |
| identity_user.id | pa_ | pa_forecast_run.created_by_user_id, pa_metric_snapshot.created_by_user_id, pa_model_run.trained_by_user_id, pa_scenario.owner_user_id, pa_skill_target.updated_by_user_id, pa_risk_review.reviewer_user_id, pa_output_entry.created_by_user_id, pa_output_entry.updated_by_user_id | none for the id. Services that show names use AccountDirectory (platform/identity/accounts.py), a platform class and not a port. |
| identity_user.id | ta_ | ta_checklist_template.created_by_user_id, ta_critical_position.marked_by_user_id, ta_requisition.created_by_user_id, ta_requisition.approved_by_user_id, ta_review_cycle.created_by_user_id, ta_application.created_by_user_id, ta_competency_assessment.assessor_user_id, ta_feedback_request.requested_by_user_id, ta_goal.created_by_user_id, ta_lifecycle_case.created_by_user_id, ta_lifecycle_case.submitted_by_user_id, ta_lifecycle_case.decided_by_user_id, ta_potential_nomination.nominated_by_user_id, ta_potential_nomination.decided_by_user_id, ta_review.calibrated_by_user_id, ta_application_event.actor_user_id, ta_employee_certification.verified_by_user_id, ta_enrolment.enrolled_by_user_id, ta_enrolment.completed_by_user_id, ta_goal_checkin.by_user_id, ta_hire_decision.decided_by_user_id, ta_interview.created_by_user_id, ta_lifecycle_document.checked_by_user_id, ta_lifecycle_task.done_by_user_id, ta_succession_plan.owner_user_id, ta_internal_move.applied_by_user_id, ta_application_cv.uploaded_by_user_id, ta_lifecycle_file.uploaded_by_user_id | none for the id. Services that show names use AccountDirectory (platform/identity/accounts.py), a platform class and not a port. |
| identity_user.id | xp_ | xp_conversation.owner_user_id, xp_policy_document.published_by_user_id, xp_recognition.from_user_id, xp_recommendation.created_by_user_id, xp_recommendation.reviewed_by_user_id, xp_role_requirement.updated_by_user_id, xp_survey.created_by_user_id, xp_workflow_definition.created_by_user_id, xp_survey_participation.user_id, xp_survey_response.respondent_user_id, xp_workflow_instance.requester_user_id, xp_workflow_history.actor_user_id, xp_workflow_task.decided_by_user_id, xp_staffing_recommendation.created_by_user_id, xp_staffing_recommendation.reviewed_by_user_id, xp_workflow_document.uploaded_by_user_id, xp_workflow_document.reviewed_by_user_id | none for the id. Services that show names use AccountDirectory (platform/identity/accounts.py), a platform class and not a port. |
| ta_skill.key | pa_ | pa_skill_target.skill_key | SkillsDirectory.skills (talent/ports.py), used by the People Analytics skills slice. |

Three more cases are not cross-module columns:

- Same-module logical references without a foreign key: `hr_department.head_employee_id` → `hr_employee.id`, `hr_payslip.department_id` → `hr_department.id`, `hr_job_history.position_id` → `hr_position.id`, `ta_lifecycle_case.application_id` → `ta_application.id` and `audit_chain_head.last_event_id` → `audit_event.id`.
- `xp_role_requirement.skills` holds `ta_skill` keys inside JSON. `audit_event.target` holds text such as `employee:12:pay`. Neither is a column reference.
- Write ports: `LeaveLedger.book` lets Module 4 change `hr_leave_balance`, add `hr_leave_entry` rows and add `hr_absence` rows (core_hr/ports.py). `EmployeeLifecycle.hire` and `terminate` let the Talent lifecycle slice create and end employees in Core HR. `JobMoves.apply` lets the Talent career slice write an internal move (title, department, manager, position) into the employee record and the job history. `AccountAdmin` (the protocol and its adapter `SqlAccountAdmin` are in `platform/identity/accounts.py`; the platform owns it and the business modules consume it) lets Module 1 and Module 2 change the sign-in account: close it and revoke its sessions when a job ends, move the sign-in e-mail and display name after an approved profile change (`hr_profile_change`), and, for a joiner, create the sign-in without a password and issue a one-time activation link (`sign_in_state`, `invite`, `issue_activation`); it writes `identity_user`, `identity_session` and `identity_activation`, which only the identity package owns. `LeaveRequests` (declared in `core_hr/ports.py`) is the opposite case: Module 1 owns the contract, and Module 4 implements it with the workflow engine (`WorkflowLeaveRequests` in `experience/workflows/adapters.py`, wired in `container.py`), so Module 1 starts, lists, cancels and decides leave requests without importing Module 4 and the `xp_workflow_*` tables stay with their owner.

Two ports of 2026-12-11 need a word. `BenefitsDirectory` (declared in `core_hr/ports.py`, adapter `SqlBenefitsDirectory` in `core_hr/payroll/adapters.py`, wired in `container.py`) lets the Copilot read the signed-in person's active benefit plans (`hr_benefit_enrollment` and `hr_benefit_plan` rows) without importing Core HR; it is used once, in `experience/copilot/service.py`, and gets the employee id of the session only. `AccessProvisioner` (`talent/lifecycle/ports.py`, adapters in `talent/lifecycle/adapters.py`) is a port inside Module 2 and is not a field of the `Ports` class: the lifecycle service and the worker build it from the settings with `build_access_provisioner`, and it reads or writes no other module's table.

How the port column was found: a search for `ports.<name>(` in `backend/app/modules`, excluding seed files and adapters. Ports declared in `ports.py` but not found by that search: `TimeFacts`, `PayrollTotals`, `QualificationDirectory`, `RecruitingFacts` and `CareerFacts`. A new search on 2026-12-10 found the three ports added since then (`JobMoves`, `RecruitmentShortlist`, `StaffingSignals`) each used once outside the adapters, and the same five without a consumer. The two ports added on 2026-12-11 (`LeaveRequests`, `AccountAdmin`; the latter also gained `sign_in_state`, `invite` and `issue_activation` the same day) are used through `ports.leave_requests(...)` (Module 1 attendance routes) and `ports.account_admin(...)` (Module 1 ESS and HRIS routes, Module 2 lifecycle routes and the identity routes). The container (`backend/app/container.py`) still wires them.

**Migration strategy.** Alembic keeps one history with a single head. Every schema change is a reviewed revision. CI runs `alembic upgrade head` and `alembic check` on PostgreSQL to find drift between models and migrations. Breaking changes in production use expand-then-contract: add the column, backfill it, switch reads, then drop the old one.

Revision chain, read from `backend/migrations/versions` on 2026-12-11: 28 revisions. Each file names the one before it in `down_revision`. `merge_wave3_heads` is the single head (`tests/architecture` has a test that there is one head). Revisions 1 to 15 were read on 2026-11-28. Revisions 16 to 19 were written in parallel on 2026-12-10, each after `m2_career`, and revision 20 merges the four branches. Revisions 21 and 22 were written in parallel on 2026-12-11, each after `merge_wave_heads`, and revision 23 merges the two (`test_alembic_has_a_single_head` guards the single head).

| Order | Revision | Adds |
|---|---|---|
| 1 | `3b744c37e922` | `audit_event`, `audit_chain_head`, `identity_user`, `identity_session`, `hr_department`, `hr_employee`, `hr_compensation`, `hr_leave_balance` |
| 2 | `33c65419bdd8` | all `xp_` tables, `ntf_outbox_event`, `ntf_notification`, `ta_skill`, `ta_course`, `ta_employee_skill` |
| 3 | `e0cb7010ca5e` | `xp_workflow_instance.request_hash` |
| 4 | `m1_core_columns` | `hr_department.parent_id`; `hr_employee` columns `status`, `termination_date`, `termination_reason`, `position_id`, `emergency_contact_name`, `emergency_contact_phone` |
| 5 | `dc5861ba95a3` | `ta_career_path`, `ta_career_step`, `ta_career_step_skill`, `ta_career_target`; `ta_course` columns `active`, `provider`, `delivery`, `capacity`; `ta_employee_skill` columns `source`, `assessed_at`; `ta_skill.keywords` |
| 6 | `70155be19711` | the 7 `pa_` tables |
| 7 | `m1_org` | `hr_position`; the foreign key `hr_employee.position_id` |
| 8 | `m1_payroll` | the 10 payroll tables |
| 9 | `m1_time` | the 5 time and attendance tables |
| 10 | `m1_hris` | `hr_contract`, `hr_job_history`, `hr_qualification`, `hr_document` |
| 11 | `m2_learning` | 7 learning tables |
| 12 | `m2_recruiting` | 11 recruiting tables |
| 13 | `m2_performance` | 7 performance tables |
| 14 | `m2_lifecycle` | 7 lifecycle tables |
| 15 | `m2_career` | `ta_critical_position`, `ta_potential_nomination`, `ta_succession_plan`, `ta_successor`, `ta_internal_application`, `ta_internal_notice` |
| 16 | `ess_profile_change` | `hr_profile_change` |
| 17 | `m2_erasure_moves` | `ta_candidate.erased_at`, `ta_internal_move` |
| 18 | `m4_staffing_rec` | `xp_staffing_recommendation` |
| 19 | `m4_workflow_documents` | `xp_workflow_document` |
| 20 | `merge_wave_heads` | nothing: it only merges the four heads above |
| 21 | `m3_forecast_idem` | `pa_forecast_run.content_hash`, `idempotency_key`, `request_hash`; unique constraints `uq_pa_forecast_run_content` and `uq_pa_forecast_run_idem` |
| 22 | `payroll_overtime_paid_week` | `hr_overtime_paid_week` |
| 23 | `merge_wave2_heads` | nothing: it only merges the two heads above |
| 24 | `identity_activation` | `identity_activation` |
| 25 | `lifecycle_access_files` | `ta_lifecycle_file`, `ta_access_request` |
| 26 | `ta_application_cv` | `ta_application_cv` |
| 27 | `pa_output_entry` | `pa_output_entry` |
| 28 | `merge_wave3_heads` | nothing: it only merges the three heads above (25, 26 and 27) |

The order above is the order of the `down_revision` links, except that revisions 16 to 19 are parallel branches that revision 20 joins, and revisions 21 and 22 are parallel branches that revision 23 joins. Revision 24 follows revision 23. Revisions 25, 26 and 27 were written in parallel after revision 24, and revision 28 merges them. Revisions 7 to 10 (Module 1) sit between the Module 3 revision and the Module 2 revisions.

Check on 2026-11-28 on a SQLite file: `alembic upgrade head` ran, `alembic check` found no difference, and all 99 tables had the same column names as the models. This was not run on PostgreSQL. That check was not repeated for the six tables of 2026-12-10 and 2026-12-11 or for the new `pa_forecast_run` columns in this documentation pass; their columns above come from the models and the migration files.

**Synthetic data.** Every row in every table is fictional. `backend/app/seed.py` builds the fictional company "Corvane Industries" with the `.example` domain. It creates departments, employees, compensation, leave balances, the demo accounts, the policy handbook and the Module 4 reference data. It then calls one entry point per module: `seed_core_hr` for the `hr_` rows, `seed_experience` for Module 4, `seed_talent` for the `ta_` rows and `seed_analytics` for the `pa_` rows. The demo survey responses come from `seed_demo_activity`, which runs unless `--no-demo-activity` is given.

The base generator uses the fixed random seed 411. Each module slice has its own generator with a fixed seed, so slices do not shift each other's values. Module 1 uses 4121 to 4124. Module 2 uses 4131 to 4135. Module 3 uses 4141 to 4144. Attrition training uses the seed 411 inside `ml.py`.

Command: `uv run python -m app.seed [--employees 240] [--reset] [--history] [--no-demo-activity]`.

- `--history` sets `PEOPLEOS_SEED_HISTORY=1`. The HRIS seed then simulates 24 months of leavers and replacements, ending on 2026-11-24.
- Module 3 needs that history. The attrition model trains only when at least 50 leavers exist.
- `--reset` first deletes all `hr_`, `ta_`, `pa_`, `xp_` and `ntf_` rows, the accounts, the sessions and the audit rows.
- A seeded database is left alone unless `--reset` is given.
- The seed command refuses to run when `PEOPLEOS_ENVIRONMENT=production`.

Check run on 2026-11-28, on SQLite with 240 employees, not on PostgreSQL. Without `--history` the seed created no `pa_model_run` and no `pa_risk_score` rows. With `--history` it created 1 `pa_model_run` row and 238 `pa_risk_score` rows, and the employee count rose to 300. In both runs these tables stayed empty: `hr_document`, `identity_session`, `ntf_notification`, `pa_risk_review`, `ta_certification_reminder`, `xp_conversation`, `xp_message`, `xp_recommendation` and `xp_survey_participation`.
