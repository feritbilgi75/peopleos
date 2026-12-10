# Performance Results

Generated summary: [`benchmarks/results/SUMMARY.md`](../../benchmarks/results/SUMMARY.md) (run 4, 2026-11-24, with Module 4). The earlier run without Module 4 is kept as `SUMMARY-run3-platform-only.md`. To reproduce, run `benchmarks/run_benchmarks.sh 60`. Modules 1–3 were measured separately: on PostgreSQL with four workers (run 6, the target deployment) and on SQLite with one worker (run 5, the worst case). See the two sections "Results — Modules 1–3" below. Both run with `benchmarks/run_benchmarks_m123.sh 60` (`BENCH_BACKEND=postgres` for run 6). After the dashboard speed-up of 10 December, Module 3 was measured again on the same setup (run 7, Module 3 only; `BENCH_MODULES=3 BENCH_PREFIX=pg7_`). Run 7 supersedes the Module 3 rows of run 6.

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

## Results — Modules 1–3, SQLite and one worker (run 5, 2026-12-10, worst case)

Run 4 above covers sign-in and Module 4 on PostgreSQL with four workers. It did not cover Modules 1–3 (`core_hr`, `talent`, `analytics`). Run 5 measures their typical, read-heavy endpoints with the same method: Locust headless, 60 s per scenario, think time 0.5–1.5 s, 10, 50 and 100 users. It adds a one-user run as an unloaded baseline. **It is not comparable with run 4**, because the database and the worker count are different. It is the worst case, not the target deployment: SQLite, one worker and SQLAlchemy's default pool of 5 plus 10 connections. The fair comparison with run 4 is run 6 (PostgreSQL, four workers), which follows this section.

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

### Against the targets (run 5, SQLite, worst case)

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

## Results — Modules 1–3, PostgreSQL and four workers (run 6, 2026-12-10)

> **Module 3 rows of run 6 (`pg_m3_*`) are superseded by run 7** (next section, after the dashboard speed-up of 10 December). Modules 1 and 2 stay as measured here. The Module 3 text and the profile in this section describe the code before the speed-up and are kept as history.

Run 6 repeats run 5 with the deployment of run 4: PostgreSQL 16 and four uvicorn workers. Same scenarios, same accounts, same seed, same Locust settings, same 60 s. Only the database and the worker count changed. It is the fair comparison with run 4 and with the target deployment (ADR-004, ADR-009).

### Setup of run 6

| Item | Value |
|---|---|
| Hardware, OS, runtime | As in run 5: Intel Core Ultra 9 185H, 31 GiB RAM, Windows 11, Python 3.12.10, FastAPI 0.165.0, SQLAlchemy 2.1.9 |
| Database | **PostgreSQL 16.2**, the embedded `pgserver` build (PyPI package `pgserver` 0.1.4), default configuration (so `max_connections` is 100), local, on its own port (54330) with a temporary data directory that the script deletes. It is not the development database. Run 4 used PostgreSQL 16.16 on macOS, also with the default configuration |
| Server | uvicorn with **4 worker processes**, access log off, as in run 4. Each worker uses the application's own pool (20 connections plus 20 overflow, `PEOPLEOS_DB_POOL_SIZE` and `PEOPLEOS_DB_MAX_OVERFLOW` defaults) |
| Dataset | The same as run 5: 1,218 fictional employees (`--employees 1000` plus 24 months of history). **Run 4 used 5,000 employees.** A 5,000-employee run was not made |
| Load generator | Locust 2.47, headless, **same machine** as server and database, same user mix and think time as run 5 |
| Not part of run 6 | The Copilot and the outbox worker (not running) |

### Table, as in `benchmarks/results/SUMMARY.md`

Scenario names have the prefix `pg_`. Otherwise they are read as in run 5. Rows are the same as in SUMMARY.md, number for number.

| Scenario | Endpoint | Requests | Failures | RPS | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|---|---|---|
| pg_m1_1 | GET /directory/employees?q | 11 | 0 | 0.2 | 17 | 36 | 36 | 36 |
| pg_m1_1 | GET /hr/me | 20 | 0 | 0.3 | 35 | 80 | 80 | 80 |
| pg_m1_1 | GET /hr/payroll/payslips/me | 4 | 0 | 0.1 | 18 | 20 | 20 | 20 |
| pg_m1_1 | GET /hr/time/timesheets/{id} (week) | 15 | 0 | 0.3 | 16 | 30 | 30 | 30 |
| pg_m1_1 | PATCH /hr/me/personal (write) | 6 | 0 | 0.1 | 22 | 41 | 41 | 41 |
| pg_m1_1 | All requests (incl. setup) | 59 | 0 | 1.0 | 21 | 80 | 750 | 753 |
| pg_m1_10 | GET /directory/employees?q | 131 | 0 | 2.3 | 19 | 27 | 38 | 39 |
| pg_m1_10 | GET /hr/employees/{id} | 24 | 0 | 0.4 | 15 | 21 | 23 | 23 |
| pg_m1_10 | GET /hr/me | 130 | 0 | 2.2 | 29 | 75 | 97 | 317 |
| pg_m1_10 | GET /hr/org/tree | 6 | 0 | 0.1 | 18 | 20 | 20 | 20 |
| pg_m1_10 | GET /hr/payroll/payslips/me | 49 | 0 | 0.8 | 15 | 44 | 260 | 261 |
| pg_m1_10 | GET /hr/payroll/runs | 11 | 0 | 0.2 | 14 | 22 | 22 | 22 |
| pg_m1_10 | GET /hr/payroll/runs/{id} | 35 | 0 | 0.6 | 72 | 320 | 320 | 321 |
| pg_m1_10 | GET /hr/team | 14 | 0 | 0.2 | 34 | 53 | 53 | 53 |
| pg_m1_10 | GET /hr/time/team | 17 | 0 | 0.3 | 21 | 25 | 25 | 25 |
| pg_m1_10 | GET /hr/time/timesheets/{id} (week) | 119 | 0 | 2.1 | 17 | 23 | 36 | 61 |
| pg_m1_10 | PATCH /hr/me/personal (write) | 29 | 0 | 0.5 | 17 | 24 | 28 | 28 |
| pg_m1_10 | All requests (incl. setup) | 597 | 0 | 10.3 | 19 | 82 | 450 | 1035 |
| pg_m1_50 | GET /directory/employees?q | 674 | 0 | 11.6 | 21 | 66 | 300 | 395 |
| pg_m1_50 | GET /hr/employees/{id} | 113 | 0 | 1.9 | 16 | 55 | 79 | 272 |
| pg_m1_50 | GET /hr/me | 556 | 0 | 9.6 | 35 | 110 | 310 | 428 |
| pg_m1_50 | GET /hr/org/tree | 62 | 0 | 1.1 | 19 | 44 | 93 | 93 |
| pg_m1_50 | GET /hr/payroll/payslips/me | 150 | 0 | 2.6 | 17 | 62 | 250 | 373 |
| pg_m1_50 | GET /hr/payroll/runs | 60 | 0 | 1.0 | 17 | 75 | 160 | 160 |
| pg_m1_50 | GET /hr/payroll/runs/{id} | 180 | 0 | 3.1 | 92 | 370 | 420 | 447 |
| pg_m1_50 | GET /hr/team | 169 | 0 | 2.9 | 42 | 100 | 140 | 353 |
| pg_m1_50 | GET /hr/time/team | 107 | 0 | 1.8 | 26 | 72 | 100 | 153 |
| pg_m1_50 | GET /hr/time/timesheets/{id} (week) | 491 | 0 | 8.5 | 20 | 69 | 230 | 312 |
| pg_m1_50 | PATCH /hr/me/personal (write) | 156 | 0 | 2.7 | 19 | 66 | 180 | 258 |
| pg_m1_50 | All requests (incl. setup) | 2880 | 0 | 49.6 | 27 | 140 | 670 | 2547 |
| pg_m1_100 | GET /directory/employees?q | 1035 | 0 | 18.0 | 33 | 200 | 360 | 490 |
| pg_m1_100 | GET /hr/employees/{id} | 116 | 0 | 2.0 | 29 | 160 | 420 | 588 |
| pg_m1_100 | GET /hr/me | 1024 | 0 | 17.9 | 54 | 280 | 520 | 758 |
| pg_m1_100 | GET /hr/org/tree | 66 | 0 | 1.2 | 33 | 210 | 580 | 581 |
| pg_m1_100 | GET /hr/payroll/payslips/me | 262 | 0 | 4.6 | 27 | 200 | 450 | 532 |
| pg_m1_100 | GET /hr/payroll/runs | 59 | 0 | 1.0 | 22 | 130 | 480 | 481 |
| pg_m1_100 | GET /hr/payroll/runs/{id} | 179 | 1 | 3.1 | 120 | 500 | 630 | 723 |
| pg_m1_100 | GET /hr/team | 309 | 0 | 5.4 | 61 | 310 | 540 | 649 |
| pg_m1_100 | GET /hr/time/team | 204 | 0 | 3.6 | 36 | 170 | 350 | 509 |
| pg_m1_100 | GET /hr/time/timesheets/{id} (week) | 935 | 0 | 16.3 | 31 | 200 | 400 | 619 |
| pg_m1_100 | PATCH /hr/me/personal (write) | 262 | 0 | 4.6 | 32 | 290 | 470 | 591 |
| pg_m1_100 | All requests (incl. setup) | 4743 | 13 | 82.7 | 43 | 330 | 2100 | 6985 |
| pg_m1_100slow | GET /directory/employees?q | 1020 | 0 | 17.8 | 27 | 180 | 490 | 1278 |
| pg_m1_100slow | GET /hr/employees/{id} | 113 | 0 | 2.0 | 21 | 100 | 310 | 354 |
| pg_m1_100slow | GET /hr/me | 1036 | 0 | 18.1 | 42 | 170 | 450 | 1558 |
| pg_m1_100slow | GET /hr/org/tree | 54 | 0 | 0.9 | 26 | 350 | 360 | 361 |
| pg_m1_100slow | GET /hr/payroll/payslips/me | 278 | 0 | 4.8 | 23 | 160 | 400 | 802 |
| pg_m1_100slow | GET /hr/payroll/runs | 61 | 0 | 1.1 | 23 | 110 | 220 | 221 |
| pg_m1_100slow | GET /hr/payroll/runs/{id} | 207 | 0 | 3.6 | 110 | 460 | 990 | 1580 |
| pg_m1_100slow | GET /hr/team | 251 | 0 | 4.4 | 46 | 160 | 450 | 1103 |
| pg_m1_100slow | GET /hr/time/team | 173 | 0 | 3.0 | 32 | 170 | 1300 | 1517 |
| pg_m1_100slow | GET /hr/time/timesheets/{id} (week) | 944 | 0 | 16.5 | 27 | 300 | 490 | 1349 |
| pg_m1_100slow | PATCH /hr/me/personal (write) | 305 | 0 | 5.3 | 28 | 350 | 900 | 1559 |
| pg_m1_100slow | All requests (incl. setup) | 4759 | 0 | 83.0 | 35 | 300 | 800 | 3715 |
| pg_m2_1 | GET /talent/learning/courses | 8 | 0 | 0.1 | 27 | 310 | 310 | 311 |
| pg_m2_1 | GET /talent/learning/team | 13 | 0 | 0.2 | 92 | 120 | 120 | 116 |
| pg_m2_1 | GET /talent/performance/goals/tree | 11 | 0 | 0.2 | 83 | 250 | 250 | 255 |
| pg_m2_1 | GET /talent/recruiting/requisitions | 17 | 0 | 0.3 | 29 | 34 | 34 | 34 |
| pg_m2_1 | POST /talent/performance/feedback/notes (write) | 1 | 0 | 0.0 | 43 | 43 | 43 | 43 |
| pg_m2_1 | All requests (incl. setup) | 56 | 0 | 1.0 | 57 | 510 | 1000 | 998 |
| pg_m2_10 | GET /talent/career/openings | 34 | 0 | 0.6 | 28 | 170 | 220 | 220 |
| pg_m2_10 | GET /talent/learning/courses | 134 | 0 | 2.3 | 20 | 71 | 320 | 442 |
| pg_m2_10 | GET /talent/learning/employees/{id}/gaps | 14 | 0 | 0.2 | 17 | 190 | 190 | 185 |
| pg_m2_10 | GET /talent/learning/team | 18 | 0 | 0.3 | 79 | 110 | 110 | 115 |
| pg_m2_10 | GET /talent/performance/goals/tree | 126 | 0 | 2.2 | 71 | 370 | 450 | 473 |
| pg_m2_10 | GET /talent/recruiting/candidates | 65 | 0 | 1.1 | 19 | 39 | 210 | 206 |
| pg_m2_10 | GET /talent/recruiting/requisitions | 89 | 0 | 1.5 | 36 | 65 | 400 | 397 |
| pg_m2_10 | GET /talent/recruiting/requisitions/{id}/pipeline | 47 | 0 | 0.8 | 38 | 100 | 450 | 451 |
| pg_m2_10 | POST /talent/performance/feedback/notes (write) | 9 | 0 | 0.2 | 32 | 40 | 40 | 40 |
| pg_m2_10 | All requests (incl. setup) | 585 | 0 | 10.1 | 35 | 210 | 510 | 816 |
| pg_m2_50 | GET /talent/career/openings | 253 | 0 | 4.3 | 42 | 620 | 780 | 1210 |
| pg_m2_50 | GET /talent/learning/courses | 735 | 0 | 12.5 | 30 | 410 | 630 | 748 |
| pg_m2_50 | GET /talent/learning/employees/{id}/gaps | 134 | 0 | 2.3 | 28 | 390 | 550 | 589 |
| pg_m2_50 | GET /talent/learning/team | 151 | 0 | 2.6 | 130 | 710 | 870 | 912 |
| pg_m2_50 | GET /talent/performance/goals/tree | 668 | 0 | 11.4 | 97 | 610 | 770 | 1289 |
| pg_m2_50 | GET /talent/recruiting/candidates | 130 | 0 | 2.2 | 29 | 390 | 610 | 1013 |
| pg_m2_50 | GET /talent/recruiting/requisitions | 316 | 0 | 5.4 | 42 | 460 | 600 | 728 |
| pg_m2_50 | GET /talent/recruiting/requisitions/{id}/pipeline | 58 | 0 | 1.0 | 74 | 480 | 700 | 696 |
| pg_m2_50 | POST /talent/performance/feedback/notes (write) | 60 | 0 | 1.0 | 47 | 610 | 770 | 769 |
| pg_m2_50 | All requests (incl. setup) | 2745 | 0 | 46.8 | 73 | 580 | 990 | 2561 |
| pg_m2_100 | GET /talent/career/openings | 416 | 0 | 7.1 | 300 | 1100 | 1300 | 1630 |
| pg_m2_100 | GET /talent/learning/courses | 1137 | 0 | 19.4 | 210 | 910 | 1100 | 1564 |
| pg_m2_100 | GET /talent/learning/employees/{id}/gaps | 218 | 0 | 3.7 | 190 | 850 | 1100 | 1264 |
| pg_m2_100 | GET /talent/learning/team | 158 | 0 | 2.7 | 440 | 1400 | 1600 | 1746 |
| pg_m2_100 | GET /talent/performance/goals/tree | 1057 | 0 | 18.1 | 420 | 1100 | 1400 | 1800 |
| pg_m2_100 | GET /talent/recruiting/candidates | 229 | 0 | 3.9 | 180 | 760 | 980 | 1230 |
| pg_m2_100 | GET /talent/recruiting/requisitions | 464 | 0 | 7.9 | 240 | 940 | 1200 | 1264 |
| pg_m2_100 | GET /talent/recruiting/requisitions/{id}/pipeline | 151 | 0 | 2.6 | 340 | 1200 | 1300 | 1801 |
| pg_m2_100 | POST /talent/performance/feedback/notes (write) | 97 | 0 | 1.7 | 370 | 1100 | 1200 | 1202 |
| pg_m2_100 | All requests (incl. setup) | 4395 | 0 | 75.1 | 260 | 1100 | 2600 | 10180 |
| pg_m2_100slow | GET /talent/career/openings | 410 | 0 | 7.0 | 190 | 980 | 1300 | 1411 |
| pg_m2_100slow | GET /talent/learning/courses | 1086 | 0 | 18.5 | 140 | 840 | 1100 | 1269 |
| pg_m2_100slow | GET /talent/learning/employees/{id}/gaps | 201 | 0 | 3.4 | 110 | 720 | 890 | 1137 |
| pg_m2_100slow | GET /talent/learning/team | 117 | 0 | 2.0 | 400 | 1300 | 1400 | 1440 |
| pg_m2_100slow | GET /talent/performance/goals/tree | 914 | 0 | 15.6 | 330 | 1000 | 1300 | 1449 |
| pg_m2_100slow | GET /talent/recruiting/candidates | 234 | 0 | 4.0 | 130 | 880 | 1000 | 1306 |
| pg_m2_100slow | GET /talent/recruiting/requisitions | 423 | 0 | 7.2 | 230 | 980 | 1200 | 1308 |
| pg_m2_100slow | GET /talent/recruiting/requisitions/{id}/pipeline | 171 | 0 | 2.9 | 190 | 1000 | 1200 | 1215 |
| pg_m2_100slow | POST /talent/performance/feedback/notes (write) | 50 | 0 | 0.9 | 140 | 920 | 1100 | 1053 |
| pg_m2_100slow | All requests (incl. setup) | 4067 | 0 | 69.2 | 170 | 960 | 1200 | 1449 |
| pg_m3_1 | GET /analytics/indicators | 18 | 0 | 0.3 | 790 | 1700 | 1700 | 1655 |
| pg_m3_1 | GET /analytics/skills/gaps | 6 | 0 | 0.1 | 56 | 180 | 180 | 181 |
| pg_m3_1 | GET /analytics/skills/supply | 17 | 0 | 0.3 | 51 | 300 | 300 | 303 |
| pg_m3_1 | All requests (incl. setup) | 45 | 0 | 0.8 | 180 | 850 | 1700 | 1655 |
| pg_m3_10 | GET /analytics/attrition/scores | 6 | 0 | 0.1 | 870 | 2000 | 2000 | 2001 |
| pg_m3_10 | GET /analytics/attrition/summary | 30 | 0 | 0.5 | 470 | 1200 | 1200 | 1218 |
| pg_m3_10 | GET /analytics/forecasts | 38 | 0 | 0.6 | 140 | 920 | 960 | 963 |
| pg_m3_10 | GET /analytics/forecasts/{id} | 22 | 0 | 0.4 | 190 | 790 | 880 | 882 |
| pg_m3_10 | GET /analytics/indicators | 94 | 0 | 1.6 | 2200 | 4600 | 5100 | 5139 |
| pg_m3_10 | GET /analytics/scenarios | 25 | 0 | 0.4 | 170 | 670 | 830 | 832 |
| pg_m3_10 | GET /analytics/skills/gaps | 37 | 0 | 0.6 | 280 | 1300 | 1800 | 1795 |
| pg_m3_10 | GET /analytics/skills/supply | 17 | 0 | 0.3 | 74 | 990 | 990 | 988 |
| pg_m3_10 | POST /analytics/scenarios/simulate (compute, no write) | 15 | 0 | 0.3 | 940 | 1600 | 1600 | 1562 |
| pg_m3_10 | All requests (incl. setup) | 332 | 0 | 5.7 | 460 | 3200 | 4800 | 5139 |
| pg_m3_50 | GET /analytics/attrition/scores | 12 | 0 | 0.2 | 4300 | 22000 | 22000 | 22496 |
| pg_m3_50 | GET /analytics/attrition/summary | 31 | 0 | 0.5 | 3200 | 11000 | 13000 | 12901 |
| pg_m3_50 | GET /analytics/forecasts | 30 | 0 | 0.5 | 410 | 6600 | 7000 | 7045 |
| pg_m3_50 | GET /analytics/forecasts/{id} | 29 | 0 | 0.5 | 690 | 4400 | 9100 | 9060 |
| pg_m3_50 | GET /analytics/indicators | 130 | 0 | 2.2 | 6900 | 28000 | 34000 | 36605 |
| pg_m3_50 | GET /analytics/scenarios | 36 | 0 | 0.6 | 1000 | 5400 | 5500 | 5510 |
| pg_m3_50 | GET /analytics/skills/gaps | 75 | 0 | 1.3 | 1300 | 7000 | 12000 | 11521 |
| pg_m3_50 | GET /analytics/skills/supply | 47 | 0 | 0.8 | 1800 | 6900 | 9900 | 9866 |
| pg_m3_50 | POST /analytics/scenarios/simulate (compute, no write) | 14 | 0 | 0.2 | 1900 | 4300 | 4300 | 4280 |
| pg_m3_50 | All requests (incl. setup) | 636 | 0 | 10.8 | 1600 | 11000 | 28000 | 36605 |
| pg_m3_100 | GET /analytics/attrition/scores | 13 | 0 | 0.2 | 8200 | 24000 | 24000 | 24110 |
| pg_m3_100 | GET /analytics/attrition/summary | 36 | 1 | 0.6 | 4600 | 16000 | 16000 | 16107 |
| pg_m3_100 | GET /analytics/forecasts | 50 | 0 | 0.9 | 1600 | 3400 | 4200 | 4206 |
| pg_m3_100 | GET /analytics/forecasts/{id} | 40 | 1 | 0.7 | 1200 | 3200 | 3500 | 3483 |
| pg_m3_100 | GET /analytics/indicators | 122 | 1 | 2.1 | 9900 | 24000 | 27000 | 27622 |
| pg_m3_100 | GET /analytics/scenarios | 45 | 1 | 0.8 | 1800 | 4000 | 4300 | 4297 |
| pg_m3_100 | GET /analytics/skills/gaps | 90 | 1 | 1.6 | 2700 | 4400 | 5500 | 5474 |
| pg_m3_100 | GET /analytics/skills/supply | 30 | 1 | 0.5 | 2700 | 4200 | 4900 | 4921 |
| pg_m3_100 | POST /analytics/scenarios/simulate (compute, no write) | 12 | 1 | 0.2 | 5000 | 6800 | 6800 | 6823 |
| pg_m3_100 | All requests (incl. setup) | 785 | 11 | 13.7 | 1900 | 17000 | 28000 | 53219 |
| pg_m3_100slow | GET /analytics/attrition/scores | 11 | 0 | 0.2 | 11000 | 21000 | 21000 | 20746 |
| pg_m3_100slow | GET /analytics/attrition/summary | 31 | 0 | 0.5 | 7500 | 15000 | 15000 | 15124 |
| pg_m3_100slow | GET /analytics/forecasts | 41 | 1 | 0.7 | 1300 | 2900 | 3000 | 3036 |
| pg_m3_100slow | GET /analytics/forecasts/{id} | 42 | 1 | 0.7 | 1200 | 2300 | 3400 | 3398 |
| pg_m3_100slow | GET /analytics/indicators | 130 | 3 | 2.2 | 8300 | 24000 | 26000 | 27651 |
| pg_m3_100slow | GET /analytics/scenarios | 30 | 0 | 0.5 | 1400 | 3200 | 5200 | 5192 |
| pg_m3_100slow | GET /analytics/skills/gaps | 78 | 0 | 1.3 | 2200 | 4900 | 6400 | 6399 |
| pg_m3_100slow | GET /analytics/skills/supply | 54 | 2 | 0.9 | 1900 | 5300 | 5500 | 5479 |
| pg_m3_100slow | POST /analytics/scenarios/simulate (compute, no write) | 16 | 1 | 0.3 | 3100 | 7500 | 7500 | 7508 |
| pg_m3_100slow | All requests (incl. setup) | 759 | 10 | 12.9 | 1600 | 15000 | 26000 | 45803 |

### Reading the table (run 6)

- **One user (unloaded).** Module 1 and Module 2: p95 20–310 ms (2–20 requests per row; one random role per scenario). Module 3: dashboard p50 790 ms, p95 1,700 ms (18 requests); skill gaps p95 180 ms and skill supply p95 300 ms.
- **10 users.** 0 failures in all three modules. Module 1: p95 20–320 ms, only the payroll run detail is at or above 300 ms. Module 2: p95 39–370 ms, only the goal tree is at or above 300 ms. Module 3: p95 670–4,600 ms for all nine rows; dashboard p50 2,200 ms.
- **50 users.** 0 failures in all three modules. Module 1: p95 44–370 ms, 49.6 requests/s. Module 2: p95 390–710 ms (p50 28–130 ms), 46.8 requests/s. Module 3: p95 4,300–28,000 ms (p50 410–6,900 ms), 10.8 requests/s.
- **100 users.** Module 1: 13 failures in 4,743 requests (0.27 %), p95 130–500 ms, 82.7 requests/s; two of 11 rows are at or above 300 ms (team 310 ms, payroll run detail 500 ms). The slow-ramp repeat had 0 failures, 83.0 requests/s, and four of 11 rows at or above 300 ms (org tree 350, payroll run detail 460, timesheet 300, personal-data write 350). Module 2: 0 failures, p95 760–1,400 ms, 75.1 requests/s (slow ramp: 0 failures, p95 720–1,300 ms, 69.2 requests/s). Module 3: 11 failures in 785 requests (1.4 %), p95 3,200–24,000 ms, 13.7 requests/s (slow ramp: 10 in 759, 1.3 %, p95 2,300–24,000 ms).
- **Throughput of the dashboard is flat.** `GET /analytics/indicators` was served 2.2 times per second at 50 users and 2.1 at 100 users (2.2 with the slow ramp), while its p50 rose from 6,900 ms to 9,900 ms. The four workers are saturated by this one endpoint. With about 1.4 to 1.5 s of CPU per call (see the profile below), four workers can serve at most about 2.7 calls per second, which matches.
- **Compared with run 5 (SQLite, one worker):** Module 1 and Module 2 now carry 100 users (run 5 did not get past sign-in). Module 3 is faster at 10 users (dashboard p50 2,200 ms against 23,000 ms) but still overloaded at 50 and 100 users.

**Why the failures happen.** All 34 failures of run 6 are HTTP 503 (database unavailable). The PostgreSQL log of the run holds 34 `too many clients already` errors, and the server log holds 34 `database_unavailable` events. PostgreSQL's default `max_connections` is 100, and four workers with a pool of 20 plus 20 can ask for up to 160. When many requests are in flight at once (the sign-in burst and the slow Module 3 requests that hold a connection), the limit is reached and PostgreSQL refuses new connections. The count match is verified. That the pool size is the reason is an inference from the numbers (160 against 100); it was not tested with a different `max_connections` or pool size.

### Where the dashboard time goes (profile before the speed-up, not a benchmark)

`GET /analytics/indicators` took p95 1,700 ms with one user on PostgreSQL (and 1,900 ms on SQLite). To see why, the request was run once in-process on the same PostgreSQL seed (1,218 employees), as the HR admin (company-wide scope, 12 months of trend, the default). Nothing in the code was changed. The service method was wrapped at run time to add `cProfile` and a statement counter. The script is not part of the repository. cProfile makes the code about 1.7 times slower, so the shares below are the useful numbers.

- **Time per request without the profiler:** 1.43–1.54 s (5 requests, after one warm-up). The service method took about 1.5 s of that; the rest (sign-in check, JSON of 11.8 KB) is small. One call costs this much CPU even when nobody else uses the server.
- **Database share is small.** 22 SQL statements per request, 0.088 s in total (about 6 %). The statements are bulk loads (a few per data source: spells, absence, pay, requisitions, goals, ratings). The repeated shapes are three goal queries, two employee queries and two review queries, which are one per cycle or per data source, not one per row. **There is no N+1 problem.**
- **The time is Python, not SQL.** Without the profiler `load_facts` takes 1.30 s of the 1.52 s (85 %). In the profiled request (2.7 s) it takes 80 % and the metric evaluation 19 %:
  - `SqlPayrollAggregates.monthly_cost` (`core_hr/payroll/adapters.py`), 0.85 s, 31 %. It loops over every employee for each of 25 months in Python (30,450 iterations, each calling `is_paid_in`, `period_end`, `parse_period` and `calendar.monthrange`, plus 24,721 `latest_effective` lookups). The sum is computed from loaded ORM objects, not by a `GROUP BY`.
  - `SqlPerformanceFacts.ratings` (`talent/performance/adapters.py`), 0.68 s, 25 %. It is called for two released cycles and rebuilds the goal tree and the roll-up of every goal in Python (`person_progress_map` 0.21 s, `node_of` 8,256 calls).
  - `SqlPerformanceRecords.goal_outcomes`, 0.30 s, 11 %, with the same goal roll-up per goal.
  - `SqlAbsenceRecords.monthly_absence` (`core_hr/attendance/adapters.py`), 0.25 s, 9 %.
  - Metric evaluation, 0.51 s, 19 %: `evaluate` is called 156 times (12 metrics, 13 months), and `headcount` runs 507 times, each time scanning all employment spells (0.31 s).
  - SQLAlchemy hydrates 16,085 ORM objects (about 0.23 s) and reads ORM attributes 395,437 times (0.2 s). This is spread over the adapters above.
- **Likely scaling:** the cost grows with the number of employees times the number of months. At 5,000 employees it would be several times higher. This was **not measured**.
- **Not changed, not fixed.** Possible directions, for the lead to decide: compute cost and absence cells in SQL with `GROUP BY`, cache the result per month (the `pa_metric_snapshot` table already stores month-end values), or compute the trend lazily. These are ideas, not tested.

### Against the targets (run 6, PostgreSQL, four workers; Module 3 and QA-PERF-008 superseded by run 7)

| Target | Result | Verdict |
|---|---|---|
| QA-PERF-001: p95 < 300 ms for ordinary non-LLM reads at 100 concurrent users | Module 1: 9 of 11 rows below 300 ms (team 310 ms and payroll run detail 500 ms are not); with the slow ramp 7 of 11. Module 2: 0 of 9 rows (p95 760–1,400 ms). Module 3: 0 of 9 rows (p95 3,200–24,000 ms) | **Partly met for Module 1, not met for Modules 2 and 3** under this setup |
| QA-PERF-001 at 50 users (as in run 4 for Module 4) | Module 1: 10 of 11 rows below 300 ms (payroll run detail 370 ms is not). Module 2: 0 of 9 (p95 390–710 ms). Module 3: 0 of 9 | Partly met for Module 1, not met for Modules 2 and 3 |
| QA-PERF-008: `/indicators` p95 < 500 ms at 5,000 employees | Measured at **1,218** employees, not 5,000: p95 1,700 ms with one user (18 requests); the in-process profile shows 1.4 to 1.5 s per call | **Not met**, already at about a quarter of the target size. Not measured at 5,000; it would be slower |
| Error rate < 1 % | 0 failures at 1, 10 and 50 users in all modules. At 100 users: Module 1 0.27 % (13 of 4,743; 0 with the slow ramp), Module 2 0 %, Module 3 1.4 % (11 of 785) and 1.3 % with the slow ramp | **Met** except Module 3 at 100 users (**not met**) |

Nothing was fixed. The slowest paths, in order, are the dashboard (`/analytics/indicators`), the attrition scores and summary, the scenario simulation, the skill gaps and supply views and the payroll run detail.

### Limits of run 6

- Not real data size: 1,218 fictional employees, not 5,000 as in run 4.
- One laptop. Locust, four workers and PostgreSQL share the CPU. Each scenario was run once, so single numbers can move from run to run (run 5 showed this).
- The PostgreSQL build is the embedded `pgserver` 16.2 on Windows with default settings, not the PostgreSQL 16.16 of run 4 on macOS and not a tuned production server.
- The one-user rows have 1–20 requests each and one random role per scenario. Treat them as an indication.
- The profile is a single in-process run for one role (HR admin, company scope). A manager's dashboard covers a smaller scope and is cheaper. No per-process CPU numbers were recorded during the load runs.

## Results — Module 3 only, PostgreSQL and four workers (run 7, 2026-12-10, after the dashboard speed-up on 10 Dec)

The dashboard (`GET /analytics/indicators`) was made faster and merged into main (main 8639fff). The output is the same; an equivalence test covers it. Run 7 measures Module 3 again on the code of main 8639fff. **Only Module 3 was run.** Modules 1 and 2 stay in run 6. Nothing else changed: PostgreSQL 16.2 (embedded `pgserver`, default configuration, so `max_connections` 100), uvicorn with 4 workers, application pool 20 + 20 per worker, the same 1,218 fictional employees, the same accounts and mix (managers 40 %, HR specialist 40 %, HR admin 20 %), 1, 10, 50 and 100 users plus 100 users with a slow ramp, 60 s, Locust on the same laptop. No other heavy job ran on the machine during the measurement. The run is a single run per scenario.

### Table, as in `benchmarks/results/SUMMARY.md`

Scenario names have the prefix `pg7_`. Rows are the same as in SUMMARY.md, number for number.

| Scenario | Endpoint | Requests | Failures | RPS | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|---|---|---|
| pg7_m3_1 | GET /analytics/indicators | 18 | 0 | 0.3 | 260 | 2100 | 2100 | 2110 |
| pg7_m3_1 | GET /analytics/skills/gaps | 10 | 0 | 0.2 | 59 | 250 | 250 | 252 |
| pg7_m3_1 | GET /analytics/skills/supply | 12 | 0 | 0.2 | 68 | 320 | 320 | 315 |
| pg7_m3_1 | All requests (incl. setup) | 44 | 0 | 0.9 | 200 | 1000 | 2100 | 2110 |
| pg7_m3_10 | GET /analytics/attrition/scores | 7 | 0 | 0.1 | 350 | 1400 | 1400 | 1370 |
| pg7_m3_10 | GET /analytics/attrition/summary | 39 | 0 | 0.7 | 190 | 1000 | 1300 | 1269 |
| pg7_m3_10 | GET /analytics/forecasts | 75 | 0 | 1.3 | 23 | 510 | 720 | 720 |
| pg7_m3_10 | GET /analytics/forecasts/{id} | 54 | 0 | 0.9 | 74 | 520 | 560 | 558 |
| pg7_m3_10 | GET /analytics/indicators | 108 | 0 | 1.9 | 740 | 1800 | 2100 | 2345 |
| pg7_m3_10 | GET /analytics/scenarios | 57 | 0 | 1.0 | 54 | 430 | 630 | 625 |
| pg7_m3_10 | GET /analytics/skills/gaps | 66 | 0 | 1.1 | 170 | 660 | 830 | 834 |
| pg7_m3_10 | POST /analytics/scenarios/simulate (compute, no write) | 17 | 0 | 0.3 | 180 | 430 | 430 | 429 |
| pg7_m3_10 | All requests (incl. setup) | 473 | 0 | 8.2 | 180 | 1200 | 1900 | 2345 |
| pg7_m3_50 | GET /analytics/attrition/scores | 51 | 0 | 0.9 | 2300 | 4800 | 6400 | 6427 |
| pg7_m3_50 | GET /analytics/attrition/summary | 98 | 0 | 1.7 | 1600 | 3600 | 4800 | 4792 |
| pg7_m3_50 | GET /analytics/forecasts | 107 | 0 | 1.8 | 400 | 1200 | 1600 | 1635 |
| pg7_m3_50 | GET /analytics/forecasts/{id} | 92 | 0 | 1.6 | 390 | 1100 | 2200 | 2221 |
| pg7_m3_50 | GET /analytics/indicators | 401 | 0 | 6.9 | 1800 | 4500 | 5400 | 7005 |
| pg7_m3_50 | GET /analytics/scenarios | 100 | 0 | 1.7 | 320 | 1400 | 1700 | 1686 |
| pg7_m3_50 | GET /analytics/skills/gaps | 184 | 0 | 3.2 | 540 | 1900 | 2800 | 3444 |
| pg7_m3_50 | GET /analytics/skills/supply | 122 | 0 | 2.1 | 330 | 1700 | 2000 | 2118 |
| pg7_m3_50 | POST /analytics/scenarios/simulate (compute, no write) | 52 | 0 | 0.9 | 600 | 2200 | 3300 | 3331 |
| pg7_m3_50 | All requests (incl. setup) | 1442 | 0 | 24.8 | 680 | 3900 | 5300 | 7219 |
| pg7_m3_100 | GET /analytics/attrition/scores | 18 | 0 | 0.3 | 5000 | 18000 | 18000 | 17600 |
| pg7_m3_100 | GET /analytics/attrition/summary | 54 | 0 | 0.9 | 4900 | 13000 | 15000 | 15238 |
| pg7_m3_100 | GET /analytics/forecasts | 54 | 0 | 0.9 | 680 | 3700 | 4400 | 4394 |
| pg7_m3_100 | GET /analytics/forecasts/{id} | 49 | 0 | 0.9 | 590 | 2700 | 3500 | 3528 |
| pg7_m3_100 | GET /analytics/indicators | 319 | 0 | 5.5 | 3200 | 13000 | 19000 | 19681 |
| pg7_m3_100 | GET /analytics/scenarios | 68 | 0 | 1.2 | 830 | 3800 | 5200 | 5199 |
| pg7_m3_100 | GET /analytics/skills/gaps | 157 | 0 | 2.7 | 1000 | 3900 | 7300 | 7333 |
| pg7_m3_100 | GET /analytics/skills/supply | 121 | 0 | 2.1 | 890 | 4200 | 7500 | 7524 |
| pg7_m3_100 | POST /analytics/scenarios/simulate (compute, no write) | 25 | 0 | 0.4 | 1400 | 4700 | 10000 | 10439 |
| pg7_m3_100 | All requests (incl. setup) | 1235 | 0 | 21.5 | 1100 | 11000 | 34000 | 55042 |
| pg7_m3_100slow | GET /analytics/attrition/scores | 22 | 0 | 0.4 | 5400 | 11000 | 11000 | 10762 |
| pg7_m3_100slow | GET /analytics/attrition/summary | 63 | 0 | 1.1 | 3500 | 7400 | 8300 | 8316 |
| pg7_m3_100slow | GET /analytics/forecasts | 79 | 0 | 1.3 | 630 | 1800 | 2100 | 2115 |
| pg7_m3_100slow | GET /analytics/forecasts/{id} | 66 | 0 | 1.1 | 720 | 1700 | 1800 | 1814 |
| pg7_m3_100slow | GET /analytics/indicators | 405 | 2 | 6.9 | 2900 | 8400 | 10000 | 12433 |
| pg7_m3_100slow | GET /analytics/scenarios | 67 | 0 | 1.1 | 750 | 2000 | 2300 | 2326 |
| pg7_m3_100slow | GET /analytics/skills/gaps | 236 | 0 | 4.0 | 1000 | 2600 | 2800 | 3316 |
| pg7_m3_100slow | GET /analytics/skills/supply | 149 | 0 | 2.5 | 900 | 2200 | 2500 | 2895 |
| pg7_m3_100slow | POST /analytics/scenarios/simulate (compute, no write) | 36 | 0 | 0.6 | 1200 | 2600 | 2900 | 2897 |
| pg7_m3_100slow | All requests (incl. setup) | 1528 | 2 | 26.0 | 1000 | 6800 | 14000 | 38528 |

### Run 6 and run 7 side by side (Module 3)

The numbers are copied from the two tables above and from the run 6 table. The columns are requests per second (rps), p50 and p95 in ms.

| Row | Users | Run 6: rps / p50 / p95 | Run 7: rps / p50 / p95 |
|---|---|---|---|
| `GET /analytics/indicators` | 1 | 0.3 / 790 / 1,700 | 0.3 / 260 / 2,100 |
| `GET /analytics/indicators` | 10 | 1.6 / 2,200 / 4,600 | 1.9 / 740 / 1,800 |
| `GET /analytics/indicators` | 50 | 2.2 / 6,900 / 28,000 | 6.9 / 1,800 / 4,500 |
| `GET /analytics/indicators` | 100 | 2.1 / 9,900 / 24,000 | 5.5 / 3,200 / 13,000 |
| `GET /analytics/indicators` | 100, slow ramp | 2.2 / 8,300 / 24,000 | 6.9 / 2,900 / 8,400 |
| All Module 3 requests | 10 | 5.7 / 460 / 3,200 | 8.2 / 180 / 1,200 |
| All Module 3 requests | 50 | 10.8 / 1,600 / 11,000 | 24.8 / 680 / 3,900 |
| All Module 3 requests | 100 | 13.7 / 1,900 / 17,000 | 21.5 / 1,100 / 11,000 |
| All Module 3 requests | 100, slow ramp | 12.9 / 1,600 / 15,000 | 26.0 / 1,000 / 6,800 |
| Failures (all requests) | 100 | 11 of 785 (1.4 %) | 0 of 1,235 |
| Failures (all requests) | 100, slow ramp | 10 of 759 (1.3 %) | 2 of 1,528 (0.13 %) |

### Reading the table (run 7)

- **One user.** The dashboard has p50 260 ms (run 6: 790 ms), skill gaps p95 250 ms and skill supply p95 320 ms. The dashboard p95 is 2,100 ms, but it rests on 18 requests, so p95, p99 and max are the same single slow request (2,110 ms). It is most likely a cold first request, not the normal case. In an in-process check on the same seed (not a load test; 1 request at a time, HR admin, company scope), the first call took 0.94 s and the next five took 0.165 to 0.35 s. For a manager (smaller scope, measured after the HR admin in the same process, so not cold) the calls took 0.12 to 0.29 s. Before the speed-up the same check gave 1.43 to 1.54 s per call. The Locust run itself does not prove the cold-start reason, because the slow request could also be a sign-in or garbage-collection effect.
- **10 users.** 0 failures. p95 430–1,800 ms (run 6: 670–4,600 ms); dashboard p50 740 ms (run 6: 2,200 ms). All 8 rows are above 300 ms.
- **50 users.** 0 failures. p95 1,100–4,800 ms (run 6: 4,300–28,000 ms), p50 320–2,300 ms. 24.8 requests/s in total (run 6: 10.8). The dashboard is served 6.9 times per second (run 6: 2.2), about three times as often.
- **100 users.** 0 failures in 1,235 requests. p95 2,700–18,000 ms (run 6: 3,200–24,000 ms), 21.5 requests/s (run 6: 13.7). The attrition scores (p95 18,000 ms), the attrition summary (13,000 ms) and the dashboard (13,000 ms) are the slowest rows. With the slow ramp: 2 failures in 1,528 requests (0.13 %), p95 1,700–11,000 ms, 26.0 requests/s.
- **What is left.** The dashboard is no longer the only bottleneck. At 100 users the attrition scores and summary have the highest p95, and the simulation, the skill gaps and the skill supply are at 4,700, 3,900 and 4,200 ms. The dashboard throughput (about 5.5 to 6.9 per second) is still limited by CPU on four workers.

**Failures.** There are 2 failures, both HTTP 503 on `GET /analytics/indicators` in the slow-ramp scenario. The PostgreSQL log of run 7 has 2 `too many clients already` errors and the server log has 2 `database_unavailable` events, so the counts match. The inference is the same as in run 6: PostgreSQL's default `max_connections` is 100, and four workers with a pool of 20 plus 20 can ask for up to 160 connections. The count match is verified. The pool size as the reason is an inference; it was not tested with other settings. Run 6 had 21 such failures in Module 3 (11 and 10); the faster dashboard keeps connections busy for a shorter time, which is a plausible reason for the lower count (not verified).

### Against the targets (run 7, Module 3)

| Target | Result | Verdict |
|---|---|---|
| QA-PERF-001: p95 < 300 ms for ordinary non-LLM reads at 100 concurrent users | Module 3 at 100 users: 0 of 9 rows below 300 ms (p95 2,700–18,000 ms); with the slow ramp 0 of 9 (1,700–11,000 ms). At 50 users 0 of 9 (1,100–4,800 ms). At 10 users 0 of 8 (430–1,800 ms) | **Not met** for Module 3 under this setup, although it is clearly better than run 6 |
| QA-PERF-008: `/indicators` p95 < 500 ms at 5,000 employees | Measured at **1,218** employees, not 5,000. Locust with one user: p50 260 ms, p95 2,100 ms (18 requests, one slow request decides p95). At 10 users p95 1,800 ms. In-process, one request at a time: 0.12–0.35 s per call after the first call (0.94 s for the first call as HR admin) | **Not shown to be met.** Warm single calls are below 500 ms at 1,218 employees, but the Locust p95 is not (2,100 ms at 1 user, 1,800 ms at 10 users). At 5,000 employees it was not measured |
| Error rate < 1 % | Module 3: 0 failures at 1, 10, 50 and 100 users; 2 of 1,528 (0.13 %) with the slow ramp | **Met** (run 6: not met at 100 users) |

Nothing was fixed in this task. Module 1 and 2 verdicts of run 6 are unchanged.

### Limits of run 7

- One run per scenario on one laptop. Locust, four workers and PostgreSQL share the CPU. The 100-user numbers can move between runs.
- 1,218 fictional employees, not 5,000. Embedded PostgreSQL 16.2 on Windows with default settings.
- The one-user rows have 10–18 requests and one random role per scenario. The in-process check is not a load test and used the HR admin and a manager.
- The code differs from run 6 by the dashboard speed-up. Main also received other commits since run 6 (front-end files and documents were visible in the merge); backend changes other than the dashboard were not checked. Module 3 endpoints other than the dashboard were not changed on purpose, so the gain on them (for example the forecast list at 10 users: p95 510 ms against 920 ms) is probably less load on the shared CPU, not faster code. This was not tested.

## Limitations

- One laptop. The load generator, server and database compete for the same CPU. Production numbers would differ.
- The data is synthetic. The Module 4 scenario has one write task in twelve, so it is still mostly reads. Approval decisions and survey responses were not load-tested.
- CPU and memory were not recorded per process, because no profiler was attached.
- The dev e2e suite may have overlapped the seeding phase of the final run. It uses a different database and port.
- These numbers cannot be compared with commercial products. They publish no equivalent figures (see MARKET_COMPARISON.md).
