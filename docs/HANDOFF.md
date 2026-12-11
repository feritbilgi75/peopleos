# Handoff: what is done and what is left (11 Dec 2026, evening)

**This branch** (`handoff/2026-12-11-final-state`) is a snapshot of `main` on the evening of 11 Dec 2026 plus this hand-off. Nothing else differs from `main`.

**Open decision for the new owner: the language of the user interface.** The PDF has one language sentence: "Code should be Python or Go." It does not mention the user interface. The backend is all Python. The interface is React and TypeScript. There is no written approval from the instructor and the team decided not to ask. Read `docs/FRONTEND_LANGUAGE_DECISION.md` for the screen inventory, the migration options and a rough effort estimate, then decide: keep the interface and state it in the report, or move it to Python or Go. A move is days of work and must not break the 19 features.

State of `main` when this file was written: all four HRM modules and the 19 PDF features are in the code. Counts come from `PROJECT_STATUS.md`. Nothing here is a claim about real HR data: all data is fictional (`app/seed.py`).

## Last measured results (what to trust)

| Check | Result | Date / commit |
|---|---|---|
| Full backend run, SQLite | 2,491 collected, 2,472 passed, 19 skipped, 0 failed (40 min 4 s) | 11 Dec, `c1e7c91` |
| Vitest | 60 files, 758 tests passed | 11 Dec, after `2f288e1` |
| Playwright, dev server | 110 tests in 18 files; two full runs: 104 passed, 6 skipped, 0 failed | 11 Dec |
| Playwright, production preview (`:4173`) | service-worker and phone specs: 16 passed, 1 skipped | 11 Dec |
| ruff, format, mypy | clean (239 source files) | 11 Dec |
| Alembic | single head `merge_wave3_heads`, `alembic check` clean on SQLite | 11 Dec |
| PostgreSQL subset | **old result** (`3328c9d`): 167 collected, 166 passed, 1 skipped (SQLite-only). The re-run on the newest migrations was still running; see "Left to do" 1. | 11 Dec |
| Full PostgreSQL package and line coverage (97.7 %) | **28 Nov only**, not repeated | 28 Nov |

## Left to do (in this order)

1. **PostgreSQL subset on the newest `main`.** Run `tests/reliability`, the row-lock tests, the new tests (`test_recruiting_cv_files.py`, `test_lifecycle_access_webhook.py`, `test_lifecycle_files.py`, `test_lifecycle_worker_jobs.py`, `test_dashboard_output_api.py`, `test_copilot_benefits.py`), the migration round trip at `merge_wave3_heads` and `seed --reset --history` twice, on PostgreSQL 16. Local recipe is in `CLAUDE.md`. If a result is in the branch `worktree-agent-a63f2c606815016c4`, merge it with `--no-ff`.
2. **Put the final test numbers into the report and the slides.** The report (`docs/report`, build with `sh docs/report/build.sh`) still shows the earlier test totals (2,316 / 2,297, Vitest 706, Playwright 104) in Tables 10 and 11 and in §6/§9. Slide 12 and `docs/presentation/QA_CHEATSHEET.md` question 16 have the same old numbers. Use the table above. Keep the report at 30 pages (zero slack is not acceptable: check with `pdfinfo`) and the slides at 19 pages.
3. **Update `PROJECT_STATUS.md`, `README.md` and `docs/testing/TEST_REPORT.md` test counts** (the docs agent did not touch test totals).
4. **Fix `docs/security/THREAT_MODEL.md` row T36** ("age band is not computed"). It contradicts the age-band fairness audit.
5. **Screenshots of the three new screens** (CV panel, access badge on a lifecycle task, Output per FTE form) are not in `docs/screenshots` or the report. Optional; page 30 of the report has about 30 % free space.
6. **Rebuild the submission files.** `submission/` is git-ignored and old. After 2 and 3: copy `docs/report/PeopleOS_Report.pdf` to `submission/CS411_Project2_Report.pdf`, then `git archive --format=zip --prefix=peopleos/ -o submission/CS411_Project2_Code_peopleos.zip HEAD`. The zip is over 20 MB, so mail the repo link instead of the zip.
7. **Refresh the compliance audit** `docs/audit/uyum-denetimi.tex/pdf` (it is not tracked in git): five features changed since it was written (1.2.5, 2.2.1, 2.2.2, 3.2.1, 4.2.1). Expected: 16 of 19 full.
8. **Cut a tag** such as `submission-2026-12-11` on the commit that the zip and the report PDF were built from.

## Left to the team (nobody else can do these)

- Check the four student numbers and e-mail addresses and find the Section TA's address. The cover of the report lists the IDs; confirm them against the real student records.
- The team decided not to ask the instructor for a written approval of the React and TypeScript front end. The PDF says "Python or Go" and the backend is Python. The decision on the interface language is open (see the top of this file). `PROJECT_STATUS.md`, Pending 2/3/5, still says "ask the instructor": that line is out of date.
- Rehearse the demo. No command in `docs/presentation/DEMO_SCRIPT.md` has been rehearsed, and the menu names in the optional steps are guesses. Agree who speaks when (the split in the slides is only a proposal). All members present and all answer questions; 15 minutes plus 5 minutes of Q&A.
- Send the e-mails. Report PDF plus repo link by 11 Dec 23:59, subject `CS411 p#2 submission - [Name][Surname]`, body lists every member as `Name Surname - e-mail - Student ID`, to altunel@bilkent.edu.tr and the TA. Slides go in a separate e-mail by 12 Dec 23:59. The draft is in `docs/submission/EMAIL_TEMPLATE.md`.

## Known limits (written in the report, slides and README; do not claim more)

- **Quality targets.** QA-PERF-001 is partly met (Module 1 mostly; Modules 2 and 3 do not reach p95 < 300 ms). QA-PERF-004 (role matching) meets its target only on a quiet machine. QA-PERF-008 (dashboard) was measured at 1,218 employees, not 5,000.
- **Test evidence.** The full PostgreSQL package and the coverage figure are from 28 Nov. CI last ran on 27 Nov and never saw Modules 1 to 3. Docker was never run on the development machine. Module 3 API tests use stand-in ports; the new screens have no e2e spec.
- **Features that meet the PDF text with a stated limit.**
  - 3.2.3 attrition: a real logistic-regression model, trained on synthetic data (the project uses no real HR data).
  - 4.2.3 decision support: transparent weighted scoring with human review; no machine learning.
  - 4.2.4 sentiment analysis: dictionary-based, reported in aggregate only.
- **New features and their limits.**
  - CV files: .txt and text-based PDF only, up to 2 MB, no OCR, no .docx.
  - Access management: the default adapter only records. A signed webhook can be switched on by the operator; no real e-mail or VPN system was ever connected. In `docker-compose.yml` the worker sits on the internal network, so the webhook cannot work there; `.env.example` has no `PEOPLEOS_ACCESS_*` settings.
  - Output per FTE: needs HR to enter the output; the seed values are fictional. Without entries it shows "No output data entered".
  - Copilot: rule-based by default; an optional OpenAI-compatible model was checked by hand once against a local model; a fake server tests the adapter on every run. Questions in English and Turkish; policy texts are English.
  - Mobile: installable web app with a service worker that keeps only the app shell. No offline reading or writing, no native app, registered only in the production build.
- **Other.** Payroll rates are fictional (not a legal payroll engine). The rate limiter works inside one process (R-2). The SQLite savepoint edge case is documented, not fixed. A Module 4 form leave request has no overlap check; the Module 1 path does. Candidate erasure is a manual list, with no scheduled job.

## Do not do

No `git stash`, `reset --hard`, `rebase` or `push --force`. Do not commit `.env`, databases, `node_modules` or `.venv`. Do not weaken a test to make it pass.
