# ADR-011: Privacy by design — minimisation, audited sensitive reads, AI data boundaries

- **Status:** Accepted (platform parts implemented; AI parts proposed) · **Related:** QA-PRIV-001…004, QA-SEC-010

## Decision
- Field-level views (basic/full) decided server-side by relationship; list endpoints never return restricted fields.
- Every non-self compensation read is audited; values are never written to audit or logs (log formatter allow-list).
- Synthetic, clearly labelled data only; reserved `.example` e-mail domain.
- AI (proposed): authorization and retrieval happen **before** the LLM in deterministic code; only minimum facts are sent; retrieved policy text is wrapped as untrusted data; no tool execution, SQL or shell access for the model; prompts not logged verbatim.
- No claim of GDPR/KVKK compliance is made; the design supports data-subject access (self-view) and minimisation, but a compliance assessment has not been performed.

## Evidence
`modules/core_hr/policy.py`, `core/logging.py`, `tests/security/test_logging_privacy.py`, `tests/integration/test_directory_api.py::test_field_level_minimisation`.
