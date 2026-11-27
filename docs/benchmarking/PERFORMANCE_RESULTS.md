# Performance Results

Generated summary: [`benchmarks/results/SUMMARY.md`](../../benchmarks/results/SUMMARY.md) (run 4, 2026-11-24, with Module 4). The earlier run without Module 4 is kept as `SUMMARY-run3-platform-only.md`. To reproduce, run `benchmarks/run_benchmarks.sh 60`.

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

## Limitations

- One laptop. The load generator, server and database compete for the same CPU. Production numbers would differ.
- The data is synthetic. The Module 4 scenario has one write task in twelve, so it is still mostly reads. Approval decisions and survey responses were not load-tested.
- CPU and memory were not recorded per process, because no profiler was attached.
- The dev e2e suite may have overlapped the seeding phase of the final run. It uses a different database and port.
- These numbers cannot be compared with commercial products. They publish no equivalent figures (see MARKET_COMPARISON.md).
