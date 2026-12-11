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

## Note (2026-12-11): what the model received in the live check
Local model `gemma-4-26b-a4b-it-ultra-uncensored-heretic` via LM Studio (loopback), see ADR-007. The test `tests/module4/test_copilot_llm_live.py::test_prompt_contains_only_the_askers_own_data` read the prompts that left the application. Sent: a fixed system message; a `<data>` block with the asker's own facts (leave balances for a leave question; pay grade, base salary, bonus target and next pay date for a pay question) and up to three policy excerpts the asker's role may read; the question inside `<data>` tags. Not sent: the asker's name, e-mail or employee number, and no name, e-mail, employee number or salary of any other person. Questions about another person were refused before the provider was reached (zero model calls). This matches the proposed AI rules above (authorization and retrieval before the model, minimum facts, data wrapped as untrusted); it does not make the setting compliant with GDPR or KVKK, and it covers one local model only.
