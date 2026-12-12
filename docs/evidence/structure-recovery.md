# Draft outline recovery verification

Run date: 7 December 2026. Windows, Python 3.11, Chronoscribble's bundled parser, and Ollama with `qwen3.5:9b`. The [labeled corpus](../../tests/fixtures/structure-gold.json) contains five examples. PDF processing and source-derived outline recovery ran locally.

| Sample | Correct boundaries / predicted / expected | Correct parents among matching boundaries | Exact source anchors |
| --- | --- | --- | --- |
| Vietnamese Markdown | 4 / 4 / 4 | 4 / 4 | 4 / 4 |
| Vietnamese PDF with a table | 7 / 7 / 7 | 7 / 7 | 7 / 7 |
| Vietnamese chat, Vietnamese prose, English chat | 0 / 0 / 8 | — | — |
| Total for the source rules | 11 / 11 / 19 | 11 / 11 | 11 / 11 |

Source-rule precision was 100% and recall was 57.9% on the sample. The eight omitted boundaries were in text without explicit markup. These counts compare source rules against the labels, so they do not estimate Jev quality.

In the final local candidate run, Qwen proposed four names for the Vietnamese chat sample. Two had valid exact quotations and matched the two labeled terms, `N+1` and `DataLoader`. The same two terms were found by the code's repeated-symbol search. The model call took 48.4 seconds and reported 275 prompt tokens and 193 completion tokens. An earlier run on the same passage matched one of two labeled terms. These are individual observations for one passage and one local model.

The initial Jev connectivity probe through the saved OpenRouter connection took 1.202 seconds and returned a Noul probability of 0.76 for a synthetic Vietnamese sentence. The expanded measurements below use the subsequent approved scope.

The [loopback integration tests](../../tests/python/test_analysis.py) exercised explicit consent, nested outline anchors, rejection of fabricated quotes, preservation of prior evidence after a classifier failure, cancellation, and checkpoint reuse. Those tests use a scripted provider.

Verification passed for the production build, 46 Python tests, 13 TypeScript tests, eight Chromium tests, and 471 specification checks. The updated [Chromium reader test](../../tests/ui/application.spec.ts) was run again and verified that clicking a draft heading selects exactly its original text.

## Expanded measurements on 8 December 2026

The corpus grew from five to seven examples and from 19 to 26 labeled boundaries. Five local text samples carry 15 labeled term occurrences. Source rules captured all 18 explicit or numbered boundaries with exact anchors and correct parents. Across the full corpus, source-only precision was 100%, recall was 69.2%, and F1 was 81.8%.

### Live boundary and parent quality

The saved OpenRouter System One endpoint returned `typesafe/jev-1.14-20261014`. Three runs evaluated exactly the same eight labeled boundaries from the two chat samples and the Vietnamese prose sample. The source-only baseline on that subset was 0/8.

| Run | Correct / predicted boundaries | Boundary precision | Recall | Correct parents among matched boundaries | Review flags |
| --- | --- | --- | --- | --- | --- |
| 1 | 8 / 13 | 61.5% | 100% | 7 / 8 | 6 |
| 2 | 8 / 13 | 61.5% | 100% | 7 / 8 | 6 |
| 3 | 8 / 13 | 61.5% | 100% | 6 / 8 | 7 |

Boundary F1 was 76.2% in each run. Across three pairwise comparisons, the boundary sets agreed exactly in 3/3 pairs. The boundary-parent pairs had mean Jaccard agreement of 90.5%, with identical sets in 1/3 pairs. Parent errors in these runs occurred in the Vietnamese chat sample. Each extra boundary pointed to real text and was flagged for review. The measurements support keeping the recovered structure as a draft.

The 18 successful HTTP calls had median transport time of 592.6 ms. The median wall time to recover one document's outline was 1.188 seconds after source preprocessing. OpenRouter reported 19,344 input tokens, 5,175 output tokens, and a total cost of 0.000812448 USD.

### Term proposals with a fixed seed

Ollama `0.40.21` ran `qwen3.5:9b` with model digest `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`, seed `42`, and temperature `0`. The 15 calls covered five documents and three repeats. Median wall time was 25.067 seconds, with a range of 17.086–47.086 seconds. The anchored term sets agreed in all three pairwise comparisons.

| Proposer | Correct / predicted / expected | Precision | Recall |
| --- | --- | --- | --- |
| Code | 4 / 4 / 15 | 100% | 26.7% |
| Qwen with exact-anchor validation | 7 / 11 / 15 | 63.6% | 46.7% |
| Code and Qwen | 10 / 14 / 15 | 71.4% | 66.7% |

### Live Jev decisions on term proposals

The same three chat and prose samples contain nine labeled terms. The four arms produced the same counts in every repeat.

| Arm | Correct / predicted / expected | Precision | Recall |
| --- | --- | --- | --- |
| Code only | 2 / 2 / 9 | 100% | 22.2% |
| Code proposes, Jev decides | 2 / 2 / 9 | 100% | 22.2% |
| Qwen proposes, Jev decides | 4 / 5 / 9 | 80.0% | 44.4% |
| Code and Qwen propose, Jev decides | 5 / 6 / 9 | 83.3% | 55.6% |

Median latency across 21 Jev requests was 590 ms. The requests cost 0.000468846 USD. The extra term from the Qwen arm survived the Jev filter. Keep Qwen available as a supplemental proposer based on its measured recall gain and added false positives. This run evaluated one local model before the RAG hierarchy and ingestion changes.

The [development guide](../development.md#measure-draft-outline-recovery) gives the benchmark commands and exact live data scope.

### RAG paste regression on 8 December 2026

The saved text had 3,038 code points, no line breaks, three chunks, and two active nodes named `Hybrid Search`. A copy imported into an isolated workspace had 3,130 normalized code points and one chunk. With a scripted loopback model response, the worker completed 1/1 chunks and projected `Hybrid Search` and `Rerank` as the main nodes. The full projection contained one `Hybrid Search` and zero source hubs. `Sparse Retrieval` and `Dense Retrieval` both appeared at depth one under `Hybrid Search`.

In a separate local Ollama call restricted to the Hybrid Search section, `qwen3.5:9b` with seed 42 returned both correct parents in 15.24 seconds. The full worker run on the same document did not complete by the 240-second test deadline, including the connection probe. The parent check covers two judgments, and the full projection result uses the scripted model response.

The production build, 52 Python tests, 13 TypeScript tests, nine Chromium tests, and 471 specification checks passed. The Chromium cases exercised rich paste, Markdown tables, fenced code, exact source selection, and the parent control. The [backend RAG regression](../../tests/python/test_analysis.py) also exercised duplicate definitions, a forward named relation, and a parent from an earlier chunk.

### Source drafts during a provider timeout on 10 December 2026

The local checkpoint for `05_soap_rest_graphql_rpc.pdf` recorded `MODEL_TIMEOUT`, zero of one chunks complete, and zero active concepts. The saved run lasted 362 seconds. The original PDF matched the bundled regression fixture by SHA-256. The parser had identified five study headings and the four table members `SOAP`, `REST`, `GraphQL`, and `RPC (gRPC)`.

The [loopback regression](../../tests/python/test_analysis.py) uses that PDF and a stalled provider. Nine draft concepts were visible before the provider replied and remained after the timeout. Coverage stayed at zero of one chunks and the error remained visible. A second run simulated an older checkpoint with no drafts. Source-only recovery published nine concepts, and repeating that action made zero provider calls.

### Comparison hierarchy and complete source notes

On the same PDF, the notebook root links to `Tổng quan bốn kiểu`. The source plan assigns all four table members to that heading before model extraction. The focused comparison branch contains four direct children, and the parser creates no sibling-only comparison edges. Each child has all six labeled criteria and six exact cell references. The saved source produces a complete 469-code-point note for `GraphQL căn bản`. The regression upgrades a legacy single-cell SOAP draft in place and restores the six labels without a provider call. It also verifies that the complete comparison survives successful model enrichment. [Python regression](../../tests/python/test_analysis.py)

Chromium verified that immediate descendants stay clear, the second descendant level animates to 62% opacity with a slight blur, and the third level is hidden in focused browsing. The Windows production build, 57 Python tests, 13 TypeScript tests, nine Chromium tests and 472 specification checks passed.
