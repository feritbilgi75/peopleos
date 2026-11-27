# ADR-003: Enforce module boundaries with import-graph tests

- **Status:** Accepted · **Related:** QA-MOD-001

## Decision
An AST-based test suite parses the imports of every module. AST means abstract syntax tree. The tests fail on any of these:

- Domain code imports a framework.
- Application code imports HTTP code.
- The kernel imports upper layers.
- Platform code imports business modules.
- A module imports another module in any way other than through `ports`.
- A module imports the ORM models of another module.
- Packages form a cycle.

## Alternatives
- `import-linter`: equivalent, but adds a dependency.
- Code review only: the rules slowly weaken.
- Separate packages or repositories: too heavy.

## Consequences
- Good: the architecture documentation and the code cannot drift apart without notice.
- Cost: the rules must be updated on purpose when the architecture changes. That is the point.

## Evidence
`backend/tests/architecture/test_module_boundaries.py`. The tests found an `identity ↔ audit` cycle. It was fixed by moving the audit router to `platform/audit_api.py`.
