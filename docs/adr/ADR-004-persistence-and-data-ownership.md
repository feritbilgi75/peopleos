# ADR-004: One PostgreSQL database, table ownership per module, logical cross-module references

- **Status:** Accepted · **Related:** QA-REL, QA-PRIV, FR-PLAT-006

## Decision
Single PostgreSQL instance; each module owns tables with its prefix (`identity_`, `audit_`, `hr_`, later `xp_`, `ta_`, `pa_`). Foreign keys only **within** a module; cross-module references are ids without FK. Other modules read through ports, never through foreign tables (test-enforced). Schema changes only via Alembic.

## Alternatives
Database per module (microservice-style; costly, no cross-module transactions); shared tables with FKs everywhere (tight coupling, impossible extraction).

## Consequences
+ Module tables can move to their own database later. + Request-level ACID transactions across modules still possible while co-located.
− Cross-module referential integrity is enforced in application code, not by the database.

## Evidence
`backend/app/*/models.py`, migration `backend/migrations/versions/*initial*`, ERD in `docs/diagrams/rendered/erd.svg`.
