# Development Capabilities — what was available and what was actually used

Recorded on 2026-11-24. The "Used" table lists only tools that we really ran. The skill, the browser pane, the plugins and the sub-agent are Claude Code features.

## Used

| Capability | How it was used | Contribution |
|---|---|---|
| `frontend-design` skill (Anthropic plugin `frontend-design@claude-code-plugins`, installed) | We ran it before any UI work. It works in two passes: plan, check the plan against generic defaults, build, then critique in the browser. The result is the design plan in `docs/design/DESIGN_SYSTEM.md` §1. That section lists the changes. The cream background became cool paper. Inter became Instrument Sans with a width axis. KPI cards became a scope ledger. Uppercase eyebrows were removed. | Visual identity, tokens, layout, copy rules |
| Built-in browser (Claude Browser pane) | We ran the real app and took screenshots at 1440×900 and 390×844. We found and fixed a truncated nav label, leave figures that wrapped, and a mobile drawer divider. | Visual QA |
| Playwright (npm) | The end-to-end tests run against the running stack. `frontend/e2e` now holds 77 `test(...)` blocks in 15 spec files, counted on 2026-11-28. 26 are in the three older files, and 51 are in 12 files added for Modules 1–3. An earlier version of this record counted 12 tests, and a later one 26. Playwright also made all `docs/screenshots/*.png` files. It found a real sign-out race (stale identity after `queryClient.clear()`). We fixed it in `frontend/src/app/auth.tsx`. | E2E evidence, report screenshots |
| Web search | We read vendor documentation for the market comparison. Sources and access dates are in `docs/benchmarking/MARKET_COMPARISON.md`. | Market comparison |
| Graphviz (`dot`, installed with Homebrew) | It renders `docs/diagrams/src/*.dot` to SVG and PNG. | Architecture diagrams |
| PostgreSQL 16 (Homebrew) | It served as the local database for development, PostgreSQL test runs and benchmarks. The Docker daemon was not running. | Realistic persistence and concurrency tests |
| Locust | Load tests in `benchmarks/`. They found a real defect: the database commit ran after the HTTP response was sent. We fixed it with a function-scoped dependency and a regression test. | Performance evidence |
| Separate Claude Code sub-agent (general-purpose) as independent reviewer | One read-only review of security, correctness and document claims. It ran apart from the session that built the code. Findings and dispositions are in `docs/testing/AUDIT_FINDINGS.md`. | Independent review |
| Project skills (created by us) | `.claude/skills/peopleos-architecture-audit`, `peopleos-documentation-sync` and `peopleos-release-audit`. They are repeatable checks for later work. | Process |

## Available but not used, and why

| Capability | Status | Fallback |
|---|---|---|
| `feature-dev` plugin (`claude-plugins-official`) | It is in the marketplace but **not installed** here. Only the user can install plugins (`/plugin install feature-dev@claude-plugins-official`). | We read its documented workflow and followed it by hand. The steps were discovery, exploration (Project #1 repo, course slides), clarifying questions, design (ADRs), implementation, review and summary. We raised RC-001 as a question and did not guess. The independent reviewer did the review. Its rule "wait for user approval before implementing" was applied only to the disputed Module 4. |
| `security-guidance` plugin | In the marketplace, not installed. | A manual STRIDE threat model, the security test suite, `pip-audit` and `npm audit`. |
| `code-review` / `pr-review-toolkit` plugins | Not installed. No pull request is recorded here. | The independent reviewer. |
| GitHub MCP | It needs user authentication. | We wrote the CI workflow. The first run (2026-11-24) failed in the end-to-end job on the health-check HEAD request. That was fixed. The five runs of 2026-11-27 succeeded, and the last one includes the Docker smoke test. No CI run exists after 2026-11-27 20:46 UTC. The `gh` command line tool (read only) showed this on 2026-11-28. |
| Multi-agent team (roles A–I) | We did not start separate agents for these roles in the first sessions. Only the reviewer ran separately. On 2026-11-28 Modules 1–3 were built by parallel agents in 15 work packages, each with its own files and branch (see `docs/architecture/plans/OWNERSHIP.md`). | The first sessions did the roles in order. The responsibilities are written down per document. |
| Docker | It is installed, but the daemon was not running during the session. | Native PostgreSQL. `docker compose up --build` was **not run** on the development machine. The CI Docker smoke test passed on 2026-11-27. |

## Installing the missing official plugins (user action)

```text
/plugin install feature-dev@claude-plugins-official
/plugin install security-guidance@claude-plugins-official
/plugin install code-review@claude-plugins-official
```
