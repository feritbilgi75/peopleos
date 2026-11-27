# Data Dictionary, Ownership and Privacy Classification

Privacy classes: **P** is public-internal (any employee). **R** is restricted personal (self, line managers, HR). **C** is confidential (self and HR, audited). **S** is secret (never returned by any API).

| Table.column | Type | Owner | Class | Notes / retention |
|---|---|---|---|---|
| identity_user.id | int PK | Identity | P | |
| identity_user.email | varchar(254) unique | Identity | P | lower-cased |
| identity_user.display_name | varchar(120) | Identity | P | |
| identity_user.password_hash | varchar(255) | Identity | S | scrypt string; never serialised |
| identity_user.role | varchar(32) | Identity | P | one of six roles |
| identity_user.employee_id | int unique, logical → hr_employee | Identity | P | no FK (ADR-004) |
| identity_user.failed_attempts / locked_until | int / timestamptz | Identity | S | lockout state |
| identity_session.token_hash | char(64) unique | Identity | S | SHA-256 of cookie token |
| identity_session.created_at/last_seen_at/expires_at/revoked_at | timestamptz | Identity | S | proposed retention: purge 30 days after expiry |
| identity_session.client_ip | varchar(45) | Identity | R | |
| audit_event.* | | Audit | R | append-only; proposed retention 7 years (configurable per jurisdiction); details never contain values of C/S fields |
| audit_event.prev_hash / hash | char(64) | Audit | P | chain integrity |
| audit_chain_head | | Audit | P | single row |
| hr_department.code/name/head_employee_id | | Core HR | P | synthetic |
| hr_employee.first_name/last_name/work_email/job_title/department_id/manager_id/location | | Core HR | P | synthetic |
| hr_employee.employee_number/hire_date/employment_type | | Core HR | R | synthetic |
| hr_employee.birth_date/phone/home_city | | Core HR | R | synthetic |
| hr_compensation.* | numeric etc. | Core HR | C | synthetic; reads by non-self audited |
| hr_leave_balance.* | numeric | Core HR | R | synthetic |
| ntf_outbox_event.* | JSON payload | Notifications | R | recipients + title/body; proposed retention: delete 30 days after publication |
| ntf_notification.* | | Notifications | R | owner-only; `(event_id, recipient_user_id)` unique |
| xp_workflow_definition / xp_workflow_step | JSON fields | Module 4 | P | versioned; old versions kept while instances reference them |
| xp_workflow_instance.payload | JSON | Module 4 | R | form answers (e.g. leave dates, notes); visible to requester, assignees, manager chain, HR |
| xp_workflow_instance.idempotency_key | varchar(64) | Module 4 | S | unique per requester |
| xp_workflow_instance.request_hash | varchar(64), nullable | Module 4 | R | SHA-256 of the definition key and the submitted payload. Set only when an idempotency key is sent. A reused key with a different hash gets 422 `idempotency_key_reused`. Rows from before migration `e0cb7010ca5e` have NULL and keep the old behaviour. |
| xp_workflow_task / xp_workflow_history | | Module 4 | R | audit trail of decisions and comments; proposed retention 7 years |
| xp_policy_document / xp_policy_chunk | text | Module 4 | P / R / C by `visibility` (`all`, `managers`, `hr`) | fictional handbook; all versions kept |
| xp_conversation / xp_message.content | text | Module 4 | R | owner only; question text never logged or audited; proposed retention 90 days |
| xp_message.facts_used | JSON | Module 4 | P | labels only (e.g. "Annual leave"), never values |
| xp_role_requirement | JSON | Module 4 | P | job requirements only |
| xp_recommendation.* | | Module 4 | C | score, breakdown, review; scoped to reporting line / HR |
| xp_survey / xp_survey_question | | Module 4 | P | |
| xp_survey_participation | PK (survey_id, user_id) | Module 4 | R | who took part; no timestamp, no link to responses |
| xp_survey_response / xp_survey_answer | UUID PK | Module 4 | R (aggregate-only) | `respondent_user_id` NULL when anonymous; `submitted_on` date only; reported only for groups ≥ 5 |
| xp_recognition.* | | Module 4 | P | visible to all employees by design |
| ta_skill / ta_course / ta_employee_skill | | Talent (synthetic) | R (levels) | fictional skills fixture for decision support |
| pa_skill_target | PK (department_id, skill_key) | Module 3 (planned) | P | HR's target level and share per department; replaces the planned `pa_skill_supply`, which is computed live from the skills port |

**Migration strategy.** Alembic keeps one linear history. Every schema change is a reviewed revision. CI runs `alembic upgrade head` and `alembic check` on PostgreSQL to find drift between models and migrations. Breaking changes in production use expand-then-contract: add the column, backfill it, switch reads, then drop the old one.

**Synthetic data.** `backend/app/seed.py` generates all `hr_*` and `ta_*` rows, the policy handbook, the demo survey responses and the demo accounts. It uses a fixed random seed (411), the fictional company "Corvane Industries" and the `.example` domain. The seed refuses to run when `PEOPLEOS_ENVIRONMENT=production`.
