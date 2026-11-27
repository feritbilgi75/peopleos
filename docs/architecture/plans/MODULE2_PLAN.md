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
