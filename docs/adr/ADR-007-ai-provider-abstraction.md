# ADR-007: Provider-independent AI behind an `LLMProvider` port; deterministic decision support

- **Status:** Accepted, implemented 2026-11-24 (deterministic default; OpenAI-compatible adapter tested only with a fake transport) · **Related:** FR-AI-005, FR-DECISION-*, QA-PRIV-004, QA-REL-004

## Decision
`LLMProvider` Protocol with three adapters: external API (optional, configured by env), local model (optional), deterministic template provider (default for demo and tests). The UI shows which provider produced an answer. Decision support uses transparent weighted skill matching (no ML), labelled "deterministic logic"; no protected attributes; human review mandatory.

## Alternatives
Hard-wire one vendor SDK (lock-in, paid key needed for demo); ML ranking for talent matching (less explainable, fairness risk).

## Consequences
+ Demo runs offline and free; tests deterministic. − Deterministic mode answers are less fluent; labelled honestly.
