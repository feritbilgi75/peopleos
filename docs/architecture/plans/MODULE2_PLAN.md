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
- `source` values: `seed`, `assessment`, `certification`.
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
  recruiting/          2.2.1  api, service, policy, screening (pure), models, repository
  lifecycle/           2.2.2  api, service, policy, models, repository
  performance/         2.2.3  api, service, policy, goals (pure), models, repository
  learning/            2.2.4  api, service, policy, recommend (pure), models, repository
  career/              2.2.5  api, service, policy, potential (pure), models, repository
```

Pure files (`screening.py`, `goals.py`, `recommend.py`, `potential.py`, every `policy.py`, `requires.py`) join `DOMAIN_FILES` in `tests/architecture/test_module_boundaries.py`.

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
