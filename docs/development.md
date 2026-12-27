# Development

Follow the [Windows quick start](../README.md#quick-start) to install dependencies and build Chronoscribble. Use a separate workspace when experimenting with data.

```powershell
. .\.venv\Scripts\Activate.ps1
$env:CHRONOSCRIBBLE_DATA_DIR = '.test-workspace\dev'
$env:CHRONOSCRIBBLE_PORT = '32142'
npm start
```

Activation selects the virtual environment's Python for npm scripts. Restart the service after changing Python or its source contracts. Build after changing the UI or renderer fonts. Running `python -m apps.local` before the frontend build starts the API with the browser UI and renderer fonts unavailable. See [Architecture](architecture.md) for the source layout.

## Run checks

With the virtual environment active, install the browser once and run the full application check.

```powershell
npx playwright install chromium
npm run check
```

| Command                | Scope                                                                                       |
| ---------------------- | ------------------------------------------------------------------------------------------- |
| `npm run format:check` | Prettier check for application, test, and contract code                                     |
| `npm run typecheck`    | TypeScript type checking                                                                    |
| `npm test`             | TypeScript unit tests                                                                       |
| `npm run build`        | Contract type generation, type checking, browser build, and renderer font staging          |
| `npm run contracts:generate` | Regenerate TypeScript types and settings constants from JSON                           |
| `npm run test:backend` | Python API and SQLite integration tests, including import, diagrams, and backup and restore |
| `npm run test:e2e`     | Playwright checks for Chromium, including responsive layout and accessibility               |

Build before running the backend or browser suite on its own. The browser suite starts its own Python service on an ephemeral port with a temporary workspace. Backend and browser checks cover import without permission, explicit Analyze via a loopback test provider, and saved results. CI records the tested commit and runtime file digests after Windows checks pass. [GitHub Actions workflow](../.github/workflows/ci.yml).

## Measure semantic analysis

Install the optional embedding runtime and pinned public E5 model. The installer places model files under the local workspace directory.

```powershell
.\.venv\Scripts\python.exe -m pip install -r apps/local/requirements-semantic.txt
.\.venv\Scripts\python.exe tools/install_semantic_model.py
.\.venv\Scripts\python.exe -m tools.benchmark_semantic --split dev
```

The offline runner measures source parsing, sentence alignment and the embedding boundary baseline. Use `--split holdout` after freezing parameters. Add `--live` to compare the three-run Jev and LLM results with the dedicated `CHRONOSCRIBBLE_BENCH_PRIMARY_URL`, `CHRONOSCRIBBLE_BENCH_PRIMARY_MODEL`, `CHRONOSCRIBBLE_BENCH_JEV_MODEL` and `CHRONOSCRIBBLE_BENCH_JEV_KEY` settings. The existing optional primary preset and key also apply. The live runner sends the authored benchmark corpus and records costs when the provider reports them.

The live report includes model IDs, p95 request latency, cost per accepted note when all prices are available, and false merge rate. Calibration uses raw probabilities before applying thresholds. Each task reports the multiclass Brier score, top-choice expected calibration error over ten equal-width bins, abstention rate and unscored count. Missing probabilities and ambiguous or unmatched gold labels stay unscored. The relation fixture stores triples in source, kind, target order. Earlier reports that interpreted the middle field as the target need a new run.

On 14 December 2026, the Windows offline run aligned 35/35 development units and 40/40 hold-out units. The hold-out baseline matched 7 of 8 annotated boundaries and proposed 20 boundaries in total. One hold-out sentence carried an additional idea beyond the main sentence label. These results cover source preparation and embedding boundaries. Engine selection requires live decisions.

## Measure Jev topic suggestions

Run the three comparison arms against the [synthetic Vietnamese and English corpus](../tests/fixtures/jev-gold.json). The default run starts a temporary workspace and simulates provider responses, including classifier overload and extraction repair.

```powershell
.\.venv\Scripts\python.exe -B -m tools.benchmark_jev
```

The worker analyzes the same source revision with Jev off, with the suggestion available only for review, and with the suggestion included in `topicHint`. For the last two arms the runner also reverses the Jev options. Quality and latency summaries use the original order. Compare `calls` across arms and use `orderCheckCalls` for the additional requests. Before interpreting extraction differences, check that both primary probes agreed on schema support and consult `hintPairs` to see how often the two Jev arms selected the same topic.

The JSON includes configured and provider-reported model IDs when available, prompt and schema hashes, results by language, and draft chunks for manual review of claims and quotations. Precision and recall compare names and relation triples against the fixture rubric. Assess semantic support against the passage during review. The simulated results verify the harness and worker behavior. G-02 uses measurements from real models and a representative human-labeled corpus.

For a live run, set `CHRONOSCRIBBLE_BENCH_PRIMARY_URL` and `CHRONOSCRIBBLE_BENCH_PRIMARY_MODEL` to an OpenAI-compatible connection. Supply `CHRONOSCRIBBLE_BENCH_PRIMARY_KEY` if that endpoint requires a key. Set `CHRONOSCRIBBLE_BENCH_PRIMARY_PRESET` if the profile uses a named preset such as `ollama` or `openrouter`. The default is `custom`. Set `CHRONOSCRIBBLE_BENCH_JEV_MODEL` to a versioned TypeSafe model ID and provide its key through `CHRONOSCRIBBLE_BENCH_JEV_KEY`. Run the same command with `--live` to send the bundled corpus to those providers. Provider charges can apply. The report includes `usage.cost` when returned. For token-only responses, apply the provider's rates to the reported token counts.

## Measure draft outline recovery

The [labeled corpus](../tests/fixtures/structure-gold.json) has seven documents with 26 outline boundaries. Five documents also label 15 term occurrences. Boundaries match by exact source start. The report gives boundary precision, recall and F1, plus parent accuracy among matched boundaries. Exact agreement and mean pairwise Jaccard measure stability of boundary sets, boundary-parent pairs, and selected term sets. Failed runs are reported and omitted from the corresponding stability comparisons.

Run Qwen over the local corpus with a fixed seed. The runner sends `seed` and `temperature=0` to the local Ollama Chat Completions endpoint and records the installed model digest. Save the reports in `.qa-workspace/structure-recovery/` so they survive Playwright runs.

```powershell
python -m tools.benchmark_structure --ollama qwen3.5:9b --seed 42 --repeats 3 --output .qa-workspace/structure-recovery/structure-seeded-local.json
```

For an authorized Jev comparison, use the workspace's saved OpenRouter System One connection. The live stages use exactly the eight labeled boundaries in the original Vietnamese chat, Vietnamese prose, and English chat samples. The runner checks the three texts against pinned hashes before opening a live request. The PDF and expanded fixtures stay local. The candidate stage reuses the local model outputs and sends only candidate names with exact source anchors in those three texts. The report compares code proposals, Qwen proposals reviewed by Jev, and the combined production path.

```powershell
python -m tools.benchmark_structure --workspace .chronoscribble-python/workspace.sqlite --phase outline --repeats 3 --output .qa-workspace/structure-recovery/structure-jev-outline.json
python -m tools.benchmark_structure --workspace .chronoscribble-python/workspace.sqlite --phase candidates --repeats 3 --proposals .qa-workspace/structure-recovery/structure-seeded-local.json --output .qa-workspace/structure-recovery/structure-jev-candidates.json
```

## Measure evidence-review flags

The [synthetic evidence corpus](../tests/fixtures/jev-evidence-gold.json) tests whether the quoted text supports a stated relationship. It includes negation, reversed direction, omitted conditions, and cases where evidence exists only outside the selected quote. The runner uses the production extraction schema and quotation validator before asking Noul. A request contains the relationship and the original matched quotations.

```powershell
.\.venv\Scripts\python.exe -B -m tools.benchmark_jev_review
```

The default uses simulated probabilities. Add `--live` with `CHRONOSCRIBBLE_BENCH_JEV_MODEL` and `CHRONOSCRIBBLE_BENCH_JEV_KEY` to send the bundled synthetic quotations to TypeSafe. This run uses Jev alone. The report gives precision and recall for review flags by threshold and language, the Brier score, and provider usage where available. Failed or malformed answers remain unscored. Compare the number of unsupported claims missed with the number of supported claims flagged. Every threshold in this report is an experiment. The application still requires the user to review claims. [TypeSafe Noul](https://docs.typesafe.ai/primitives/noul)

## Measure document quality

Run the same labeled corpus before and after a change. The Python suite checks controlled cell assignment, empty and ragged rows, parent selection, and exact anchors without network access.

```powershell
.\.venv\Scripts\python.exe -m tools.benchmark_documents --output .qa-workspace/document-quality/source.json
```

For the independent public sample, download the exact URLs in the manifest into `.qa-workspace/document-quality/corpus` using their `file` names. Pass the manifest to the runner. It verifies the SHA-256 digest before parsing. The report compares PDF reading order on the annotated page and table preservation on the ruled comparison fixture. Playwright owns `test-results`, so store benchmark reports in the quality workspace.

```powershell
.\.venv\Scripts\python.exe -m tools.benchmark_documents --corpus tests/fixtures/document-quality-public.json --chunk-sizes 1600 3200 6400 --output .qa-workspace/document-quality/public.json
```

Use the paired model run to compare adding `nodePlan` to the same source and prompt. The runner calls the installed local Ollama model through the app's compatible adapter. It records seed, model digest, runtime version, output budget, latency, failures, grounded term and parent scores, and agreement between scored repeats. The report is written as requests finish. Require `complete: true` for a completed run and retain failed requests in the denominator. [Recorded measurements](evidence/document-quality.md).

```powershell
.\.venv\Scripts\python.exe -m tools.benchmark_documents --phase model --model qwen3.5:9b --seed 42 --repeats 2 --output .qa-workspace/document-quality/model.json
```

## Check an external corpus

Use a ZIP with documents in `docs/` and expected concepts in `eval/ground_truth.json`. The runner sends the files through the runtime upload API in a temporary local workspace. It compares downloaded originals byte for byte and tests whether each literal gold term finds its source. The report includes each import result and the archive checksum. `--copies` repeats the imported text in a second notebook for search timing.

```powershell
.\.venv\Scripts\python.exe -B -m tools.check_corpus "path\to\chronoscribble-test-corpus.zip" --copies 100
```

On 3 December 2026 the supplied archive (`c15b13e1d87c7bd6cbef14970d45a53dfb579a934943a433a275bed5da45e2b0`) yielded nine readable sources with exact original downloads, five unsupported-format responses, and one empty-file response. All 39 literal source checks and the separate accepted-alias check passed. Model inference, grouping and diagram quality require their own evaluations.

With 900 corpus-derived sources and 595,428 code points on SQLite 3.45.1, p95 over 45 repeated search requests fell from 156 ms to 29 ms. The initial query in that notebook took about 194 ms with index construction, compared with about 144 ms for the scan. These timings describe the measured machine and corpus.

## Change the specification


For requirement changes, update the owner document, canonical contract, requirement and work-package records, and acceptance tests together. Use the [product specification](../README.md#product-specification) for the source authority order and the [delivery plan](spec/15-delivery-plan.md) for verification. Test changes that write data across notebook boundaries, retries, concurrency, rollback and restart as applicable. Record the commands run and any missing evidence.

Install `tools/requirements-specs.txt` in a separate Python environment and run `python tools/check-specs.py` from the repository root. CI uses the same command. To refresh the documentation inventory after editing files in `docs/spec/`, run `python tools/check-specs.py --update-manifest`.

## Optional local documentation graph

Graphify outputs are local in `graphify-out/`. Use `python tools/graphify_docs.py status` to check freshness and `python tools/graphify_docs.py trace FR-20` for named requirements, work packages and acceptance tests. Read the original sources before making a decision.

To rebuild, use the Graphify skill to extract all added or changed sources from the status output into JSON chunks. Run `tools/graphify_docs.py build --semantic <chunks>` with a Python interpreter that has Graphify installed. When present, `graphify-out/.graphify_python` records that interpreter. The builder requires fresh extraction for changed sources. Share generated graphs through a separate artifact when needed.
