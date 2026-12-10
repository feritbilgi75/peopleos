# ADR-007: Provider-independent AI behind an `LLMProvider` port; deterministic decision support

- **Status:** Accepted, implemented 2026-11-24 (deterministic default; OpenAI-compatible adapter tested with a fake transport and once live against a local model, see the note of 2026-12-11) · **Related:** FR-AI-005, FR-DECISION-*, QA-PRIV-004, QA-REL-004

## Decision
`LLMProvider` Protocol with three adapters: external API (optional, configured by env), local model (optional), deterministic template provider (default for demo and tests). The UI shows which provider produced an answer. Decision support uses transparent weighted skill matching (no ML), labelled "deterministic logic"; no protected attributes; human review mandatory.

## Note (2026-12-10): decision support and document reading stay rule-based
The recruitment shortlist (FR-DECISION-007) and the team allocation proposals (FR-DECISION-008) follow the same decision: transparent rules, no protected attribute and no candidate identity in the input, and a second person reviews every proposal. Reading an attached file (FR-WORKFLOW-012) uses fixed keyword and pattern rules, not an `LLMProvider`; the result is labelled "suggested, not verified". No model is called for any of these.

## Note (2026-12-11): live check on a local model
Run once through LM Studio on the developer laptop (loopback `http://127.0.0.1:1234/v1`, nothing left the machine), model `gemma-4-26b-a4b-it-ultra-uncensored-heretic` (26B, 4B active, 13.3 GB), with the seeded fictional data and `PEOPLEOS_LLM_PROVIDER=openai_compatible`. Test: `tests/module4/test_copilot_llm_live.py` (skipped unless `PEOPLEOS_LLM_LIVE=1` and a local server answers). Results:
- 8 live checks passed. English policy and leave questions were answered by the model, with `[n]` markers that all pointed at retrieved excerpts (for example "A medical certificate is required for sickness lasting more than three consecutive working days [1]").
- Latency per answer was 12 to 57 s (one pay question 43 s, the 8-question run took 140 s). This is a reasoning model that thinks before it answers. With the default `PEOPLEOS_LLM_TIMEOUT_SECONDS=8` every call would time out and fall back to the template; a live setup needs a timeout of about 120 s or a non-reasoning model.
- Questions about another person's pay or leave were refused with zero model calls. Timeout, refused connection and a wrong address each fell back to the template, labelled as a fallback. A hallucinated `[7]` marker was removed from the answer.
- Defect found and fixed: when the rules found no fact and no excerpt (all Turkish questions, and "notice period"), the adapter still called the model with an empty data block. It now answers with the template without a model call (`tests/unit/test_copilot_llm_no_data.py`).
- Decision (2026-12-11, coordinator): when policy excerpts were retrieved for a question and the model's answer keeps no valid `[n]` citation, the answer is rejected and the template answer is returned, labelled as a fallback (`fallback_reason="uncited_answer"`). Fact-only answers (no excerpt retrieved, such as a leave balance or a pay date) are accepted as before. Tests: `tests/unit/test_copilot_llm_no_data.py` and the live case `test_uncited_model_answer_falls_back_to_template`.
- Timeout: the default `PEOPLEOS_LLM_TIMEOUT_SECONDS=8` stays short on purpose, so a slow model falls back to the template quickly. A reasoning model needs about 120 s, set through that environment variable.
- Limits: retrieval and intent rules are English only, so the Turkish questions get the template's "I could not find this"; the model was never asked to help with them. One model, one machine, one day: this is a smoke check, not an evaluation of answer quality.
## Alternatives
Hard-wire one vendor SDK (lock-in, paid key needed for demo); ML ranking for talent matching (less explainable, fairness risk).

## Consequences
+ Demo runs offline and free; tests deterministic. − Deterministic mode answers are less fluent; labelled honestly.
