# Performance Results

Generated summary: [`benchmarks/results/SUMMARY.md`](../../benchmarks/results/SUMMARY.md) (run 4, 2026-11-24, with Module 4). The earlier run without Module 4 is kept as `SUMMARY-run3-platform-only.md`. To reproduce, run `benchmarks/run_benchmarks.sh 60`. Modules 1–3 were measured separately, on SQLite with one worker (section "Results — Modules 1–3" below; run with `benchmarks/run_benchmarks_m123.sh 60`).

## Setup

| Item | Value |
|---|---|
| Hardware | Apple M2 Pro, 16 GiB RAM (developer laptop) |
| OS | macOS (Darwin 26.3.1) |
| Runtime | Python 3.12.13, FastAPI 0.165.0, SQLAlchemy 2.1.9, uvicorn with 4 worker processes, access log off |
| Database | PostgreSQL 16.16, local, default configuration |
| Dataset | 5,000 fictional employees, 8 departments, compensation + 3 leave balances and synthetic skills each, policy handbook, demo survey (`app.seed --employees 5000`) |
| Load generator | Locust 2.47, headless, **same machine** as server and database |
| Workload (readers) | Each simulated user signs in once, then loops with 0.5–1.5 s think time: `/me` ×3, directory search ×4, profile ×3, `/modules` ×1, departments ×1 (weights) |
| Workload (login) | 20 users repeatedly sign in (scrypt N=2^14) and sign out, 0.5–1.0 s think time |
| Workload (Module 4) | 50 users (4 demo accounts) loop with 0.5–1.5 s think time: Copilot question ×3, own requests ×2, approval inbox ×2 (approvers only), notifications ×2, surveys ×1, policies ×1, **submit a request ×1 (write)**. Copilot and login rate limits raised for the run |
| Duration | 60 s per scenario |
| LLM | Copilot uses the deterministic provider (no model, no network). Its endpoint is a separate row, so its latency is measured apart from ordinary reads (QA-PERF-003). A real LLM would add the provider's latency on top and was **not** measured |

## Results — run 4 (with Module 4)

| Scenario | Endpoint | Requests | Fail | p50 ms | p95 ms | p99 ms |
|---|---|---|---|---|---|---|
| 100 readers | GET /me | 1,440 | 0 | 3 | 5 | 8 |
| 100 readers | GET /directory/employees?q (search, 5,000 rows) | 1,886 | 0 | 9 | 13 | 17 |
| 100 readers | GET /directory/employees/{id} | 1,518 | 0 | 5 | 7 | 10 |
| 100 readers | GET /modules | 500 | 0 | 3 | 5 | 7 |
| 100 readers | GET /directory/departments | 490 | 0 | 4 | 6 | 9 |
| 50 readers | all measured endpoints | 2,907 | 0 | 4–11 | 6–16 | 9–20 |
| 10 readers | all measured endpoints | 582 | 0 | 8–18 | 11–25 | 12–27 |
| 20 login users | POST /auth/login | 1,493 | 0 | 36 | 65 | 110 |
| 20 login users | POST /auth/logout | 1,493 | 0 | 4 | 5 | 6 |
| 50 Module 4 users | POST /copilot/ask (deterministic) | 725 | 0 | 11 | 17 | 48 |
| 50 Module 4 users | POST /workflows/requests (write: instance, task, history, audit, outbox) | 237 | 0 | 12 | 18 | 38 |
| 50 Module 4 users | GET /workflows/inbox | 353 | 0 | 14 | 44 | 61 |
| 50 Module 4 users | GET /workflows/requests/mine | 494 | 0 | 14 | 22 | 31 |
| 50 Module 4 users | GET /notifications | 501 | 0 | 5 | 8 | 35 |
| 50 Module 4 users | GET /engagement/surveys | 244 | 0 | 6 | 10 | 59 |
| 50 Module 4 users | GET /policies | 264 | 0 | 5 | 8 | 13 |

Throughput was about 102 requests/s at 100 readers and about 49 at 50 Module 4 users. Each simulated user waits about 1 s between requests, so the number of users sets the throughput. The test did not push the server to its limit. The maximum throughput was not measured.

The "All requests (incl. setup)" rows in the summary show a higher p99 (73–230 ms). They include the one-time sign-in of every user while the test ramps up. Many scrypt hashes run at the same time then.

The inbox is the slowest Module 4 read (p95 44 ms). It grows during the run, because every write task adds a pending request for the approver accounts. To build each row, the inbox runs a separate database query. This is called the N+1 pattern: one query for the list, plus one more query for every row. The result is well inside the target. The inbox would be the first thing to optimise. The fix is to join the definitions and the current task in one query.

The worker process was not running during the benchmark. So the test did not measure outbox delivery throughput. The outbox only collected events.

## Against the targets

| Target | Result | Verdict |
|---|---|---|
| QA-PERF-001: p95 < 300 ms for ordinary non-LLM reads at 100 concurrent users | p95 5–13 ms per endpoint, 0 errors | **Met** under this setup |
| QA-PERF-001 applied to Module 4 endpoints at 50 users | p95 8–44 ms, 0 errors | **Met** under this setup (50, not 100, users) |
| QA-PERF-003: Copilot latency measured separately | p95 17 ms with the deterministic provider | Measured; an external LLM would dominate and is not measured |
| QAS-PERF-2: sign-in p95 < 800 ms at 20 concurrent users | p95 65 ms | **Met** |
| Error rate < 1 % | 0 failures in all 15,497 requests of run 4 (incl. setup) | **Met** |

## What the benchmark found

The first run (kept as `SUMMARY-run1-before-commit-fix.md`) had one failure. A `GET` right after a successful sign-in returned 401. The cause was the default dependency scope in FastAPI. It committed the database transaction after it sent the response, so the session row was not yet visible. The fix is a function-scoped DB dependency. A regression test covers it (`tests/reliability/test_commit_before_response.py`). Runs 2, 3 and 4 had zero failures.

Run 3 also includes the fixes from the independent audit: a row lock on sign-in and handling of 500 errors in the middleware. Its sign-in p95 (71 ms) is higher than in run 2 (47 ms). The row lock and noise on a shared laptop are plausible causes. This was not investigated further.

## Results — Modules 1–3 (run 5, 2026-12-10, SQLite, one worker)

Run 4 above covers sign-in and Module 4 on PostgreSQL with four workers. It did not cover Modules 1–3 (`core_hr`, `talent`, `analytics`). Run 5 measures their typical, read-heavy endpoints with the same method: Locust headless, 60 s per scenario, think time 0.5–1.5 s, 10, 50 and 100 users. It adds a one-user run as an unloaded baseline. **It is not comparable with run 4**, because the database and the worker count are different.

### Setup of run 5

| Item | Value |
|---|---|
| Hardware | Intel Core Ultra 9 185H, 31 GiB RAM (Windows laptop) |
| OS | Windows 11 |
| Runtime | Python 3.12.10, FastAPI 0.165.0, SQLAlchemy 2.1.9, uvicorn with **1 worker process**, access log off |
| Database | **SQLite file**, temporary, new for this run (`seed --reset --history`), deleted afterwards. SQLAlchemy's default pool for a SQLite file is 5 connections plus 10 overflow |
| Dataset | 1,218 fictional employees (`--employees 1000` plus the 24-month history, which adds leavers and replacements), 8 departments, 12 monthly payroll runs of about 1,000 payslips each, 98 requisitions, 6 performance cycles, 1 saved forecast, 2 saved scenarios. **Not** 5,000 employees |
| Load generator | Locust 2.47, headless, **same machine** as server and database |
| Accounts | Fictional demo accounts: employee (Ayla), manager (Mert), HR specialist (Selin), HR admin (Deniz). Each simulated user signs in once and reads only what its role may read; other endpoints return 403 and would measure nothing |
| Module 1 mix | 60 % employees: `/hr/me` ×3, weekly timesheet ×3, directory search ×2, payslips ×1, **write ×1**. 20 % managers: team ×3, team timesheets ×2, `/hr/me` ×2, directory ×2, timesheet ×1. 20 % HR admin: directory ×4, payroll run detail ×3, employee record ×2, run list ×1, org tree ×1 |
| Module 2 mix | 50 % employees: course catalogue ×4, goal tree ×3, internal openings ×2, skill gaps ×1. 25 % managers: requisitions ×3, goal tree ×3, courses ×2, team learning ×2, **write ×1**. 25 % HR specialist: requisitions ×3, candidates ×3, requisition pipeline ×2, courses ×2, goal tree ×2 |
| Module 3 mix | 40 % managers: indicators ×4, skill gaps ×2, skill supply ×2. 40 % HR specialist and 20 % HR admin: indicators, forecast list and detail, attrition summary (HR admin also attrition scores), skill gaps, scenario list, **simulation ×1**. Employees have no Module 3 read access (403), so they are not in the mix |
| Writes | At most about one request in ten. Module 1: own personal data, unchanged values (audit row). Module 2: one private feedback note per call. Module 3: scenario simulation, which computes a plan and stores nothing. No payroll, hiring or approval writes |
| Duration | 60 s per scenario. Spawn rate: 1 and 10 users at once, 50 and 100 users at users/2 per second. `_100slow` repeats 100 users at 5 per second (20 s ramp) |

### Table, as in `benchmarks/results/SUMMARY.md`

Scenario names: `m1`, `m2`, `m3` are Modules 1, 2 and 3. The number is the user count. `_100slow` is the slow-ramp repeat. "All requests (incl. setup)" includes sign-in and the lookups each user does once at the start; its failures count those too. Rows are the same as in SUMMARY.md, number for number.

| Scenario | Endpoint | Requests | Failures | RPS | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|---|---|---|
| m1_1 | GET /directory/employees?q | 16 | 0 | 0.3 | 21 | 78 | 78 | 78 |
| m1_1 | GET /hr/employees/{id} | 5 | 0 | 0.1 | 14 | 19 | 19 | 19 |
| m1_1 | GET /hr/org/tree | 3 | 0 | 0.1 | 22 | 24 | 24 | 24 |
| m1_1 | GET /hr/payroll/runs | 10 | 0 | 0.2 | 14 | 18 | 18 | 18 |
| m1_1 | GET /hr/payroll/runs/{id} | 16 | 0 | 0.3 | 98 | 370 | 370 | 374 |
| m1_1 | All requests (incl. setup) | 54 | 0 | 1.0 | 22 | 370 | 800 | 799 |
| m1_10 | GET /directory/employees?q | 141 | 0 | 2.5 | 25 | 140 | 340 | 361 |
| m1_10 | GET /hr/employees/{id} | 38 | 0 | 0.7 | 16 | 56 | 97 | 97 |
| m1_10 | GET /hr/me | 85 | 0 | 1.5 | 43 | 200 | 330 | 328 |
| m1_10 | GET /hr/org/tree | 22 | 0 | 0.4 | 20 | 44 | 49 | 49 |
| m1_10 | GET /hr/payroll/payslips/me | 14 | 0 | 0.2 | 15 | 33 | 33 | 33 |
| m1_10 | GET /hr/payroll/runs | 23 | 0 | 0.4 | 17 | 46 | 230 | 227 |
| m1_10 | GET /hr/payroll/runs/{id} | 60 | 0 | 1.0 | 120 | 430 | 550 | 546 |
| m1_10 | GET /hr/team | 37 | 0 | 0.6 | 44 | 230 | 270 | 273 |
| m1_10 | GET /hr/time/team | 34 | 0 | 0.6 | 24 | 120 | 240 | 243 |
| m1_10 | GET /hr/time/timesheets/{id} (week) | 62 | 0 | 1.1 | 21 | 70 | 340 | 345 |
| m1_10 | PATCH /hr/me/personal (write) | 21 | 0 | 0.4 | 18 | 84 | 340 | 345 |
| m1_10 | All requests (incl. setup) | 571 | 0 | 9.9 | 31 | 330 | 500 | 680 |
| m1_50 | GET /directory/employees?q | 547 | 0 | 9.3 | 44 | 350 | 840 | 980 |
| m1_50 | GET /hr/employees/{id} | 50 | 0 | 0.8 | 29 | 150 | 230 | 233 |
| m1_50 | GET /hr/me | 594 | 0 | 10.1 | 75 | 440 | 810 | 1363 |
| m1_50 | GET /hr/org/tree | 16 | 0 | 0.3 | 92 | 440 | 440 | 444 |
| m1_50 | GET /hr/payroll/payslips/me | 148 | 0 | 2.5 | 39 | 360 | 880 | 940 |
| m1_50 | GET /hr/payroll/runs | 20 | 0 | 0.3 | 55 | 260 | 260 | 255 |
| m1_50 | GET /hr/payroll/runs/{id} | 61 | 0 | 1.0 | 220 | 990 | 1600 | 1588 |
| m1_50 | GET /hr/team | 193 | 0 | 3.3 | 74 | 900 | 1200 | 1257 |
| m1_50 | GET /hr/time/team | 155 | 0 | 2.6 | 57 | 500 | 790 | 851 |
| m1_50 | GET /hr/time/timesheets/{id} (week) | 522 | 0 | 8.9 | 34 | 310 | 610 | 1031 |
| m1_50 | PATCH /hr/me/personal (write) | 164 | 0 | 2.8 | 35 | 370 | 580 | 697 |
| m1_50 | All requests (incl. setup) | 2625 | 0 | 44.6 | 56 | 840 | 1300 | 1989 |
| m1_100 | All requests (incl. setup) | 59 | 39 | 1.0 | 41000 | 57000 | 57000 | 57058 |
| m1_100slow | All requests (incl. setup) | 100 | 13 | 2.4 | 32000 | 40000 | 40000 | 40059 |
| m2_1 | GET /talent/learning/courses | 13 | 0 | 0.2 | 16 | 160 | 160 | 158 |
| m2_1 | GET /talent/performance/goals/tree | 7 | 0 | 0.1 | 79 | 280 | 280 | 279 |
| m2_1 | GET /talent/recruiting/candidates | 12 | 0 | 0.2 | 17 | 28 | 28 | 28 |
| m2_1 | GET /talent/recruiting/requisitions | 5 | 0 | 0.1 | 33 | 44 | 44 | 44 |
| m2_1 | GET /talent/recruiting/requisitions/{id}/pipeline | 18 | 0 | 0.3 | 29 | 120 | 120 | 119 |
| m2_1 | All requests (incl. setup) | 60 | 0 | 1.0 | 28 | 160 | 460 | 461 |
| m2_10 | GET /talent/career/openings | 26 | 0 | 0.4 | 49 | 230 | 800 | 803 |
| m2_10 | GET /talent/learning/courses | 129 | 0 | 2.2 | 47 | 390 | 530 | 546 |
| m2_10 | GET /talent/learning/employees/{id}/gaps | 17 | 0 | 0.3 | 19 | 290 | 290 | 288 |
| m2_10 | GET /talent/learning/team | 19 | 0 | 0.3 | 230 | 650 | 650 | 649 |
| m2_10 | GET /talent/performance/goals/tree | 129 | 0 | 2.2 | 170 | 1100 | 1500 | 1566 |
| m2_10 | GET /talent/recruiting/candidates | 40 | 0 | 0.7 | 44 | 310 | 440 | 442 |
| m2_10 | GET /talent/recruiting/requisitions | 84 | 0 | 1.4 | 68 | 440 | 720 | 725 |
| m2_10 | GET /talent/recruiting/requisitions/{id}/pipeline | 40 | 0 | 0.7 | 64 | 370 | 420 | 424 |
| m2_10 | POST /talent/performance/feedback/notes (write) | 12 | 0 | 0.2 | 54 | 460 | 460 | 456 |
| m2_10 | All requests (incl. setup) | 546 | 0 | 9.3 | 84 | 730 | 1200 | 1566 |
| m2_50 | GET /talent/career/openings | 49 | 0 | 0.8 | 1700 | 5300 | 6400 | 6377 |
| m2_50 | GET /talent/learning/courses | 164 | 0 | 2.8 | 2700 | 5300 | 7900 | 8337 |
| m2_50 | GET /talent/learning/employees/{id}/gaps | 17 | 0 | 0.3 | 1300 | 8200 | 8200 | 8164 |
| m2_50 | GET /talent/learning/team | 35 | 0 | 0.6 | 3400 | 6400 | 9100 | 9073 |
| m2_50 | GET /talent/performance/goals/tree | 146 | 0 | 2.5 | 6000 | 11000 | 12000 | 12396 |
| m2_50 | GET /talent/recruiting/candidates | 14 | 0 | 0.2 | 3800 | 8000 | 8000 | 7977 |
| m2_50 | GET /talent/recruiting/requisitions | 61 | 0 | 1.0 | 3600 | 6700 | 12000 | 11564 |
| m2_50 | GET /talent/recruiting/requisitions/{id}/pipeline | 10 | 0 | 0.2 | 3700 | 6300 | 6300 | 6282 |
| m2_50 | POST /talent/performance/feedback/notes (write) | 22 | 0 | 0.4 | 3200 | 6300 | 7700 | 7687 |
| m2_50 | All requests (incl. setup) | 768 | 0 | 13.1 | 2200 | 7900 | 12000 | 12396 |
| m2_100 | GET /talent/career/openings | 7 | 0 | 0.2 | 2100 | 2600 | 2600 | 2592 |
| m2_100 | GET /talent/learning/courses | 6 | 0 | 0.1 | 2100 | 2900 | 2900 | 2879 |
| m2_100 | GET /talent/learning/employees/{id}/gaps | 6 | 0 | 0.1 | 2100 | 2100 | 2100 | 2098 |
| m2_100 | GET /talent/performance/goals/tree | 2 | 0 | 0.0 | 5300 | 5300 | 5300 | 5276 |
| m2_100 | GET /talent/recruiting/candidates | 2 | 0 | 0.0 | 2000 | 2000 | 2000 | 2022 |
| m2_100 | GET /talent/recruiting/requisitions | 1 | 0 | 0.0 | 290 | 290 | 290 | 294 |
| m2_100 | GET /talent/recruiting/requisitions/{id}/pipeline | 1 | 0 | 0.0 | 1200 | 1200 | 1200 | 1187 |
| m2_100 | All requests (incl. setup) | 342 | 40 | 8.4 | 1700 | 32000 | 32000 | 32431 |
| m2_100slow | All requests (incl. setup) | 13 | 13 | 0.3 | 40000 | 41000 | 41000 | 41321 |
| m3_1 | GET /analytics/attrition/summary | 2 | 0 | 0.0 | 94 | 94 | 94 | 94 |
| m3_1 | GET /analytics/forecasts | 6 | 0 | 0.1 | 15 | 18 | 18 | 18 |
| m3_1 | GET /analytics/forecasts/{id} | 4 | 0 | 0.1 | 16 | 17 | 17 | 17 |
| m3_1 | GET /analytics/indicators | 12 | 0 | 0.2 | 1600 | 1900 | 1900 | 1932 |
| m3_1 | GET /analytics/scenarios | 6 | 0 | 0.1 | 18 | 21 | 21 | 21 |
| m3_1 | GET /analytics/skills/gaps | 5 | 0 | 0.1 | 140 | 300 | 300 | 304 |
| m3_1 | POST /analytics/scenarios/simulate (compute, no write) | 2 | 0 | 0.0 | 520 | 520 | 520 | 516 |
| m3_1 | All requests (incl. setup) | 42 | 0 | 0.7 | 120 | 1600 | 1900 | 1932 |
| m3_10 | GET /analytics/attrition/scores | 3 | 0 | 0.1 | 5100 | 5600 | 5600 | 5576 |
| m3_10 | GET /analytics/attrition/summary | 7 | 0 | 0.1 | 4300 | 8100 | 8100 | 8099 |
| m3_10 | GET /analytics/forecasts | 2 | 0 | 0.0 | 180 | 180 | 180 | 178 |
| m3_10 | GET /analytics/forecasts/{id} | 8 | 0 | 0.1 | 53 | 320 | 320 | 322 |
| m3_10 | GET /analytics/indicators | 15 | 0 | 0.3 | 23000 | 30000 | 30000 | 30345 |
| m3_10 | GET /analytics/scenarios | 9 | 0 | 0.2 | 210 | 2000 | 2000 | 2048 |
| m3_10 | GET /analytics/skills/gaps | 17 | 0 | 0.3 | 2800 | 5500 | 5500 | 5493 |
| m3_10 | GET /analytics/skills/supply | 7 | 0 | 0.1 | 1900 | 2300 | 2300 | 2307 |
| m3_10 | POST /analytics/scenarios/simulate (compute, no write) | 2 | 0 | 0.0 | 7400 | 7400 | 7400 | 7411 |
| m3_10 | All requests (incl. setup) | 116 | 0 | 2.0 | 460 | 24000 | 27000 | 30345 |
| m3_50 | GET /analytics/attrition/scores | 1 | 0 | 0.0 | 34000 | 34000 | 34000 | 33677 |
| m3_50 | GET /analytics/attrition/summary | 4 | 0 | 0.1 | 28000 | 33000 | 33000 | 33298 |
| m3_50 | GET /analytics/forecasts | 5 | 0 | 0.1 | 13000 | 32000 | 32000 | 31605 |
| m3_50 | GET /analytics/forecasts/{id} | 3 | 0 | 0.1 | 14000 | 24000 | 24000 | 23557 |
| m3_50 | GET /analytics/indicators | 13 | 1 | 0.2 | 32000 | 44000 | 44000 | 44266 |
| m3_50 | GET /analytics/scenarios | 9 | 2 | 0.2 | 15000 | 32000 | 32000 | 32123 |
| m3_50 | GET /analytics/skills/gaps | 9 | 1 | 0.2 | 29000 | 32000 | 32000 | 31506 |
| m3_50 | GET /analytics/skills/supply | 7 | 0 | 0.1 | 9000 | 29000 | 29000 | 28744 |
| m3_50 | POST /analytics/scenarios/simulate (compute, no write) | 2 | 0 | 0.0 | 15000 | 15000 | 15000 | 15440 |
| m3_50 | All requests (incl. setup) | 284 | 5 | 4.9 | 1100 | 31000 | 39000 | 44266 |
| m3_100 | All requests (incl. setup) | 100 | 27 | 2.4 | 39000 | 40000 | 40000 | 40488 |
| m3_100slow | GET /analytics/forecasts | 1 | 0 | 0.0 | 30000 | 30000 | 30000 | 30227 |
| m3_100slow | GET /analytics/indicators | 1 | 0 | 0.0 | 31000 | 31000 | 31000 | 30513 |
| m3_100slow | GET /analytics/skills/supply | 2 | 2 | 0.0 | 31000 | 31000 | 31000 | 31133 |
| m3_100slow | POST /analytics/scenarios/simulate (compute, no write) | 1 | 0 | 0.0 | 30000 | 30000 | 30000 | 29971 |
| m3_100slow | All requests (incl. setup) | 234 | 20 | 5.4 | 1200 | 30000 | 31000 | 31492 |

### Reading the table

- **One user (unloaded).** One user plays one random role, so the baseline shows only that role's endpoints (the sample is small, 2–18 requests per row). Every row has p95 at or below 370 ms except the simulation (p95 520 ms, 2 requests) and the dashboard: `GET /analytics/indicators` took p50 1,600 ms and p95 1,900 ms with nobody else on the server, at 1,218 employees. Payroll run detail (`/hr/payroll/runs/{id}`, about 207 KB of JSON for roughly 1,000 payslips) is the slowest Module 1 read (p50 98 ms, p95 370 ms).
- **10 users.** Module 1 is fine: 0 failures, p95 33–430 ms, only the payroll run detail above 300 ms. Module 2 is slower: 0 failures, p95 230–1,100 ms (goal tree 1,100 ms). Module 3 is already overloaded: p50 23,000 ms for the dashboard, 4,300 ms for the attrition summary, 7,400 ms for the simulation. 0 failures, but a user waits many seconds.
- **50 users.** Module 1 still answers: 0 failures, p95 150–990 ms, p99 up to 1,600 ms, 44.6 requests/s in total. Module 2 is overloaded: p50 1,300–6,000 ms, p95 5,300–11,000 ms, 0 failures. Module 3 is overloaded and fails: 5 of 284 requests failed (1.8 %), p50 9,000–34,000 ms. An earlier full run of the same scenarios (not kept) was clearly slower for Module 1 at 50 users: p95 up to 2,100 ms and 11,000 ms for the payroll run detail, still 0 failures. The 50-user numbers vary a lot from run to run on this laptop.
- **100 users.** The server did not carry this load. Almost no user finished the sign-in phase in 60 s. In Module 1, 39 of 59 requests failed and the median was 41,000 ms. In Module 3, 27 of 100 failed. The 100-user runs of Modules 1 and 3 have no endpoint row, because no request after sign-in was completed. In Module 2 only 1–7 requests per endpoint finished (p50 290–5,300 ms) and 40 of 342 failed. The slow-ramp repeat (`_100slow`) did not help: Module 1 had 13 failures in 100 requests, Module 2 had 13 of 13, Module 3 had 20 of 234.
- **Throughput.** The best total was 44.6 requests/s (Module 1, 50 users). Because each user waits about 1 s, the load a user count asks for is far above that at 100 users. The maximum throughput of the setup was not measured on purpose; the table shows where it breaks, not how high it can go.

**Why the failures happen.** All HTTP 500 responses are connection pool timeouts: the server log of the run holds 277 `QueuePool limit of size 5 overflow 10 reached, connection timed out` errors, and each shows as a 500. A request that waits more than 30 s for one of the 15 database connections fails. In the 100-user Module 1 run, 30 sign-ins returned 503 instead. The server maps database `OperationalError` to 503 and does not log the reason. A locked SQLite database (one writer at a time, and every sign-in writes a session row) is likely. This was **not verified**.

**Why it is slow.** The single worker runs all requests in one Python process. The one-user numbers show that some endpoints cost a lot of CPU time on their own (indicators 1,600 ms, simulation 520 ms, payroll run detail 98 ms, attrition summary 94 ms). When many users ask for them, requests queue behind each other. The users do not slow down, so the queue only grows. This explanation follows from the one-user latencies. It was not confirmed with a profiler. No per-process CPU numbers were recorded.

### Against the targets (run 5)

| Target | Result | Verdict |
|---|---|---|
| QA-PERF-001: p95 < 300 ms for ordinary non-LLM reads at 100 concurrent users | At 100 users Modules 1–3 did not get past sign-in on this setup (failures in all three modules, with and without slow ramp). At 50 users, Module 1 p95 was 150–990 ms, Module 2 5,300–11,000 ms and Module 3 15,000–44,000 ms. Even at 10 users, 1 of 11 Module 1 rows, 7 of 9 Module 2 rows and 8 of 9 Module 3 rows were above 300 ms | **Not met** for Modules 1–3 under this setup (SQLite, one worker). Run 4 (PostgreSQL, four workers) shows nothing about these modules |
| QA-PERF-008: `/indicators` p95 < 500 ms at 5,000 employees | Measured at **1,218** employees, not 5,000: p95 1,900 ms with one user (12 requests) | **Not met**, already at about a quarter of the target size. The 5,000-employee case was not measured, as agreed; it would be slower |
| Error rate < 1 % | 0 failures at 1 and 10 users in all modules, and at 50 users in Modules 1 and 2. Failures at 50 users in Module 3 (5 of 284) and at 100 users in all modules | **Not met** at 50 users (Module 3) and 100 users |
| QA-PERF-002: page size cap | Not part of this run | Unchanged |

Nothing was fixed. The slow paths, in order of cost, are the dashboard (`/analytics/indicators`), the skill gap and supply views, the attrition summary and scores, the scenario simulation, and the payroll run detail. A production-like setup (PostgreSQL and four workers, as in run 4) was **not** measured for these modules.

### Limits of run 5

- Not real data size: 1,218 fictional employees, not 5,000, and not a real company.
- One laptop. Locust, server and database share the CPU, and a thermal or background-load effect cannot be ruled out. The table comes from one run of each scenario. An earlier full run with the same scripts, before the one-user and slow-ramp scenarios were added, was not kept; its picture was the same in kind (Module 1 clean at 10 and 50 users, Module 2 slower, Module 3 overloaded, all failing at 100 users), but its 50-user latencies were higher.
- SQLite and one worker are a development configuration. Production would use PostgreSQL. The pool size (5 plus 10) comes from SQLAlchemy's default, because the app sets no pool size for SQLite.
- Setup requests (sign-in, `/hr/me`, directory page, lookups) are not shown as rows, but their failures are in the "All requests" row.
- The one-user rows have 2–18 requests each, and the user has one random role per scenario. Treat them as an indication.
- Module 3 results of 10 and 50 users have few requests per endpoint (1–17), because the server was overloaded. The percentiles of those rows rest on very few samples.
- The Copilot (Module 4) and the outbox worker were not part of this run. The worker was not running.

## Limitations

- One laptop. The load generator, server and database compete for the same CPU. Production numbers would differ.
- The data is synthetic. The Module 4 scenario has one write task in twelve, so it is still mostly reads. Approval decisions and survey responses were not load-tested.
- CPU and memory were not recorded per process, because no profiler was attached.
- The dev e2e suite may have overlapped the seeding phase of the final run. It uses a different database and port.
- These numbers cannot be compared with commercial products. They publish no equivalent figures (see MARKET_COMPARISON.md).
