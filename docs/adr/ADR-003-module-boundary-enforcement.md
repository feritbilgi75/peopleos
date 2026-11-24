# ADR-003: Enforce module boundaries with import-graph tests

- **Status:** Accepted · **Related:** QA-MOD-001

## Decision
An AST-based test suite parses every module's imports and fails on: domain → framework, application → HTTP, kernel → upper layers, platform → business modules, cross-module imports other than `ports`, foreign ORM model imports, package cycles.

## Alternatives
`import-linter` (equivalent, extra dependency); code review only (erodes); separate packages/repositories (heavy).

## Consequences
+ Architecture documentation and code cannot silently diverge. − Rules must be updated deliberately when the architecture changes (that is the point).

## Evidence
`backend/tests/architecture/test_module_boundaries.py`; found and fixed an `identity ↔ audit` cycle (audit router moved to `platform/audit_api.py`).
