# Development Capabilities — what was available and what was actually used

Recorded by the development session of 2026-11-24. Only capabilities that were actually invoked are listed as used.

## Used

| Capability | How it was used | Contribution |
|---|---|---|
| `frontend-design` skill (Anthropic plugin `frontend-design@claude-code-plugins`, installed) | Invoked before any UI work. Its two-pass process (plan → review against generic defaults → build → browser critique) produced the design plan in `docs/design/DESIGN_SYSTEM.md` §1, which records what the review changed (cream background → cool paper; Inter → Instrument Sans with width axis; KPI cards → scope ledger; uppercase eyebrows removed). | Visual identity, tokens, layout, copy rules |
| Built-in browser (Claude Browser pane) | Ran the real app; screenshots at 1440×900 and 390×844; found and fixed: truncated nav label, leave figures wrapping, mobile drawer divider. | Visual QA |
| Playwright (npm) | 12 end-to-end tests against the running stack; generated all `docs/screenshots/*.png`. Found a real sign-out race (stale identity after `queryClient.clear()`), fixed in `frontend/src/app/auth.tsx`. | E2E evidence, report screenshots |
| Web search | Vendor documentation for the market comparison (sources and access dates in `docs/benchmarking/MARKET_COMPARISON.md`). | Market comparison |
| Graphviz (`dot`, installed via Homebrew) | Renders `docs/diagrams/src/*.dot` to SVG/PNG. | Architecture diagrams |
| PostgreSQL 16 (Homebrew) | Local database for development, PostgreSQL test runs and benchmarks (Docker daemon was not running). | Realistic persistence and concurrency tests |
| Locust | Load tests (`benchmarks/`). Found a real defect: DB commit ran after the HTTP response was sent; fixed with function-scoped dependency + regression test. | Performance evidence |
| General-purpose subagent (independent auditor, "Agent I" role) | One read-only review of security, correctness and doc claims, run separately from the implementing session. Findings and dispositions: `docs/testing/AUDIT_FINDINGS.md`. | Independent review |
| Project skills (created) | `.claude/skills/peopleos-architecture-audit`, `peopleos-documentation-sync`, `peopleos-release-audit` — repeatable checks for future sessions. | Process |

## Available but not used, and why

| Capability | Status | Fallback |
|---|---|---|
| `feature-dev` plugin (`claude-plugins-official`) | Present in the marketplace but **not installed** in this environment; installing plugins requires the user (`/plugin install feature-dev@claude-plugins-official`). | Its documented workflow was read and followed manually: discovery → exploration (Project #1 repo, course slides) → clarifying questions (RC-001 raised, not guessed) → design (ADRs) → implementation → review (independent auditor subagent) → summary. Its "wait for user approval before implementing" gate was applied to the disputed Module 4 only. |
| `security-guidance` plugin | In marketplace, not installed. | Manual threat model (STRIDE), security test suite, `pip-audit`, `npm audit`. |
| `code-review` / `pr-review-toolkit` plugins | Not installed; no pull request exists (repository not pushed). | Independent auditor subagent. |
| GitHub MCP | Requires user authentication. | CI workflow written; **not executed remotely** — no CI result is claimed. |
| Multi-agent team (A–I roles) | Not launched as separate agents except the auditor; roles were executed sequentially by one session. | Responsibilities documented per artifact. |
| Docker | Installed, daemon not running during the session. | Native PostgreSQL. `docker compose up --build` is written but **not verified** in this session. |

## Installing the missing official plugins (user action)

```text
/plugin install feature-dev@claude-plugins-official
/plugin install security-guidance@claude-plugins-official
/plugin install code-review@claude-plugins-official
```
