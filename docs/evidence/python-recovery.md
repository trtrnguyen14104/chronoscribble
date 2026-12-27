# Local runtime verification

29 November 2026. The candidate was in the working tree. Windows checks used a separate copy of Git-visible files, installed from the lockfile with `npm ci --offline`, and ran `npm run check`. HEAD `6b4449d` held only LICENSE. These results apply to that review candidate. GitHub CI records a SHA when run on a commit.

## Review findings and evidence

| Area | Behavior and evidence |
|---|---|
| Import independent of models | Pasted text, TXT, Markdown, and PDFs with a text layer use independent ingestion. A test granted and revoked access between upload and finalize and still imported with zero extraction jobs and provider calls. [Import](../../apps/local/sources.py) · [Python test](../../tests/python/test_analysis.py) |
| Worker and review | One source per job and up to 32 chunks. The worker checkpoints and resumes across restart. Cancellation or revoked permission prevents further sends and discards late results. Users select contents and claims to commit. Quotations match the exact revision, missing or ambiguous items are rejected, and replay returns the same IDs. [Worker](../../apps/local/extraction.py) · [Chromium](../../tests/ui/application.spec.ts) |
| Data compatibility | Migration 1 takes a SQLite snapshot on first open, preserves sources, and clears permissions granted under old import behavior. Restore migrates recognized schemas in staging and preserves the pre-switch workspace. Tests cover a Python v2 fixture, same-format ZIP with another appVersion, and simulated disk-full during snapshot. [Migration](../../apps/local/migrations.py) · [Restore](../../apps/local/restore.py) |
| Contract | 69 operations had handlers and HTTP smoke coverage. Settings use `/settings/model`. The bundle ships matched UI and API and removed old extensions and unhandled screens. CI checks operation and handler parity and records commit evidence. [OpenAPI](../../packages/contracts/openapi.json) · [CI](../../.github/workflows/ci.yml) |
| Release scope | Runtime v0.2 and spec v0.1 share requirement IDs. The alpha supports compatible analysis with Jev off. Linking, merge, split, undo, Study Map, and full gate acceptance remained P1 targets. [Runtime v0.2](../runtime-v0.2.md) · [Recovery plan](../architecture-recovery-plan.md) |

## Windows checks

- `npm run check` covered formatting, TypeScript, production build, 11 TypeScript tests, 18 Python backend tests, and 4 Chromium tests. Chromium reopened the draft quotation and ran axe at 390 px. A bundle startup test omitted Node from PATH.
- `python tools/check-specs.py` ran 535 archived specification checks and validated the runtime OpenAPI. `python tools/graphify_docs.py status` matched 60/60 SHA-256 values. The tested OpenAPI SHA-256 was `af47c7f7dfd6733e0e8f4246a75e38e830a6e9af034347125487d0acc1f38fe6`.
- Backend and Chromium used temporary workspaces, synthetic data, and a simulated loopback provider. A heading hierarchy failure on the review screen was fixed and rerun. The working workspace, local archive, and HTML file named `install.sh` were excluded from the staging list.

## Real model run

Ollama 0.40.19 ran on loopback with `qwen3.5:9b`, digest `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`. The compatible preset specified `reasoning_effort=none`. The first measured probe with that option took 17.55 seconds and reported structured output support. The prior probe timed out. Synthetic documents went through the real Python API. [Ollama settings](https://docs.ollama.com/api/openai-compatibility#v1chatcompletions).

| Case | Result | Time |
|---|---|---|
| Vietnamese MQTT and Publish/Subscribe | Passed on the first call. Three concepts had quote anchors and the expected `uses` relation was missing | 135.41 seconds |
| English MQTT, Publish/Subscribe, and HTTP negation | Worker received both responses. Validation rejected the initial output and repair. Job ended `MODEL_OUTPUT_INVALID` | 122.81 seconds |
| English after retaining JSON Schema on repair | Ollama returned a server error during the probe and Python returned `502 MODEL_UNAVAILABLE`. The run stopped before sending synthetic text | Extraction unmeasured |
| English once Ollama responded again | Probe passed at 17.06 seconds. The first output passed validation and correctly included MQTT `uses` Publish/Subscribe, but incorrectly inferred an `alternative` relation from HTTP negation | 90.58 seconds |

G-02 remained open. Two cases showed that the worker could receive and store drafts while also missing or misclassifying relations. The review screen requires claim selection before commit. A broader gold corpus, approved quality and latency thresholds, and peak RAM and VRAM measurements remained open. Migration support applies to verified workspace and ZIP schemas. Support for additional formats requires authenticated fixtures. Power-loss rehearsal, RPO/RTO, a hard PDF memory cap, and retention policy remain under the relevant gates.

## Manual review

Use an isolated workspace to create a notebook, import before setting up a model, read, and write a note. Configure a test connection or local Ollama, grant permission, and select **Analyze** on a document. Open the quote from review, deselect unsupported items, and save. Check snapshots and backup and restore on copies of the data. Review the staging list before a commit. [Development guide](../development.md).
