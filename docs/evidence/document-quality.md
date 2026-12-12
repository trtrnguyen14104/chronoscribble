# Document analysis quality

10 December 2026. Windows, Python 3.11.9 and pypdf 7.1.1. The source benchmark compares the previous implementation with a parser change that preserves Markdown cell positions and skips front matter during structure detection. Both versions read the same bytes. The labels were written from the source syntax and reading order before the comparison. This is an engineering sample. External documents are English, Vietnamese coverage comes from local fixtures, and the empty PDF is an empty-input check.

## Source parsing and planning

The [controlled corpus](../../tests/fixtures/document-quality-gold.json) contains nine documents. Its table cases cover a regular grid, optional outer pipes, an escaped pipe, a missing value, an interior empty cell, and table syntax in a code fence. The [public and regression corpus](../../tests/fixtures/document-quality-public.json) contains three independently published documents plus the existing Vietnamese PDF and the empty PDF. Public input URLs and SHA-256 digests are pinned.

| Measure | Previous implementation | Revised implementation |
|---|---:|---:|
| Correct table member–criterion–value triples, all controlled tables | 12/20 | 20/20 |
| Correct triples, held-out table cases | 4/12 | 12/12 |
| Correct table member–parent pairs | 6/11 | 11/11 |
| Exact source anchors, controlled corpus | 22/22 | 30/30 |
| Bootstrap study headings, correct/predicted | 11/12 | 11/11 |
| Vietnamese PDF comparison members with the correct parent | 4/4 | 4/4 |
| Empty PDF normalized text length | 0 | 0 |

Eight missing triples came from two different table shapes. A missing final cell invalidated one table, and dropping an interior empty cell invalidated the other. The revised parser preserves positional empty cells and applies the width recognized by the Markdown table header. This follows the table parser's row semantics while retaining original code-point spans. The Bootstrap document exposed a YAML key recognized as a Setext heading. Structure detection now masks the front matter while preserving normalized source text and every offset. [Bootstrap spacing reference](https://getbootstrap.com/docs/5.3/utilities/spacing/)

The browser regression imports a rich-text table and a Markdown table with short and empty cells. Both display as tables, the fenced example stays code, and the citation view retains the imported Markdown. A separate check covers two headings after code that preserves a Unicode line separator, paragraph separator or next-line character. All six heading positions were one code point early before this correction. All six now match the normalized source exactly.

## PDF strategy comparison

| Arm | Correct reading-order pairs on the first TraceMonkey page | Structured tables in the Vietnamese PDF |
|---|---:|---:|
| Current position-aware parser | 1/3 | 1 |
| pypdf default text order | 3/3 | 0 |
| pypdf layout mode | 1/3 | 0 |

The layout arm missed one labeled text anchor on the public paper. The default text order recovered all three sampled pairs. Its text-only output lost table structure on the comparison PDF. These probes measure distinct capabilities on two documents. They support keeping the current structured parser on the tested grid and running a larger reading-order comparison before changing the default. [Public academic PDF](https://mozilla.github.io/pdf.js/web/compressed.tracemonkey-pldi-09.pdf)

## Chunk size comparison

The same production chunker ran on the five public and regression inputs. The table counts nonempty blank-line-delimited blocks and parsed table lines using normalized source offsets. A block is intact when at least one chunk contains its full range. Submission size sums Unicode code points across chunks, including the overlap in plain text.

| Target code points | Chunks | Blocks split across chunks | Table lines split across chunks | Code points submitted |
|---:|---:|---:|---:|---:|
| 1,600 | 171 | 21/829 | 0/12 | 240,614 |
| 3,200 | 81 | 11/829 | 0/12 | 233,774 |
| 6,400 | 40 | 4/829 | 0/12 | 230,654 |

Larger chunks preserved more full blocks and reduced repeated input in the RFC. Keep the production target at 3,200 until the 6,400 arm has grounded extraction scores and measured token budgets on long documents. The current comparison does not measure model tokens, context overflow, or recall at each size.

## Local model and source planning

The experiment uses three held-out short sources with six labeled terms and two parent pairs per repeat. It calls `qwen3.5:9b` Q4_K_M through Ollama `0.40.21`, with seed `42`, temperature `0`, an 800-output-token limit and a 90-second request timeout. Both arms use the same source, schema, prompt and validation. The treatment includes `nodePlan` in the prompt and the control omits it. Treatment order alternates in each pair. Parent scores refer to the validated parent field returned by the model. Graph publication uses its own source plan and is covered in the runtime tests.

The deterministic plan identified 4/6 term names and both parent pairs in the three sources. The four labels came from the two marked-up documents. The prose sample had no planned labels. Previous Jev and Qwen term-proposal benchmarks use different prompts and scoring tasks. [Structure recovery results](structure-recovery.md).

| Arm | Requests with valid output | Correct terms across all requests | Correct parent pairs | Median time for valid outputs |
|---|---:|---:|---:|---:|
| Qwen without a supplied plan | 4/6 | 8/12 | 0/4 | 62.55 s |
| Qwen with a supplied plan | 4/6 | 8/12 | 4/4 | 64.82 s |

Both arms timed out twice on the unmarked Vietnamese prose. Both returned exactly eight correct and anchored term occurrences on the marked-up inputs. The term and parent sets matched across repeats for both marked-up sources in each arm. The control's matching parent sets were empty. No repeat agreement could be scored on the prose. The measured prompt addition was 48–49 tokens per successful request. The elapsed times reflect this workstation and concurrent project checks.

Keep explicit structure decisions in the source planner and supply the plan as context to Qwen. Defer a model change until a paired alternative has results on unmarked prose under a stated time budget. Keep the existing evidence-backed draft behavior when the model times out. This comparison covers three documents and one model configuration.

## Verification

The Python suite passed 60/60 tests. Node passed 13/13 unit tests with test isolation disabled to run within the Windows sandbox. The production build, format check, type check, 472 specification checks, and final 9/9 Playwright tests passed. The controlled and public source reports contained 77/77 internally exact source anchors. Exact offsets measure quote integrity.

## Reproduction

The [development guide](../development.md#measure-document-quality) gives the commands. Playwright cleared the first raw baseline files from its output directory after the aggregate counts were recorded here. The revised reports are stored separately in `.qa-workspace/document-quality`.

The baseline manifests had byte hashes `594d4b086b5d5d5086a687460bca12baf5e8b5bc63509633b54623fc37000cdb` and `6dfbc69d77f724f05055d109bae6abb8d946cf2dab0b4ea1d97aa26162b3305e`. Formatting changed the manifest bytes. Parsed manifests match across runs by value, with SHA-256 `5126afb3a465309bf26a1bf5ee04806a111b9738fbabb03540372b1405968692` and `e1a56912c2119f2ff11a3b752d0ba60d9fc1e3757233e1b73387dfa63f2af8ee` for the compact JSON. The runner verifies every file digest. Source timings are descriptive wall times from the measured machine.
