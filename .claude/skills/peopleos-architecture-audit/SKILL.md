---
name: peopleos-architecture-audit
description: Audit PeopleOS code against its documented architecture (module boundaries, layers, data ownership, honest status claims). Use after any backend structural change or before a report/presentation deadline.
---

# PeopleOS architecture audit

Inputs: the current working tree. Output: a findings list (file:line, rule, fix) and updated docs if they drifted.

1. Run `cd backend && uv run pytest tests/architecture -q`. Any failure is a finding; fix the code, not the test, unless the architecture itself changed (then update ADR + MODULE_VIEWS + the test together).
2. Compare packages under `backend/app/platform` and `backend/app/modules` with `docs/architecture/MODULE_VIEWS.md` (decomposition table, DSM) and `docs/diagrams/src/*.dot`. Every package must appear; nothing documented as implemented may be missing.
3. Check `backend/app/platform/catalogue/catalogue.py` statuses match `docs/requirements/REQUIREMENTS.md` and `README.md`.
4. Grep docs for "implemented" claims: all four modules, Outbox, State Machine and Communicating Processes are implemented (the handout says "Implement the whole HRM."; RC-001 is history); Publish-Subscribe/event bus is still architecture-only, and Core HR/skills fixtures must never be called implemented HR features.
5. For each C&C connector in `docs/architecture/CC_VIEWS.md` §2, confirm the code path exists.
6. If diagrams changed: `cd docs/diagrams/src && for f in *.dot; do dot -Tsvg $f -o ../rendered/${f%.dot}.svg; dot -Tpng -Gdpi=160 $f -o ../rendered/${f%.dot}.png; done`.
