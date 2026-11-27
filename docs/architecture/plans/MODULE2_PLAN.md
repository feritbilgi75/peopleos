# Module 2 implementation plan — Talent Acquisition & Development

Status: draft plan, 28 Nov 2026. Deadline: 11 Dec 2026 (14 days).
Source: PDF §2.2.1–2.2.5. The instructor asked on 27 Nov 2026 for all four modules.
This file is a plan. No code exists yet for anything marked "new".

## 1. Current state

### 1.1 What exists

`backend/app/modules/talent` is a synthetic fixture. It has four files.

| File | Content |
|---|---|
| `__init__.py` | Docstring: "SYNTHETIC skills fixture only". |
| `models.py` | Three tables: `ta_skill` (key, name, category), `ta_employee_skill` (employee_id, skill_key, level 1–5), `ta_course` (key, title, skill_key, target_level, hours). |
| `ports.py` | `SkillDTO`, `CourseDTO` and the `SkillsDirectory` Protocol. |
| `adapters.py` | `SqlSkillsDirectory`, a read-only SQL adapter over the three tables. |

The table prefix is `ta_`. `MODULE_CATALOGUE.md` already plans `ta_requisition`, `ta_candidate`, `ta_goal`, `ta_review` and `ta_succession_plan`. This plan keeps `ta_`.

There is no `api.py`, `service.py`, `policy.py` or `repository.py`. No route serves Module 2 data directly.

### 1.2 How Module 4 uses it

The `SkillsDirectory` port has four methods:

```python
def skills(self) -> list[SkillDTO]: ...
def profile(self, employee_id: int) -> dict[str, int]: ...
def profiles(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]: ...
def courses(self) -> list[CourseDTO]: ...
```

- `app/container.py` wires `Ports.skills = SqlSkillsDirectory`.
- `experience/deps.py` passes `c.ports.skills(db)` into the decision service.
- `experience/decision/service.py` calls `skills()`, `profile()`, `profiles()` and `courses()`.
- `experience/decision/scoring.py` imports `CourseDTO` for course suggestions.
- `app/seed.py` fills the three tables from `experience/reference_data.py` (`SKILLS`, `COURSES`, `DEPARTMENT_SKILLS`).
- Levels are random per department. No user can change them today.

### 1.3 Constraints that already apply

- The architecture tests list `app.modules.talent.ports` as a pure domain file.
- The dependency matrix allows `talent → core` only. `experience → talent (ports)` exists.
- So `talent` must never import `experience`. That would create a cycle.
- `talent:recommend` and `talent:configure` already exist. They belong to Module 4 decision support.
- The frontend route `/talent` already exists. It is the Module 4 decision page.
- The API prefix `/api/v1/decision` belongs to Module 4. `/api/v1/talent` is free.
- The Module 4 workflow seed has an `onboarding` request type (category `onboarding`). It is a single approval plus one fulfilment task.
- Roles are fixed: employee, manager, hr_specialist, hr_admin, system_admin, auditor.
- The test suite has 166 test functions, 390 cases with parameters. All must stay green.

## 2. Migration strategy: fixture to real module

### 2.1 Rules

1. The `SkillsDirectory` Protocol, `SkillDTO` and `CourseDTO` do not change. Not one field.
2. The three fixture tables keep their names and columns. New columns are additive and have defaults.
3. `app/modules/talent/adapters.py` keeps `SqlSkillsDirectory` at the same import path.
4. Every work package runs the full suite before merge. The 390 cases must pass unchanged.
5. No existing test is edited to make it pass. A failing old test means the change is wrong.

### 2.2 What changes in the skills data

Today only the seed writes `ta_employee_skill`. After Module 2 it holds each person's current level.
Learning & development (2.2.4) writes it. Every write also adds a row to a new history table, `ta_competency_assessment`.

- `ta_employee_skill` gains `assessed_at` (nullable) and `source` (default `seed`).
- `source` values: `seed`, `manager`, `course`, `certification` (rules in 3.4).
- `SqlSkillsDirectory.profile()` keeps reading `ta_employee_skill`. Module 4 sees new levels at once.
- `ta_course` gains `active` (default true), `provider`, `delivery` and `capacity` (nullable).
- `SqlSkillsDirectory.courses()` adds `WHERE active`. Seeded courses are active, so Module 4 output is the same.

### 2.3 Package layout

Module 2 grows into sub-packages, like `experience`. Each sub-package has the same layers.

```
app/modules/talent/
  __init__.py          docstring updated: real module, no longer synthetic
  ports.py             existing SkillsDirectory + new provided ports (section 8)
  requires.py          ports Module 2 needs from Module 1 (section 2.5)
  adapters.py          SqlSkillsDirectory (unchanged path) + new provided adapters
  models.py            existing three tables (unchanged path)
  support.py           deny/record helpers, same shape as experience/support.py
  api.py               includes the five sub-routers under /talent
  deps.py              builds services from the container
  recruiting/          2.2.1  api, service, policy, screening + pipeline (pure), models, repository
  lifecycle/           2.2.2  api, service, policy, checklist (pure), models, repository
  performance/         2.2.3  api, service, policy, goals (pure), models, repository
  learning/            2.2.4  api, service, policy, levels + recommend (pure), models, repository
  career/              2.2.5  api, service, policy, potential (pure), models, repository
```

Pure files (`screening.py`, `pipeline.py`, `checklist.py`, `goals.py`, `levels.py`, `recommend.py`, `potential.py`, every `policy.py`, `requires.py`) join `DOMAIN_FILES` in `tests/architecture/test_module_boundaries.py`.

### 2.4 Dependency direction

New allowed edges: `talent → audit`, `talent → identity`, `talent → notifications`, `talent → core_hr (ports)`.
All point down the matrix order, so it stays lower-triangular. `MODULE_VIEWS.md` gets the new row.

`talent → experience` stays forbidden. Onboarding uses Module 4's workflow engine through dependency inversion:

- `talent/ports.py` defines `ApprovalGateway` (see 3.2).
- `experience/workflows/` gets a small adapter that implements it. `experience` already depends on `talent`, so this is legal.
- `app/container.py` wires the adapter into `Ports`.

### 2.5 Dependency on Module 1

Module 1 is planned in parallel. Module 2 does not wait for it. It needs these ports, defined in `talent/requires.py` as Protocols:

```python
class WorkforceDirectory(Protocol):
    def get(self, employee_id: int) -> EmployeeBrief | None: ...
    def many(self, employee_ids: Iterable[int]) -> dict[int, EmployeeBrief]: ...
    def reports_of(self, manager_employee_id: int) -> frozenset[int]: ...
    def department_members(self, department_id: int) -> list[int]: ...

class PositionDirectory(Protocol):
    def get(self, position_id: int) -> PositionBrief | None: ...
    def list(self, *, critical_only: bool = False) -> list[PositionBrief]: ...
    def open_headcount(self, position_id: int) -> int: ...

class EmploymentRegistry(Protocol):
    """Write port. Called when a hire decision is final."""
    def hire(self, request: HireRequest) -> int: ...          # returns employee_id
    def record_exit(self, employee_id: int, exit_date: date, reason_code: str) -> None: ...
```

`EmployeeBrief` holds id, display name, job title, department id, manager id and hire date. It has no birth date, phone or home city.
`PositionBrief` holds id, title, department id, grade, is_critical and incumbent employee id.

Until Module 1 ships these, adapters in `talent/adapters.py` implement `WorkforceDirectory` over the existing `CoreHRDirectory`.
`PositionDirectory` and `EmploymentRegistry` need Module 1 tables. If they are late, Module 2 uses a stand-in:

- Positions: `ta_position_ref` (id, title, department_id, is_critical). The data dictionary marks it as a stand-in.
- Hire: the decision is stored and `candidate.hired` is published. Employee creation waits for Module 1.

The chief must confirm the final port names with the Module 1 plan before WP-2a starts.

### 2.6 Seed

- `app/seed.py` keeps seeding skills and courses. The rows get `source='seed'`.
- New demo data per slice: two open requisitions, eight candidates, one onboarding and one offboarding case, one review cycle with goals, three certifications near expiry, one career path, one critical position with two successors.
- All names are fictional and use the `corvane.example` domain. No real personal data.
- `seed._reset()` already deletes rows from every table starting with `ta_`. New tables share the prefix, so reset keeps working.

### 2.7 Wording

`MODULE_CATALOGUE.md`, `MODULE_VIEWS.md`, `DATA_DICTIONARY.md` and the catalogue API still say "synthetic" for Module 2.
Each work package updates the rows it makes real. Nothing is called implemented before its tests pass.

## 3. Vertical slices

Shared rules for all five slices:

- Every route uses `require(Permission.X)` and a resource check in the slice's `policy.py`.
- A failed resource check writes `access.denied` with a reason, commits it, then returns 403. Use the `committing_denials` pattern.
- Out-of-scope reads of a single record return 404 when existence itself is private (candidates, reviews, feedback).
- Every write route uses `csrf_protect`. Create routes accept an `Idempotency-Key` header, like Module 4 workflows.
- Audit events use the `support.record()` shape: event name, target `kind:id`, small details. No CV text, feedback text or ratings go into audit details.
- Notifications go through `EventPublisher.publish()` in the same transaction (outbox).
- Text limits are enforced in Pydantic and again in the service. Errors return 422 with a field name.
- Tests run on SQLite by default and on PostgreSQL when `PEOPLEOS_TEST_DATABASE_URL` is set.

### 3.1 Slice 2.2.1 — Recruitment & applicant tracking (WP-2a)

**User stories**

- As a hiring manager, I raise a requisition for a position, with required skills and keywords.
- As HR, I approve or reject the requisition. I cannot approve one I raised.
- As HR, I add a candidate profile and attach a CV as plain text to an application.
- As HR or the hiring manager, I see a screening score with the exact terms that produced it.
- As HR, I move applications through pipeline stages and schedule interviews with a panel.
- As a panel member, I submit structured feedback for my own interview only.
- As the hiring manager, I record the hire or reject decision with a reason.

**Tables** (prefix `ta_`, no foreign keys to other modules)

| Table | Key columns | Notes |
|---|---|---|
| `ta_requisition` | id, title, department_id, position_id, hiring_manager_employee_id, headcount, status, created_by_user_id, approved_by_user_id, opened_at, closed_at | status: draft, pending, open, on_hold, closed, cancelled |
| `ta_requisition_skill` | requisition_id (FK), skill_key (FK `ta_skill`), min_level, weight, required | 1–12 rows per requisition, as in Module 4 role profiles |
| `ta_requisition_keyword` | requisition_id (FK), term, weight | extra free terms, 0–20 rows |
| `ta_candidate` | id, display_name, email, source, created_at, retain_until | separate identity realm; not a user account |
| `ta_application` | id, candidate_id (FK), requisition_id (FK), stage, cv_text, applied_at, updated_at | unique (candidate_id, requisition_id); cv_text ≤ 20 000 chars |
| `ta_application_event` | id, application_id (FK), from_stage, to_stage, actor_user_id, reason, at | append-only stage history |
| `ta_screening_result` | id, application_id (FK), score, explanation JSON, rules_version, computed_at | recomputed on demand; history kept |
| `ta_interview` | id, application_id (FK), kind, scheduled_at, duration_min, status | kind: screening_call, technical, panel, culture |
| `ta_interview_panelist` | interview_id (FK), employee_id | logical reference to an employee |
| `ta_interview_feedback` | id, interview_id (FK), panelist_employee_id, ratings JSON, recommendation, notes, submitted_at | unique (interview_id, panelist_employee_id) |
| `ta_hire_decision` | id, application_id (FK, unique), outcome, reason, decided_by_user_id, decided_at | outcome: hire, reject |

`ta_skill` gets a new nullable column, `keywords` (JSON list of synonyms). The seed fills it for the 20 seeded skills.

**Pipeline state machine** (`recruiting/pipeline.py`, pure)

`applied → screening → interview → offer → hired`. Any open stage can go to `rejected` or `withdrawn`.
`hired`, `rejected` and `withdrawn` are terminal. Backward moves are refused with 409 `invalid_transition`.
`offer → hired` happens only through the hire decision route. A requisition must be `open` to accept moves.
When hires reach `headcount`, the requisition closes and remaining open applications stay where they are.

**CV screening** (`recruiting/screening.py`, pure)

- Input: CV text, requisition skills with weights, skill keyword lists, extra keywords. Nothing else.
- The function never sees the candidate's name, email or source. This is enforced by its signature.
- Matching: case-insensitive whole-word match on the skill name and each synonym.
- Score: matched weight divided by total weight, times 100, rounded to one decimal.
- A required skill with no match sets `missing_required`. It lowers nothing automatically and rejects nothing.
- Explanation: for each term, matched or not, weight and up to two short snippets (±40 chars).
- `rules_version` is stored so old scores stay explainable after rule changes.
- The score never moves a stage. A human moves stages. The UI says "screening aid, not a decision".

**API** (prefix `/api/v1/talent/recruiting`)

| Method | Path | Permission | Resource rule |
|---|---|---|---|
| GET | `/requisitions` | `recruit:read` | HR: all. Manager: where hiring manager is self or a report. |
| POST | `/requisitions` | `recruit:requisition:create` | manager: hiring manager must be self or a report |
| GET | `/requisitions/{id}` | `recruit:read` | same as list; else 404 |
| PATCH | `/requisitions/{id}` | `recruit:requisition:create` | creator, only in draft |
| POST | `/requisitions/{id}/submit` | `recruit:requisition:create` | creator |
| POST | `/requisitions/{id}/approve` · `/reject` | `recruit:manage` | not the creator (`self_approval` denial) |
| POST | `/requisitions/{id}/status` | `recruit:manage` | open ↔ on_hold, close, cancel |
| GET | `/candidates` | `recruit:manage` | HR only |
| POST | `/candidates` | `recruit:manage` | email unique per candidate (409 on duplicate) |
| GET | `/candidates/{id}` | `recruit:read` | HR; hiring manager of any linked requisition |
| POST | `/applications` | `recruit:manage` | requisition open |
| GET | `/applications/{id}` | `recruit:read` | HR; hiring manager of the requisition; else 404 |
| POST | `/applications/{id}/screen` | `recruit:read` | HR or hiring manager |
| POST | `/applications/{id}/stage` | `recruit:manage` | valid transition |
| POST | `/applications/{id}/interviews` | `recruit:manage` | 1–5 panelists, all active employees; stage must be `interview` |
| GET | `/interviews/mine` | `recruit:interview` | own panels only; includes the CV and requisition skills, not other feedback or the screening score |
| POST | `/interviews/{id}/feedback` | `recruit:interview` | caller is on the panel, interview not cancelled, once only |
| GET | `/applications/{id}/feedback` | `recruit:read` | HR and hiring manager; panelists see only their own |
| POST | `/applications/{id}/decision` | `recruit:decide` | hiring manager of the requisition, or HR admin; stage must be `offer` |
| GET | `/requisitions/{id}/pipeline` | `recruit:read` | counts per stage and list |

**Roles and resource policy**

| Role | Can do |
|---|---|
| employee | Feedback on interviews where they are a panelist. |
| manager | Raise requisitions for own team, see own pipelines, screen, decide hires for own requisitions, panel feedback. |
| hr_specialist | Everything except the final decision. Cannot approve own requisition. |
| hr_admin | Everything, including the final decision. Cannot approve own requisition. |
| system_admin, auditor | Nothing. |

Feedback is blind until submitted: a panelist cannot read other panelists' feedback on the same interview before submitting their own.

**Audit events**

`requisition.created`, `requisition.submitted`, `requisition.approved`, `requisition.rejected`, `requisition.status_changed`, `candidate.created`, `application.created`, `application.stage_changed`, `screening.scored`, `interview.scheduled`, `interview.feedback_submitted`, `hire.decided`, `access.denied`.

**Events and notifications**

- `requisition.approval_requested` → HR group. `interview.scheduled` → each panelist.
- `candidate.hired` (outbox) carries application id, requisition id, start date, position id. The lifecycle slice listens (3.2).

**Screens**

- `/recruiting` — requisition list with status pills and stage counts.
- `/recruiting/requisitions/new` and `/recruiting/requisitions/:id` — form and detail with pipeline board.
- `/recruiting/applications/:id` — candidate, CV, screening explanation, interviews, feedback, decision.
- `/recruiting/interviews` — my interviews and feedback form.

**Validation and failure cases**

- Requisition: headcount 1–50, 1–12 skills, weights 1–5, levels 1–5, unknown skill key → 422.
- Candidate email must be valid; duplicate → 409 `candidate_exists`.
- Duplicate application for the same requisition → 409 `already_applied`.
- Stage move from a terminal stage → 409 `invalid_transition`.
- Decision outside `offer` → 409. Second decision → 409 `already_decided`.
- Feedback twice → 409. Feedback by a non-panelist → 403 + `access.denied` (`not_panelist`).
- Approving own requisition → 403 + `access.denied` (`self_approval`).
- Empty CV → screening returns score 0 with "no text to screen". It does not fail.

**Acceptance criteria**

1. A manager raises a requisition, HR approves it, and it shows as open.
2. HR adds a candidate and an application. The screening score and its term list appear.
3. The same CV and rules always give the same score and explanation.
4. Changing the candidate's name does not change the score.
5. Stages follow the state machine. Illegal moves return 409.
6. Only panelists submit feedback, once each.
7. A hire decision moves the application to `hired` and emits `candidate.hired` once.
8. Every denial is in the audit log.

**Tests**

- Unit (`tests/unit/test_talent_screening.py`): `test_score_is_weighted_share_of_matched_terms`, `test_synonym_counts_as_match`, `test_whole_word_match_only`, `test_missing_required_skill_is_flagged_not_rejected`, `test_explanation_lists_every_term_with_snippet`, `test_empty_cv_scores_zero`, `test_screening_signature_has_no_identity_fields`, `test_score_is_deterministic`.
- Unit (`tests/unit/test_talent_pipeline.py`): `test_forward_transitions_allowed`, `test_backward_transition_refused`, `test_terminal_stages_are_final`, `test_offer_to_hired_only_via_decision`.
- Integration (`tests/talent/test_recruiting_api.py`): `test_manager_raises_requisition_for_own_team`, `test_manager_cannot_raise_for_other_department`, `test_creator_cannot_approve_own_requisition`, `test_hr_approves_and_requisition_opens`, `test_duplicate_candidate_email_is_409`, `test_duplicate_application_is_409`, `test_screen_returns_explained_score`, `test_name_change_does_not_change_score`, `test_stage_move_writes_history_and_audit`, `test_invalid_stage_move_is_409`, `test_only_panelist_can_submit_feedback`, `test_feedback_once_per_panelist`, `test_panelist_cannot_read_others_feedback_before_submitting`, `test_hire_decision_requires_offer_stage`, `test_hire_decision_emits_candidate_hired_once`, `test_requisition_closes_when_headcount_filled`, `test_employee_cannot_list_requisitions`, `test_out_of_scope_application_is_404_and_audited`.
- Frontend (`frontend/src/features/recruiting/recruiting.test.tsx`): requisition list renders status text, screening explanation renders matched and missing terms, decision button hidden without `recruit:decide` (server test still covers the rule).
- E2E (`frontend/e2e/recruiting.spec.ts`): manager raises, HR approves, HR screens and moves a candidate to offer, manager hires.

### 3.2 Slice 2.2.2 — Onboarding & offboarding (WP-2b)

**User stories**

- As HR, I keep checklist templates for onboarding and offboarding, per department if needed.
- When a hire is decided, an onboarding case starts in draft for the new starter.
- As HR, I start an offboarding case for a leaver with a last working day.
- As HR, I send the case for approval. Module 4's workflow engine runs the approval.
- After approval, tasks appear for HR, the manager, other departments and the person.
- As any assignee, I see my tasks and mark them done or blocked, with a note.
- As HR, I track required documents: missing, received, verified or waived.
- As the IT owner, I get "grant access" tasks for joiners and "revoke access" tasks for leavers.
- An offboarding case cannot close while any access grant is still active.

**Integration with Module 4 (recommended option)**

Module 2 owns checklists, tasks, documents and access grants. Module 4 owns only the approval.
This follows the existing `LeaveLedger` pattern: Module 4 calls a write port of the owning module.

1. `talent/ports.py` defines `ApprovalGateway.request(case_kind, case_id, requester, title, payload) -> int`.
   An adapter in `experience/workflows/` implements it by calling `WorkflowService.submit()` for the `onboarding` or new `offboarding` definition.
   It stores the case reference in the instance payload.
2. `talent/ports.py` also defines `LifecycleActivation.activate(case_kind, case_id)`.
   `experience/workflows/service.py` calls it on final approval, in the same transaction, like `LeaveLedger.book()`.
   On rejection it calls `LifecycleActivation.reject(case_kind, case_id, reason)`.
3. `reference_data.py` gets one new definition, `offboarding`, with one HR approval step.
   The existing `onboarding` definition is reused. Its current form fields stay valid for manual requests.

Fallback if the chief rejects this coupling: Module 2 runs its own single HR approval step. The rest of the slice is the same.
This is a design decision. See risk R2.

**Tables**

| Table | Key columns | Notes |
|---|---|---|
| `ta_checklist_template` | id, kind, name, department_id (nullable), active, version | kind: onboarding, offboarding |
| `ta_checklist_template_item` | id, template_id (FK), title, category, owner_kind, owner_department_id, offset_days, system_key, document_type | category: task, document, access_grant, access_revoke |
| `ta_access_system` | key, name, owner_department_id | demo systems: email, vpn, hris, code repo, finance tool |
| `ta_lifecycle_case` | id, kind, employee_id (nullable until hired), candidate_ref, application_id, start_or_exit_date, status, template_id, template_version, workflow_instance_id, created_by_user_id, created_at, closed_at | status: draft, pending_approval, active, completed, cancelled, rejected |
| `ta_lifecycle_task` | id, case_id (FK), title, category, assignee_employee_id, assignee_role (`hr`), due_date, status, note, done_by_user_id, done_at | status: open, done, blocked, skipped |
| `ta_lifecycle_document` | id, case_id (FK), document_type, status, due_date, checked_by_user_id, checked_at | metadata only; files stay in Module 1 `hr_document` |
| `ta_access_grant` | id, employee_id, system_key (FK), status, granted_task_id, revoked_task_id, granted_at, revoked_at | status: requested, active, revoked |

Task assignee resolution, done once on activation:
`owner_kind=hr` → HR group. `manager` → the person's manager from `WorkforceDirectory`. `self` → the person.
`department` → the department head from Module 1. If none exists, the task goes to the HR group.

**API** (prefix `/api/v1/talent/lifecycle`)

| Method | Path | Permission | Resource rule |
|---|---|---|---|
| GET/POST | `/templates` | `lifecycle:manage` | HR |
| PUT | `/templates/{id}` | `lifecycle:manage` | creates a new version; open cases keep theirs |
| GET | `/cases` | `lifecycle:read` | HR: all. Manager: team cases. Employee: own cases. |
| POST | `/cases` | `lifecycle:manage` | offboarding needs an active employee; one open case per person and kind |
| GET | `/cases/{id}` | `lifecycle:read` | HR; the person's manager; the person (own case, own tasks) |
| POST | `/cases/{id}/submit` | `lifecycle:manage` | draft only; calls `ApprovalGateway` |
| POST | `/cases/{id}/cancel` | `lifecycle:manage` | not completed |
| GET | `/tasks/mine` | `lifecycle:task` | assigned to me or to my HR group |
| POST | `/tasks/{id}/status` | `lifecycle:task` | assignee or HR; case must be active |
| POST | `/documents/{id}/status` | `lifecycle:manage` | HR |
| GET | `/access?employee_id=` | `lifecycle:read` | HR; the person's manager |

**Roles and resource policy**

| Role | Can do |
|---|---|
| employee | See own onboarding case and own tasks. Complete tasks assigned to them. |
| manager | See team cases. Complete own tasks. |
| hr_specialist, hr_admin | Templates, cases, documents, all tasks. HR cannot approve a case they created (Module 4 already forbids acting on your own request). |
| system_admin, auditor | Nothing. |

**Audit events**

`lifecycle.template_saved`, `lifecycle.case_created`, `lifecycle.case_submitted`, `lifecycle.case_activated`, `lifecycle.case_rejected`, `lifecycle.task_updated`, `lifecycle.document_checked`, `access.granted`, `access.revoked`, `lifecycle.case_completed`, `access.denied`.

**Events and notifications**

- On activation each assignee gets one notification. Tasks due tomorrow are not reminded in v1.
- `onboarding.completed` and `offboarding.completed` go to the outbox for Module 3.

**Screens**

- `/lifecycle` — case list with kind, person, date, progress text ("7 of 12 done").
- `/lifecycle/:id` — tasks grouped by owner, documents, access grants, approval status link to `/requests/:id`.
- `/lifecycle/tasks` — my tasks.
- `/admin/checklists` — template editor (HR).

**Validation and failure cases**

- Second open case of the same kind for the same person → 409 `case_exists`.
- Offboarding exit date in the past → 422.
- Task update on a draft or closed case → 409.
- Completing an offboarding case with active grants → 409 `access_still_active`, with the list of systems.
- Workflow submit failure (for example `no_approver`) rolls back the case submit. The case stays draft.
- Template with zero items → 422.

**Acceptance criteria**

1. A hire decision creates a draft onboarding case linked to the application.
2. Submitting creates a Module 4 request. Approving it activates the case and creates tasks in one transaction.
3. Rejecting it marks the case rejected. No tasks exist.
4. Each task lands with the right assignee. Only that assignee or HR can update it.
5. Offboarding creates one revoke task per active grant. The case cannot close until all are revoked.
6. The person sees only their own case and tasks.

**Tests**

- Unit (`tests/unit/test_talent_lifecycle.py`): `test_assignee_resolution_by_owner_kind`, `test_missing_department_head_falls_back_to_hr`, `test_offboarding_generates_revoke_task_per_active_grant`, `test_due_date_from_offset`.
- Integration (`tests/talent/test_lifecycle_api.py`): `test_hire_creates_draft_onboarding_case`, `test_submit_creates_workflow_request`, `test_workflow_approval_activates_case_atomically`, `test_workflow_rejection_marks_case_rejected`, `test_activation_rollback_leaves_no_tasks`, `test_only_assignee_or_hr_updates_task`, `test_employee_sees_only_own_case`, `test_manager_sees_team_cases_only`, `test_duplicate_open_case_is_409`, `test_offboarding_cannot_close_with_active_access`, `test_template_change_does_not_alter_open_case`, `test_document_status_changes_are_audited`.
- Module 4 regression: `tests/module4/test_workflow_lifecycle_callback.py`: `test_leave_and_document_requests_do_not_call_lifecycle`, `test_offboarding_definition_seeded`.
- E2E (`frontend/e2e/lifecycle.spec.ts`): HR starts offboarding, approves through `/approvals` as another HR user, IT owner revokes access, HR closes the case.

### 3.3 Slice 2.2.3 — Performance & goal management (WP-2c)

**User stories**

- As HR, I open a review cycle with a period and due dates.
- As HR or a department head, I set company and team objectives.
- As an employee, I set OKRs under a parent objective and KPIs with a baseline and target.
- As an employee, I record check-ins on my goals. Progress rolls up the goal tree.
- As an employee, I write a self review. As a manager, I write the manager review for my reports.
- As an employee or manager, I request 360° feedback from peers. Peers answer anonymously.
- As anyone, I give continuous feedback to a colleague at any time.
- As HR, I release reviews when the cycle closes. Then each employee sees their own result.

**Tables**

| Table | Key columns | Notes |
|---|---|---|
| `ta_review_cycle` | id, name, period_start, period_end, status, self_due, manager_due, released_at | status: draft, goal_setting, review, closed, released |
| `ta_goal` | id, cycle_id (FK), owner_kind, owner_employee_id, owner_department_id, parent_goal_id (FK self), kind, title, unit, baseline, target, current, weight, status | kind: objective, key_result, kpi. owner_kind: company, department, person |
| `ta_goal_checkin` | id, goal_id (FK), value, note, by_user_id, at | append-only |
| `ta_review` | id, cycle_id (FK), employee_id, reviewer_employee_id, kind, ratings JSON, overall, comments, status, submitted_at | kind: self, manager. unique (cycle, employee, kind) |
| `ta_feedback_request` | id, cycle_id (FK), subject_employee_id, provider_employee_id, requested_by_user_id, status, due | tracks who still owes an answer |
| `ta_feedback_response` | id, cycle_id (FK), subject_employee_id, relationship, ratings JSON, comments, submitted_at | **no provider id**, same split as `xp_survey_participation` / `xp_survey_response` |
| `ta_feedback_note` | id, from_employee_id, to_employee_id, text, visibility, created_at | continuous feedback. visibility: private (to + their manager), shared |

**Goal rules** (`performance/goals.py`, pure)

- A key result's parent must be an objective. A KPI may stand alone or sit under an objective.
- Tree depth is at most 4. A parent cannot be its own descendant (409 `goal_cycle`).
- A parent must be in the same cycle.
- KPI and key result progress: `(current − baseline) / (target − baseline)`, clamped to 0–100 %. Works for falling targets too.
- `target == baseline` → 422.
- Objective progress: weighted mean of children. An objective without children shows "no measures yet", not 0 %.
- Rating scale: 1–5, with fixed text labels. No forced distribution, no auto rating.

**API** (prefix `/api/v1/talent/performance`)

| Method | Path | Permission | Resource rule |
|---|---|---|---|
| GET/POST | `/cycles` | read `performance:use`; create `performance:manage` | |
| POST | `/cycles/{id}/status` | `performance:manage` | forward only: draft → goal_setting → review → closed → released |
| GET | `/goals?owner=me|team|employee_id` | `performance:use` | own; manager: reports; HR: all; shared company and department goals visible to all |
| POST | `/goals` | `performance:use` | person goals: self or a report. Company goals: HR. Department goals: HR or the department head |
| PATCH | `/goals/{id}` | `performance:use` | owner, owner's manager or HR; cycle not closed |
| POST | `/goals/{id}/checkins` | `performance:use` | owner or owner's manager |
| GET | `/goals/tree?cycle_id=` | `performance:use` | visible nodes only; hidden branches show as a count |
| GET/PUT | `/reviews/{cycle_id}/self` | `performance:use` | self only; during `review` |
| GET | `/reviews/{cycle_id}/team` | `performance:review:team` | reports of the caller |
| PUT | `/reviews/{cycle_id}/employees/{eid}` | `performance:review:team` | direct or indirect manager; not self |
| GET | `/reviews/{cycle_id}/employees/{eid}` | `performance:use` | self after release; manager chain; HR |
| POST | `/feedback/requests` | `performance:use` | subject is self, or a report of the caller; 3–8 providers; not the subject |
| GET | `/feedback/requests/mine` | `performance:use` | requests I must answer |
| POST | `/feedback/requests/{id}/respond` | `performance:use` | caller is the provider; once |
| GET | `/feedback/360/{cycle_id}/{eid}` | `performance:use` | subject after release, manager chain, HR; only if ≥ 3 responses |
| POST/GET | `/feedback/notes` | `performance:use` | author sees sent; receiver sees received; receiver's manager sees `private` notes about reports |

**Roles and resource policy**

| Role | Can do |
|---|---|
| employee | Own goals, check-ins, self review, 360 requests for self, answers, notes. Sees own review only after release. |
| manager | Above, plus team goals and manager reviews for reports. Cannot write their own manager review. |
| hr_specialist, hr_admin | Cycles, company goals, all reviews and goals, release. Cannot edit a review's content. |
| system_admin, auditor | Nothing. |

**Audit events**

`performance.cycle_status_changed`, `goal.created`, `goal.updated`, `goal.checkin`, `review.submitted`, `review.released`, `feedback.requested`, `feedback.submitted` (no subject link in details for 360), `feedback.note_created`, `access.denied`.

**Events and notifications**

- `review.completed` (outbox) per employee on release: employee id, cycle id, overall rating. Module 3 reads it.
- Notifications: cycle opened, review due, feedback requested, review released.

**Screens**

- `/performance` — my goals tree, progress bars with numbers, check-in dialog.
- `/performance/team` — reports, their goal progress and review status (manager).
- `/performance/reviews/:cycleId` — self review form and released result.
- `/performance/feedback` — requests to answer, 360 summary, continuous notes.
- `/admin/review-cycles` — cycle management (HR).

**Validation and failure cases**

- Goal edit after the cycle closes → 409 `cycle_closed`.
- Self review outside `review` → 409.
- Manager review of self → 403 + `access.denied` (`self_review`).
- 360 with fewer than 3 responses → 200 with `suppressed: true` and the count, no content.
- Fewer than 3 or more than 8 providers → 422. The subject as a provider → 422.
- Responding twice → 409. Note text over 1 000 chars → 422.

**Acceptance criteria**

1. A goal tree with company → department → person objectives rolls progress up correctly.
2. A manager writes reviews only for reports. An employee sees theirs only after release.
3. 360 answers cannot be linked to the provider in the database.
4. 360 summary stays hidden below three responses.
5. Every review submit and release is audited.

**Tests**

- Unit (`tests/unit/test_talent_goals.py`): `test_kpi_progress_rising_target`, `test_kpi_progress_falling_target`, `test_progress_is_clamped`, `test_objective_progress_is_weighted_mean`, `test_objective_without_children_has_no_progress`, `test_goal_cycle_detected`, `test_depth_limit`, `test_equal_baseline_and_target_rejected`.
- Integration (`tests/talent/test_performance_api.py`): `test_employee_creates_own_okr_under_department_objective`, `test_employee_cannot_create_goal_for_peer`, `test_manager_checkin_on_report_goal`, `test_goal_locked_after_cycle_close`, `test_self_review_only_in_review_phase`, `test_manager_reviews_only_reports`, `test_manager_cannot_review_self`, `test_employee_sees_review_only_after_release`, `test_360_response_has_no_provider_column`, `test_360_summary_suppressed_below_three`, `test_provider_responds_once`, `test_private_note_visible_to_receiver_and_manager_only`, `test_release_emits_review_completed`.
- E2E (`frontend/e2e/performance.spec.ts`): employee sets a key result and checks in, manager submits a review, HR releases, employee reads it.

### 3.4 Slice 2.2.4 — Learning & development (WP-2d)

This slice turns the fixture into real data. It must keep `SkillsDirectory` output stable for Module 4.

**User stories**

- As HR, I manage the course catalogue and group courses into training programs.
- As an employee, I enrol in a course or program. As a manager, I enrol my reports.
- As HR or the manager, I mark a course completed with pass or fail.
- As an employee, I rate my own skills. As a manager, I assess my reports' skills.
- As an employee, I see my skill gaps against a target career step.
- As an employee, I see course suggestions with the reason for each one.
- As HR, I record certifications with expiry dates. People get reminders before expiry.

**Tables**

| Table | Key columns | Notes |
|---|---|---|
| `ta_course` (existing) | + active, provider, delivery, capacity | additive; existing keys unchanged |
| `ta_training_program` | key, title, description, active | |
| `ta_program_course` | program_key (FK), course_key (FK), position | ordered courses |
| `ta_enrolment` | id, employee_id, course_key (FK), program_key (nullable), status, enrolled_by_user_id, enrolled_at, completed_at, outcome | status: enrolled, completed, withdrawn. outcome: pass, fail. unique open enrolment per (employee, course) |
| `ta_competency_assessment` | id, employee_id, skill_key (FK), level, source, assessor_user_id, note, assessed_at | append-only history. source: self, manager, course, certification |
| `ta_employee_skill` (existing) | + assessed_at, source | current level; see rules below |
| `ta_certification_type` | key, name, skill_key (nullable FK), grants_level, validity_months | |
| `ta_employee_certification` | id, employee_id, type_key (FK), issued_on, expires_on, evidence_ref, verified_by_user_id, revoked_at | expires_on = issued_on + validity |
| `ta_certification_reminder` | certification_id (FK), threshold_days | unique pair; makes reminders exactly-once |

**Current-level rules** (`learning/levels.py`, pure)

- A manager assessment sets the current level, up or down.
- A self assessment is stored but never changes the current level. Screens show both.
- A passed course sets the level to `max(current, course.target_level)`.
- A verified certification with `grants_level` does the same, while it is valid.
- Each change writes `ta_competency_assessment` and updates `ta_employee_skill` in one transaction.
- Module 4 reads the new level through the unchanged `SkillsDirectory.profile()`.


**Skill gap**

The gap is computed against a career step (3.5). Each step lists skills with a required level and weight.
`gap = max(0, required − current)`. Missing skills count as level 0.
If the person has no target step, the screen asks them to choose one. It does not guess.

**Recommendations** (`learning/recommend.py`, pure)

- Input: current levels, gap list with weights, active courses, open and completed enrolments, certifications.
- Rule 1: for each gap skill, take active courses on that skill with `target_level > current`.
- Rule 2: drop courses the person completed with pass or is enrolled in.
- Rule 3: rank by `gap × weight` descending, then by fewer hours, then by course key.
- Rule 4: add a renewal item for each certification that expires within 60 days.
- At most 5 items. Each item carries a plain reason, for example:
  "Data analysis: you are at level 2, Senior analyst needs 4. This course targets level 4 (12 h)."
- No item uses age, gender or any personal field. The function signature makes this impossible.
- Suggestions are advice. Enrolling is a separate, human action.

Module 4 has a similar `suggest_courses()` in `decision/scoring.py`. Module 2 cannot import it. Both stay for now (risk R5).

**API** (prefix `/api/v1/talent/learning`)

| Method | Path | Permission | Resource rule |
|---|---|---|---|
| GET | `/courses`, `/programs` | `learning:use` | active only; HR sees inactive too |
| POST/PUT | `/courses`, `/programs` | `learning:manage` | course key immutable |
| POST | `/enrolments` | `learning:use` | self; manager for reports (`learning:team`); HR anyone; capacity respected |
| GET | `/enrolments?employee_id=` | `learning:use` | self; manager chain; HR |
| POST | `/enrolments/{id}/complete` | `learning:team` | manager chain or HR; not self (`self_completion`) |
| POST | `/enrolments/{id}/withdraw` | `learning:use` | the learner, manager chain or HR |
| POST | `/assessments` | `learning:use` | `source=self` for self; `source=manager` needs `learning:team` and a report |
| GET | `/employees/{eid}/skills` | `learning:use` | self; manager chain; HR. Returns current and self levels |
| GET | `/employees/{eid}/gaps?step_id=` | `learning:use` | same scope |
| GET | `/employees/{eid}/recommendations` | `learning:use` | same scope |
| GET/POST | `/certifications` | read `learning:use`; write `learning:manage` | read: self, manager chain, HR |
| POST | `/certifications/{id}/revoke` | `learning:manage` | |

**Roles and resource policy**

| Role | Can do |
|---|---|
| employee | Catalogue, own enrolments, self assessment, own skills, gaps, suggestions and certifications. |
| manager | Above, plus enrol, assess and complete for reports. |
| hr_specialist, hr_admin | Catalogue and programs, all records, certifications. |
| system_admin, auditor | Nothing. |

**Audit events**

`course.saved`, `program.saved`, `enrolment.created`, `enrolment.completed`, `enrolment.withdrawn`, `competency.assessed`, `certification.recorded`, `certification.revoked`, `access.denied`.

**Events and notifications**

- `certification.earned` and `skill.level_changed` go to the outbox for Module 3.
- The worker gets a daily `certification_expiry_scan`. It notifies at 60, 30 and 0 days.
  The unique `ta_certification_reminder` row makes each reminder exactly-once, even with two workers.

**Screens**

- `/learning` — catalogue with search and skill filter, my enrolments.
- `/learning/me` — my skills (current and self level), gaps against a chosen step, suggestions with reasons.
- `/learning/team` — reports' skills, enrolments and expiring certifications (manager).
- `/learning/certifications` — list with status text: valid, expiring in N days, expired.
- `/admin/courses` — catalogue and programs (HR).

**Validation and failure cases**

- Level outside 1–5 → 422. Unknown skill or course → 404.
- Enrol when full → 409 `course_full`. Duplicate open enrolment → 409.
- Completing your own enrolment → 403 + `access.denied` (`self_completion`).
- Certification with `expires_on` before `issued_on` → 422.
- A recommendation request with no target step → 200 with `needs_target: true` and no items.

**Acceptance criteria**

1. Module 4 decision tests pass with no change after the migration and seed update.
2. A manager assessment changes the level Module 4 sees in the same request cycle.
3. A self assessment never changes that level.
4. Suggestions are deterministic and each has a reason naming skill, levels and course.
5. Expiry status is correct on the clock's date. A reminder is sent once per threshold.

**Tests**

- Unit (`tests/unit/test_talent_learning.py`): `test_manager_assessment_sets_level`, `test_self_assessment_does_not_change_level`, `test_passed_course_raises_level_never_lowers`, `test_expired_certification_does_not_grant_level`, `test_gap_counts_missing_skill_as_zero`, `test_recommend_ranks_by_weighted_gap_then_hours`, `test_recommend_skips_completed_and_enrolled`, `test_recommend_adds_renewal_for_expiring_certification`, `test_recommend_reason_names_skill_levels_and_course`, `test_recommend_signature_has_no_personal_fields`, `test_recommend_is_deterministic`.
- Integration (`tests/talent/test_learning_api.py`): `test_skills_directory_contract_unchanged`, `test_inactive_course_hidden_from_skills_directory`, `test_manager_assessment_visible_to_module4_analysis`, `test_employee_cannot_assess_peer`, `test_enrol_respects_capacity`, `test_duplicate_open_enrolment_is_409`, `test_cannot_complete_own_enrolment`, `test_peer_cannot_read_skills_404`, `test_expiry_scan_sends_each_reminder_once`, `test_two_workers_do_not_duplicate_reminders` (PostgreSQL only).
- Contract (`tests/architecture/test_skills_port_contract.py`): `test_skills_directory_signatures_frozen` compares the Protocol's method names and DTO fields to a fixed list.
- E2E (`frontend/e2e/learning.spec.ts`): employee picks a target step, sees a gap and a suggestion, enrols; manager completes it; the level rises on `/growth`.

### 3.5 Slice 2.2.5 — Career & succession planning (WP-2e)

**User stories**

- As HR, I define career paths as ordered steps. Each step lists required skills and levels.
- As an employee, I browse paths and set one step as my target. Learning uses it for gaps.
- As an employee, I apply for an internal opening. My manager learns only when I reach interview.
- As a manager, I see a rule-based "potential" suggestion list for my reports, with reasons.
- As a manager, I nominate a report as high potential. HR confirms or declines. The rule never decides.
- As HR, I keep a succession plan for each critical position, with ranked successors and readiness.

**Tables**

| Table | Key columns | Notes |
|---|---|---|
| `ta_career_path` | key, name, description, active | |
| `ta_career_step` | id, path_key (FK), position, title, summary | ordered; unique (path_key, position) |
| `ta_career_step_skill` | step_id (FK), skill_key (FK), required_level, weight | 1–12 rows, same limits as role profiles |
| `ta_career_target` | employee_id (PK), step_id (FK), set_at | one target per person |
| `ta_potential_nomination` | id, employee_id, cycle_id, rule_snapshot JSON, rule_version, status, nominated_by_user_id, reason, decided_by_user_id, decided_at, decision_note | status: nominated, confirmed, declined, withdrawn |
| `ta_succession_plan` | id, position_id, incumbent_employee_id, target_step_id (FK), risk_of_loss, owner_user_id, updated_at | one plan per position |
| `ta_successor` | plan_id (FK), employee_id, readiness, rank, note | readiness: ready_now, one_to_two_years, later. unique (plan, employee) |

Internal mobility reuses recruiting tables (added in WP-2a's migration):
- `ta_requisition.visibility`: `external`, `internal`, `both` (default `external`).
- `ta_application.employee_id` (nullable) and `candidate_id` become exactly-one-of, by a check constraint.

**Potential rule** (`career/potential.py`, pure)

Three criteria, each reported as met or not met, with the value used:

1. Latest released overall review rating ≥ 4 (from 3.3).
2. Goal progress in that cycle ≥ 80 %, weighted over the person's own goals.
3. Readiness for the next step on their path ≥ 70 %, or two passed courses in the last 12 months.

- Suggested when at least two of three are met. Missing data counts as not met and says "no data".
- Inputs are performance, goals, skills and learning facts only. No tenure, age or personal field.
- The suggestion list is advice. Only a nomination plus an HR confirmation sets the flag.
- The confirmer cannot be the nominator (`self_review` denial, same as Module 4 recommendations).
- `rule_snapshot` stores the three results at nomination time, so the reason stays readable later.

**Readiness score** (same file): weighted share of step skills where current level ≥ required level, 0–100.
It uses `SkillsDirectory.profiles()`, so it reads the same data Module 4 reads.

**API** (prefix `/api/v1/talent/career`)

| Method | Path | Permission | Resource rule |
|---|---|---|---|
| GET | `/paths`, `/paths/{key}` | `career:use` | active paths |
| POST/PUT | `/paths` | `career:manage` | |
| GET/PUT | `/me/target` | `career:use` | self only |
| GET | `/openings` | `career:use` | requisitions with visibility `internal` or `both` and status `open` |
| POST | `/openings/{req_id}/apply` | `career:use` | self; not for a requisition where you are hiring manager; once |
| GET | `/me/applications` | `career:use` | self only |
| GET | `/potential/suggestions` | `career:team` | reports only (manager); all (HR) |
| POST | `/potential/nominations` | `career:team` | a report, or anyone for HR; reason 10–500 chars |
| POST | `/potential/nominations/{id}/decide` | `career:manage` | not the nominator |
| GET | `/potential/nominations` | `career:team` | manager: reports; HR: all |
| GET/POST | `/succession/plans` | `career:manage` | positions from `PositionDirectory.list(critical_only=True)` |
| PUT | `/succession/plans/{id}/successors` | `career:manage` | 0–5 successors; not the incumbent; active employees only |

**Roles and resource policy**

| Role | Can do |
|---|---|
| employee | Paths, own target, internal openings, own applications. Never sees potential flags or succession plans. |
| manager | Above, plus suggestions and nominations for reports. No succession plans. |
| hr_specialist, hr_admin | Paths, decisions on nominations, succession plans. |
| system_admin, auditor | Nothing. |

Internal application privacy: the applicant's current manager is not told while the stage is `applied` or `screening`.
At `interview` the manager gets a notification. HR and the hiring manager see the application from the start.

**Audit events**

`career.path_saved`, `career.target_set`, `internal.applied`, `potential.nominated`, `potential.decided`, `succession.plan_saved`, `succession.successors_changed`, `access.denied`.
Every read of a succession plan is audited as `data.sensitive_read`, like compensation reads.

**Events and notifications**

- `employee.promoted` and `employee.moved` go to the outbox when an internal application is hired. Module 3 reads them.
- Notifications: nomination decided (to the nominator), internal application stage changes (to the applicant).

**Screens**

- `/careers` — paths and steps, my target, readiness bar with numbers.
- `/careers/openings` — internal openings and my applications.
- `/careers/potential` — suggestions with three criteria per person, nomination dialog, HR decisions.
- `/careers/succession` — critical positions, incumbent, risk, successor list with readiness (HR).

**Validation and failure cases**

- Step skill level outside 1–5 or more than 12 skills → 422.
- Applying twice → 409. Applying to a non-internal requisition → 404.
- Nominating someone outside your reports → 403 + `access.denied` (`out_of_scope`).
- Deciding your own nomination → 403 + `access.denied` (`self_review`).
- Successor equal to incumbent → 422. More than 5 successors → 422.
- Plan for a non-critical position → 422 `not_critical`.

**Acceptance criteria**

1. An employee sets a target step. The learning gap screen uses it.
2. The suggestion list shows all three criteria with values for each report.
3. A nomination counts only after HR confirms it. The nominator cannot confirm.
4. Employees never receive potential or succession data from any route.
5. A succession plan lists ranked successors with readiness scores. Every read is audited.
6. An internal hire emits `employee.moved` once.

**Tests**

- Unit (`tests/unit/test_talent_career.py`): `test_suggested_when_two_of_three_met`, `test_missing_data_counts_as_not_met`, `test_potential_signature_has_no_personal_fields`, `test_readiness_is_weighted_share_of_met_skills`, `test_readiness_zero_for_empty_profile`.
- Integration (`tests/talent/test_career_api.py`): `test_employee_sets_own_target_only`, `test_internal_openings_hide_external_requisitions`, `test_internal_apply_once`, `test_hiring_manager_cannot_apply_to_own_requisition`, `test_manager_not_notified_before_interview_stage`, `test_manager_notified_at_interview_stage`, `test_manager_sees_suggestions_for_reports_only`, `test_nominator_cannot_decide_own_nomination`, `test_employee_gets_403_on_potential_and_succession`, `test_successor_cannot_be_incumbent`, `test_plan_requires_critical_position`, `test_succession_read_is_audited`, `test_internal_hire_emits_employee_moved_once`.
- E2E (`frontend/e2e/career.spec.ts`): HR defines a path; employee sets a target; manager nominates; another HR user confirms; HR adds successors to a critical position.

## 4. New permissions

All go into `Permission` in `app/platform/identity/permissions.py` and into `docs/security/PERMISSION_MATRIX.md`.
The existing `talent:recommend` and `talent:configure` stay with Module 4. New names avoid the `talent:` prefix to prevent confusion.

| Permission | Employee | Manager | HR spec. | HR admin | Sys admin | Auditor | Used for |
|---|---|---|---|---|---|---|---|
| `recruit:read` | — | ✔ | ✔ | ✔ | — | — | Requisitions, applications, pipeline (scoped) |
| `recruit:requisition:create` | — | ✔ | ✔ | ✔ | — | — | Raise and edit own requisitions |
| `recruit:manage` | — | — | ✔ | ✔ | — | — | Approve requisitions, candidates, stages, interviews |
| `recruit:interview` | ✔ | ✔ | ✔ | ✔ | — | — | Own panels and feedback |
| `recruit:decide` | — | ✔ | — | ✔ | — | — | Hire or reject (hiring manager or HR admin) |
| `lifecycle:read` | ✔ | ✔ | ✔ | ✔ | — | — | Cases (own, team, all) |
| `lifecycle:task` | ✔ | ✔ | ✔ | ✔ | — | — | My tasks and their status |
| `lifecycle:manage` | — | — | ✔ | ✔ | — | — | Templates, cases, documents |
| `performance:use` | ✔ | ✔ | ✔ | ✔ | — | — | Own goals, self review, 360, notes |
| `performance:review:team` | — | ✔ | — | — | — | — | Manager reviews for reports |
| `performance:manage` | — | — | ✔ | ✔ | — | — | Cycles, company goals, release |
| `learning:use` | ✔ | ✔ | ✔ | ✔ | — | — | Catalogue, own learning, own skills |
| `learning:team` | — | ✔ | ✔ | ✔ | — | — | Enrol, assess and complete for others (scoped) |
| `learning:manage` | — | — | ✔ | ✔ | — | — | Catalogue, programs, certifications |
| `career:use` | ✔ | ✔ | ✔ | ✔ | — | — | Paths, own target, internal openings |
| `career:team` | — | ✔ | ✔ | ✔ | — | — | Potential suggestions and nominations (scoped) |
| `career:manage` | — | — | ✔ | ✔ | — | — | Paths, nomination decisions, succession plans |

17 permissions. System admin and auditor get none, in line with least privilege today.
`tests/security/` gets a parametrised matrix test: `test_module2_role_permission_matrix_matches_doc`.
Every route in sections 3.1–3.5 also gets one 403 test per role that lacks the permission.

## 5. Alembic migrations

The current head is `e0cb7010ca5e` (`20261127_workflow_instance_request_hash`).
If Module 1 migrations merge first, M2-0 chains after their head instead. There is exactly one head at all times.

M2-0 comes first. M2-1 to M2-5 are labels; they chain in merge order (7.3: 2a, 2d, 2c, 2b, 2e).

| Label | Revision name | Work package | Tables |
|---|---|---|---|
| M2-0 | `talent_foundation` | WP-2.0 | alter `ta_skill` (+keywords), alter `ta_employee_skill` (+source, assessed_at), alter `ta_course` (+active, provider, delivery, capacity); create `ta_career_path`, `ta_career_step`, `ta_career_step_skill`, `ta_career_target`; create `ta_position_ref` only if Module 1 has no position table yet |
| M2-1 | `talent_recruiting` | WP-2a | `ta_requisition` (with `visibility`), `ta_requisition_skill`, `ta_requisition_keyword`, `ta_candidate`, `ta_application` (with nullable `employee_id`, exactly-one check), `ta_application_event`, `ta_screening_result`, `ta_interview`, `ta_interview_panelist`, `ta_interview_feedback`, `ta_hire_decision` |
| M2-2 | `talent_lifecycle` | WP-2b | `ta_checklist_template`, `ta_checklist_template_item`, `ta_access_system`, `ta_lifecycle_case`, `ta_lifecycle_task`, `ta_lifecycle_document`, `ta_access_grant` |
| M2-3 | `talent_performance` | WP-2c | `ta_review_cycle`, `ta_goal`, `ta_goal_checkin`, `ta_review`, `ta_feedback_request`, `ta_feedback_response`, `ta_feedback_note` |
| M2-4 | `talent_learning` | WP-2d | `ta_training_program`, `ta_program_course`, `ta_enrolment`, `ta_competency_assessment`, `ta_certification_type`, `ta_employee_certification`, `ta_certification_reminder` |
| M2-5 | `talent_career` | WP-2e | `ta_potential_nomination`, `ta_succession_plan`, `ta_successor` |

Rules:

- Career path tables sit in M2-0 because learning (gaps) and career both read them.
- Internal mobility columns sit in M2-1 so WP-2e never alters a recruiting table.
- Each work package merges `main` into its branch before generating its revision. `down_revision` is then the real head.
- Each revision runs `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` and `alembic check` on SQLite and PostgreSQL.
- Every new column on an existing table has a server default or is nullable. Existing rows stay valid.
- Every foreign key stays inside `ta_`. References to employees, departments, positions and users are plain integers.

## 6. Frontend pages and routes

Navigation lives in `frontend/src/app/navigation.ts`. Routes live in `frontend/src/app/router.tsx`.
A new nav group, "Talent", sits after "HR services". Items show only with the permission, as today.
The existing `/talent` ("Talent decisions", Module 4) and `/growth` ("My skills") stay as they are.
`/modules/talent` keeps the catalogue page. WP-2f changes its scope from `architecture_only` to `implemented` after all slices merge.

| Route | Feature folder | Guard permission | Nav label | Slice |
|---|---|---|---|---|
| `/recruiting` | `features/recruiting` | `recruit:read` | Hiring | 2.2.1 |
| `/recruiting/requisitions/new` | same | `recruit:requisition:create` | — | 2.2.1 |
| `/recruiting/requisitions/:id` | same | `recruit:read` | — | 2.2.1 |
| `/recruiting/applications/:id` | same | `recruit:read` | — | 2.2.1 |
| `/recruiting/candidates` | same | `recruit:manage` | — | 2.2.1 |
| `/recruiting/interviews` | same | `recruit:interview` | Interviews | 2.2.1 |
| `/lifecycle` | `features/lifecycle` | `lifecycle:read` | Joiners and leavers | 2.2.2 |
| `/lifecycle/:id` | same | `lifecycle:read` | — | 2.2.2 |
| `/lifecycle/tasks` | same | `lifecycle:task` | My tasks | 2.2.2 |
| `/admin/checklists` | same | `lifecycle:manage` | Checklists (Administration) | 2.2.2 |
| `/performance` | `features/performance` | `performance:use` | Goals and reviews | 2.2.3 |
| `/performance/team` | same | `performance:review:team` | — | 2.2.3 |
| `/performance/reviews/:cycleId` | same | `performance:use` | — | 2.2.3 |
| `/performance/feedback` | same | `performance:use` | Feedback | 2.2.3 |
| `/admin/review-cycles` | same | `performance:manage` | Review cycles (Administration) | 2.2.3 |
| `/learning` | `features/learning` | `learning:use` | Learning | 2.2.4 |
| `/learning/me` | same | `learning:use` | — | 2.2.4 |
| `/learning/team` | same | `learning:team` | — | 2.2.4 |
| `/learning/certifications` | same | `learning:use` | — | 2.2.4 |
| `/admin/courses` | same | `learning:manage` | Courses (Administration) | 2.2.4 |
| `/careers` | `features/careers` | `career:use` | Careers | 2.2.5 |
| `/careers/openings` | same | `career:use` | — | 2.2.5 |
| `/careers/potential` | same | `career:team` | — | 2.2.5 |
| `/careers/succession` | same | `career:manage` | — | 2.2.5 |

UI rules for every page:

- Use existing parts in `components/ui`: `Page`, `DataTable`, `Dialog`, `Fields`, `StatusPill`, `States`, `Toast`, `Menu`.
- Follow `docs/design/DESIGN_SYSTEM.md`: tokens only, sentence case, text on every status pill, no KPI card grids.
- Scores and progress always show the number and its reason. No bare bars.
- Hiding a button is never the guard. Every rule has a server test.
- Each page has loading, empty, error and 403 states from `States.tsx`.
- Motion follows the project's motion rules. Check at 1440, 1280, 768 and 390 px.
- `frontend/src/types/api.gen.ts` is regenerated with `scripts/export_openapi.sh` after each backend slice.

## 7. Work packages and file ownership

### 7.1 Packages

| WP | Scope | Owns (creates or edits) | Must not touch |
|---|---|---|---|
| WP-2.0 Foundation | permissions, ports, stubs, M2-0, nav group, architecture tests | `platform/identity/permissions.py`, `talent/__init__.py`, `talent/ports.py`, `talent/requires.py`, `talent/adapters.py`, `talent/models.py`, `talent/support.py`, `talent/api.py`, `talent/deps.py`, `talent/hooks.py`, `talent/career/models.py` (path tables only), empty `api.py` in each sub-package, `app/api.py`, `app/container.py`, `tests/architecture/*`, `frontend/src/app/navigation.ts`, `frontend/src/app/router.tsx`, `docs/security/PERMISSION_MATRIX.md`, `docs/architecture/MODULE_VIEWS.md`, M2-0 | Module 4 code |
| WP-2a Recruiting | 2.2.1 | `talent/recruiting/**`, `tests/unit/test_talent_screening.py`, `tests/unit/test_talent_pipeline.py`, `tests/talent/test_recruiting_api.py`, `frontend/src/features/recruiting/**`, `frontend/e2e/recruiting.spec.ts`, M2-1 | other sub-packages |
| WP-2b Lifecycle | 2.2.2 + Module 4 bridge | `talent/lifecycle/**`, one line in `talent/deps.py` (hire listener), `experience/workflows/lifecycle_bridge.py` (new), `experience/workflows/service.py` (callback call only), `experience/reference_data.py` (offboarding definition only), `app/container.py` (one port line), `tests/talent/test_lifecycle_api.py`, `tests/unit/test_talent_lifecycle.py`, `tests/module4/test_workflow_lifecycle_callback.py`, `frontend/src/features/lifecycle/**`, `frontend/e2e/lifecycle.spec.ts`, M2-2 | other sub-packages |
| WP-2c Performance | 2.2.3 | `talent/performance/**`, its tests, `frontend/src/features/performance/**`, `frontend/e2e/performance.spec.ts`, M2-3 | other sub-packages |
| WP-2d Learning | 2.2.4 | `talent/learning/**`, `talent/adapters.py` (`courses()` filter only), its tests, `tests/architecture/test_skills_port_contract.py`, `frontend/src/features/learning/**`, `frontend/e2e/learning.spec.ts`, M2-4 | `talent/ports.py` (frozen) |
| WP-2e Career | 2.2.5 | `talent/career/**` except path tables, its tests, `frontend/src/features/careers/**`, `frontend/e2e/career.spec.ts`, M2-5 | recruiting tables |
| WP-2f Close-out | seed, docs, catalogue | `app/seed.py`, `platform/catalogue/catalogue.py`, `docs/architecture/MODULE_CATALOGUE.md`, `DATA_DICTIONARY.md`, `docs/requirements/REQUIREMENTS.md`, `docs/testing/TEST_REPORT.md`, `PROJECT_STATUS.md` | code outside seed and catalogue |

Each slice WP adds its own rows to `app/seed.py` through a function in its sub-package, for example `recruiting/demo.py: seed_recruiting(db, rng)`.
WP-2f adds the call lines to `seed.py`. This keeps `seed.py` single-owner.

Router and nav entries for all slices are added by WP-2.0 as guarded routes pointing to placeholder pages. Each slice WP replaces only its own page files.

Hot files with one owner at a time: `app/container.py` (WP-2.0, then WP-2b), `experience/workflows/service.py` (WP-2b only), `app/seed.py` (WP-2f only).
The Module 1 plan may also touch `app/container.py`, `app/api.py` and `navigation.ts`. The chief orders those merges.

### 7.2 In-module dependencies

- 2b needs 2a's hire decision. 2a calls `HireListener.on_hired(application_id, start_date)` from `talent/hooks.py`. WP-2.0 wires a no-op. 2b swaps in the real one.
- 2d needs career steps for gaps. The tables come from M2-0, so 2d does not wait for 2e.
- 2e needs released ratings (2c) and passed courses (2d). It reads them through `performance/repository.py` and `learning/repository.py` read functions. Until those merge, 2e tests use fakes behind small Protocols in `career/service.py`.
- 2e's internal mobility uses 2a's tables. 2e merges after 2a.

### 7.3 Schedule (28 Nov – 11 Dec)

| Days | Work |
|---|---|
| 28–29 Nov | WP-2.0. Chief confirms Module 1 port names. Merge. |
| 30 Nov – 6 Dec | WP-2a to 2e in parallel, each in its own worktree and branch. |
| Merge order | 2a → 2d → 2c → 2b → 2e. 2a first because 2b and 2e depend on it. 2d early because Module 4 regression risk is highest there. |
| 7–8 Dec | WP-2f: seed, docs, catalogue status. Full E2E on SQLite and PostgreSQL. |
| 9–10 Dec | Fix round, screenshots at four widths, report sections. |
| 11 Dec | Submission. |

Migration order follows merge order, not the M2 numbers. Each WP generates its revision after merging `main`, so the chain stays linear.

Each WP is done when: backend tests and ruff and mypy pass; frontend lint, typecheck, test and build pass; its E2E spec passes; the 390 existing cases still pass; the slice's acceptance criteria are shown in a browser.

## 8. Ports offered to other modules

All provided ports live in `talent/ports.py`, next to the frozen `SkillsDirectory`. Adapters live in `talent/adapters.py`.
They are read-only and return DTOs. Module 3 builds its own read models from them and from outbox events.
Module 3 applies its k = 5 rule. Module 2 never sends 360 answers, feedback text, CV text or potential flags.

```python
# --- Recruiting (2.2.1) ---
@dataclass(frozen=True)
class StageCountDTO:
    requisition_id: int
    department_id: int
    stage: str            # applied | screening | interview | offer | hired | rejected | withdrawn
    count: int

@dataclass(frozen=True)
class HireDTO:
    application_id: int
    requisition_id: int
    department_id: int
    position_id: int | None
    internal: bool
    applied_on: date
    decided_on: date
    days_to_hire: int
    source: str           # referral | job_board | agency | internal | other

class RecruitingFacts(Protocol):
    def pipeline(self, *, as_of: date, department_id: int | None = None) -> list[StageCountDTO]: ...
    def hires(self, *, since: date, until: date) -> list[HireDTO]: ...
    def open_requisitions(self, *, as_of: date) -> list[tuple[int, int, int]]:
        """(requisition_id, department_id, open headcount)."""
        ...

# --- Performance (2.2.3) ---
@dataclass(frozen=True)
class RatingDTO:
    employee_id: int
    cycle_id: int
    overall: int          # 1-5, released reviews only
    goal_progress_pct: float | None

class PerformanceFacts(Protocol):
    def released_cycles(self) -> list[tuple[int, str, date, date]]: ...   # id, name, start, end
    def ratings(self, cycle_id: int) -> list[RatingDTO]: ...
    def latest_rating(self, employee_id: int) -> RatingDTO | None: ...

# --- Learning (2.2.4) ---
@dataclass(frozen=True)
class EnrolmentDTO:
    employee_id: int
    course_key: str
    skill_key: str
    status: str           # enrolled | completed | withdrawn
    outcome: str | None   # pass | fail
    hours: int
    enrolled_on: date
    completed_on: date | None

@dataclass(frozen=True)
class CertificationDTO:
    employee_id: int
    type_key: str
    issued_on: date
    expires_on: date | None

class LearningFacts(Protocol):
    def enrolments(self, *, since: date, until: date) -> list[EnrolmentDTO]: ...
    def certifications(self, *, as_of: date) -> list[CertificationDTO]: ...   # valid on that date
    def skill_supply(self) -> dict[str, dict[int, int]]:
        """skill_key -> {level: number of employees}."""
        ...
# Per-employee skill levels: the existing SkillsDirectory.profiles().

# --- Career (2.2.5) ---
@dataclass(frozen=True)
class MovementDTO:
    employee_id: int
    kind: str             # promotion | lateral | exit
    on: date
    from_department_id: int | None
    to_department_id: int | None
    source_ref: str       # "application:42" or "lifecycle_case:7"

@dataclass(frozen=True)
class SuccessionCoverageDTO:
    position_id: int
    department_id: int
    risk_of_loss: str
    successors_ready_now: int
    successors_total: int

class CareerFacts(Protocol):
    def movements(self, *, since: date, until: date) -> list[MovementDTO]: ...
    def succession_coverage(self) -> list[SuccessionCoverageDTO]: ...
```

Notes:

- `exit` movements come from completed offboarding cases. Module 1 stays the owner of termination records. If Module 1 publishes `employee.terminated`, Module 3 should prefer it.
- `promotion` versus `lateral` is decided by the target step position in the career path. Without a path it is `lateral`.
- `HireDTO.source` needs a `source` column on `ta_candidate`. It is already in the 3.1 table.
- `succession_coverage()` gives counts only. Module 3 never learns who the successors are.

Outbox events published by Module 2, for Module 3 projections:
`candidate.hired`, `onboarding.completed`, `offboarding.completed`, `review.completed`, `certification.earned`, `skill.level_changed`, `employee.promoted`, `employee.moved`.
Payloads carry ids, dates and codes only. No names or free text.

Ports Module 2 offers to Module 4 (already consumed or new in WP-2b): `SkillsDirectory` (frozen), `LifecycleActivation` (called by the workflow engine).
Port Module 2 consumes from Module 4: `ApprovalGateway`, defined in `talent/ports.py` and implemented in `experience/workflows/lifecycle_bridge.py`.

Ports Module 2 consumes from Module 1: `WorkforceDirectory`, `PositionDirectory`, `EmploymentRegistry` (section 2.5).

## 9. Risks

| ID | Risk | Effect | Mitigation |
|---|---|---|---|
| R1 | Scope: five slices, about 40 tables and 80 routes in 14 days | Unfinished slices | Each slice is cut to the acceptance criteria above. Merge order puts the Module 4 risk first. If time runs short, drop extras (reminders, program bundles), never tests. |
| R2 | The `ApprovalGateway` / `LifecycleActivation` coupling adds a call from Module 4 into Module 2 | A workflow bug could break onboarding, or the reverse | Same pattern as `LeaveLedger`, already in use for leave approvals. Callback runs in the same transaction. Fallback: Module 2 runs its own HR approval. **The chief decides before WP-2b starts.** |
| R3 | Module 1 port names change after Module 2 codes against them | Rework | Ports in `talent/requires.py` only. One adapter file changes, not the services. Confirm names on day 1. |
| R4 | Migration chain forks when Module 1 and Module 2 merge in parallel | `alembic upgrade head` fails | Each branch merges `main` before generating its revision. WP-2.0 adds `tests/architecture/test_single_alembic_head.py`, which fails on more than one head. |
| R5 | Course logic exists twice: Module 4 `suggest_courses()` and Module 2 `recommend.py` | Two answers for one question | Keep both for the deadline. Document it as technical debt. Later Module 4 can call a Module 2 port. |
| R6 | Role profiles exist twice: `xp_role_requirement` (Module 4) and career steps (Module 2) | Inconsistent gap results between pages | Pages name their source ("against role profile" versus "against career step"). Merge is out of scope. |
| R7 | Candidate and 360 data are sensitive | Privacy complaint, failed review | No candidate login. Provider id absent from 360 responses. CV text never logged or audited. `retain_until` stored; purge job is future work and documented as such. |
| R8 | Fairness of screening and potential rules | Biased advice | Pure functions with no personal inputs, explanation per item, human decision always required, signature tests. |
| R9 | Changing `ta_employee_skill` writes breaks Module 4 tests | Regression in an implemented module | Port contract test, additive columns, full suite per merge, 2d merges second. |
| R10 | Hot files (`container.py`, `api.py`, `navigation.ts`, `router.tsx`) shared with Module 1 work | Merge conflicts | One owner at a time (7.1). Chief merges in a fixed order. |
| R11 | Fixture wording in docs and the catalogue says "synthetic" | Docs contradict code | WP-2f updates every doc listed in the project's definition of done. |
