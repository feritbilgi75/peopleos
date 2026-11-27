# ADR-012: People analytics reads other modules through ports

- **Status:** Accepted, 28 Nov 2026 · **Related:** ADR-003, ADR-004, ADR-006, QA-PRIV-001, `docs/architecture/plans/MODULE3_PLAN.md`

## Context
The module catalogue says Module 3 builds its read models from events (CQRS).
That needs an event per fact, a projection per metric and replay tooling.
We have 14 days to build all three remaining modules.
The prototype holds 240 employees by default and 5,000 in load mode.

## Decision
- Module 3 (`app/modules/analytics`) reads Module 1, 2 and 4 data through their `ports.py` Protocols.
- Every port method is a bulk read. Module 3 never calls a port once per employee.
- Ports return facts only: no names, birth dates, home city or raw salary.
- Pay reaches Module 3 only as sums and ratios (`PayrollAggregates`, `PayrollTotals`).
- Module 3 applies the k = 5 rule and complementary suppression to every breakdown.
- Module 3 never writes to another module. Its own tables use the `pa_` prefix.
- `app/container.py` wires the port factories. Tests swap them for fakes.

## Consequences
- Simpler code and no projection lag. Numbers match the source tables at read time.
- Module 3 load moves to Modules 1 and 2 at query time. Target: `/indicators` p95 under 500 ms at 5,000 employees.
- If that target fails, past months are read from `pa_metric_snapshot`.
- Event-driven projections stay the target design. Outbox events from Modules 1 and 2 keep their ids-and-dates payloads, so a later switch is possible.
- A change to a port shape breaks Module 3 at type-check time, not at run time.

## Evidence
`app/modules/core_hr/ports.py`, `app/modules/talent/ports.py`, `app/modules/experience/ports.py` (`RoleMatcher`), `tests/architecture/test_module_boundaries.py`.
