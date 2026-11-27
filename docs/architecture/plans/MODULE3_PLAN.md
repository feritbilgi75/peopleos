# Module 3 implementation plan: People Analytics & Workforce Intelligence

Source: PDF §3.2.1–3.2.5. Deadline: 11 Dec 2026. Written on 28 Nov 2026.
The instructor asked on 27 Nov 2026 for all four modules to be built.
This plan covers Module 3 only. Modules 1 and 2 have their own plans.

## 1. Current state

Module 3 has no code today. Only architecture documents describe it.

| What exists | Where | Use for Module 3 |
|---|---|---|
| Catalogue entry, prefix `pa_`, k = 5 rule | `docs/architecture/MODULE_CATALOGUE.md`, ADR-004 | Table prefix and privacy rule |
| Requirements `FR-ANALYTICS-301..305` | `docs/requirements/REQUIREMENTS.md` | Status "Architecture only"; to be updated |
| Nav link to an "architecture only" page | `frontend/src/app/navigation.ts` (`/modules/analytics`) | Replace with real pages |
| Core HR port: employees, departments, current pay, leave balances | `backend/app/modules/core_hr/ports.py` | Headcount and cost today |
| Skills port: skills, levels 1–5, courses | `backend/app/modules/talent/ports.py` | Skill supply |
| Role requirements and weighted scoring | `xp_role_requirement`, `experience/decision/scoring.py` | Skill demand; scoring is Module 4 code |
| Minimum group size setting (5) | `app/core/config.py` `survey_min_group_size` | Same rule for analytics |
| Seed: 240 employees, 8 departments, seed 411; `--employees 5000` mode | `backend/app/seed.py` | Demo and load data |

What the data cannot support today:

- No leavers. `hr_employee` has no status or termination date. Turnover and attrition need this.
- No absence history. Only yearly leave balances exist. Absenteeism needs dated absence records.
- No recruiting data. No requisitions or candidates. Recruitment performance needs them.
- No pay history. Only the current salary. Cost trends and "months since last raise" need history.
- No performance data. Productivity indicators need goals or ratings.
- No chart component in the frontend. No chart library in `package.json`.

Modules 1 and 2 must add these data. Section 8 lists the ports Module 3 needs from them.
