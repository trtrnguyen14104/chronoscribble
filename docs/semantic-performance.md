# Bounded semantic analysis

Provisional runtime design for D-13. The target for a small Markdown import is a useful graph within 60 seconds on a measured connection. A provider can exceed that target. No provider latency or factual accuracy guarantee is assumed.

| Work | Owner and inputs | Output and verification |
|---|---|---|
| WP-04 · FR-06 | Python builds source units and candidates once. Jev or the allowed model answers independent batches within each decision stage. | Preserve deterministic grouping and contradiction vetoes. Compare against serial replay and T-06. |
| WP-05 · FR-07 | The writer receives assigned excerpts and bounded context after WP-04. Python owns IDs, evidence and publication. | Check schema, unique assignment, nonblank notes and source support for numbers. Repair only gaps within a fixed budget. Verify citations and partial visibility with T-07. |
| WP-14 · QA-01 | The existing worker owns leases, cancellation, progress and SQLite checkpoints. | Reuse valid work on retry. Preserve the prior graph on incomplete reanalysis. Verify failure and quota cases. |

Keep the existing worker and consent boundary. Overlap only independent requests. Stop scheduling on provider failure and drain the current window. Check job ownership before sending and saving. Retain the configured timeout and schema negotiation. Keep checkpoint keys tied to source membership.

Migration 5 stores 384-dimensional little-endian float32 E5 vectors in `semantic_embeddings`. The cache key binds a revision and the exact UTF-8 text digest. A hash of the model, tokenizer and preprocessing version controls reuse. Matching passages in a request share inference. Foreign keys remove vectors with the revision. Portable backups omit vectors.

The reader estimates remote semantic input locally from the first two chunks. It scales unit density to the document length and samples up to 48 units for lexical pair density, prompt and batch sizes. The estimate assumes one idea per unit and four relation decisions per candidate pair. It uses roughly three bytes per token. Output budgets allow up to 512 tokens per note and 24 per LLM decision. Group summaries, model-specific tokenization, retries and cross-document comparisons can change usage. The chunk-based estimate remains available for older workflows and empty samples.

The model can still paraphrase incorrectly or omit an important distinction. Human review of cited drafts and labeled hold-out comparisons remain necessary. Report parsing, decision quality, note coverage, provider usage and wall time separately. Do not infer a price from request count. G-02 remains open pending live comparisons. Reverting the worker and its prompt/schema together restores serial execution. Existing chunk checkpoints remain readable.

## Runtime policy

| Stage | Limit | Recovery |
|---|---|---|
| Jev | Up to 24 questions per call, three outstanding | Preserve accepted decisions and valid probability distributions. Keep unresolved text visible. |
| Primary decisions without Jev | 24 content or 12 pair questions, two outstanding remotely and one on loopback | Do not submit more batches after failure. |
| Writer | 16 IDs remotely or six locally. Pack up to 16,000 serialized idea characters and budget 512 output tokens per ID for batch sizing. The saved provider limit applies to the whole response. | One extra batch for up to six gaps after successful responses. A user retry after truncation starts with at most four IDs. |

Both decision engines split serialized state and questions at 30,000 UTF-8 bytes. This local size guard is an approximation of model input. The writer rejects an individual idea that cannot fit its budget. Temporary transport failures allow two retries with backoff and bounded Retry-After delays. A quota error stops the affected provider. Missing and invalid decisions get one targeted repair. Uncertain or low-confidence answers do not trigger automatic repair.

The relation stage asks one question per [relation kind](../apps/local/semantic_decisions.py) for each candidate idea pair. The four kinds are `part_of`, `prerequisite`, `causes` and `compares_with`. The input estimate samples these choices, including their criteria, and the LLM output estimate counts each answer. The estimate excludes optional outline requests. Job usage includes them. Compare request counts and calibration only with runs using the same question templates. Existing single-choice benchmarks describe the earlier pipeline.

The first study chunk retains decision statuses and valid Jev distributions after completion. Retry reuses answers and notes only when the source units, candidate scores, profile revision, configured models, language, prompts and policy match. Legacy checkpoints without a fingerprint are recomputed. Provider-side changes behind an unchanged model alias may be invisible.

For Nemotron 3.5 Super VL on the official OpenRouter preset the writer requests reasoning effort `none`. A rejected format or effort gets one plain prompt attempt under the same connection. Schema checks still apply. Other model settings retain their own policies. Token counts include reported usage for both engines, including responses later rejected by validation. Unreported requests include failures without usage data. Job timings exclude cross-document topic suggestions and publication. A retry has its own counters.

## 17 December 2026 verification

The same 14,515-byte Markdown regression case used the saved OpenRouter Jev and Nemotron 3.5 Super VL free connection. The historical duration came from job timestamps and writer token deltas from local SQLite history. Both experiments ran the Python worker on isolated in-memory database copies with the source checkpoint cleared. No topic peers were attached.

| Run | Wall time | Writer calls | Writer output tokens | Outcome |
|---|---:|---:|---:|---|
| Historical | 473.59 s | 12 | 40,362 | 65 of 69 planned notes, four unresolved units |
| Rejected 20-ID variant | 69.99 s | 2 | 8,000 | Both responses hit the 4,000-token cap. Zero notes. |
| Revised 16-ID variant | 33.65 s | 5 | 3,224 | 63 of 63 planned notes, six unresolved units, partial |

The revised run spent 2.962 s preparing, 9.640 s on decisions and 20.996 s writing. Jev reported 337,753 input and 67,844 output tokens across 41 calls. The writer reported 7,998 input tokens. Four batches produced 62 accepted notes and a single repair supplied the last one. SQLite reported zero foreign key violations. The two new trials used different request shapes, so the timing difference cannot be attributed to any single change. The number of unresolved units increased. No semantic accuracy or cost saving in currency can be inferred from this single sample. Later metering and loopback-specific changes were verified with fixtures.

Offline hold-out verification with `python -m tools.benchmark_semantic --split holdout` aligned 40 of 40 source units in eight documents. The local boundary baseline matched seven of eight reference boundaries among 20 predicted. This measures preparation only. Check serial equivalence, truncation, quota, numeric validation, repair, and retry with `python -m unittest discover -s tests/python -p test_semantic_budget.py`. Release comparison still requires repeated blinded evaluation of idea retention, citation support, grouping and relation correctness.
