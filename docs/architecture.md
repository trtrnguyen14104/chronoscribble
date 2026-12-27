# Architecture

Chronoscribble runs as a local web app. A Python 3.11 service built with aiohttp serves the compiled React UI and the `/api/v1` routes on the same origin at `127.0.0.1`. The launcher exchanges a one-time token for a browser session. Write requests use the session, origin checks, and a CSRF token.

## Source layout

| Path                                            | Responsibility                                                                                       |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| [`apps/web/`](../apps/web)                     | React and TypeScript UI for the library, reader, graph, diagrams, and settings.                      |
| [`apps/local/`](../apps/local)                 | HTTP service, workspace migrations, import, extraction worker, diagram rendering, and backup and restore. |
| [`packages/contracts/`](../packages/contracts) | Runtime OpenAPI, JSON Schemas, configuration defaults, renderer manifest, and SQLite DDL.            |
| [`packages/frontend-domain/`](../packages/frontend-domain/) | TypeScript types and helpers for browser review, Markdown selection, and diagram layout. |
| [`tests/`](../tests)                           | TypeScript unit tests, Python integration tests, and Chromium browser checks.                        |

Python reads the OpenAPI, JSON Schemas, migrations and prompt from `packages/contracts/`. At startup, it checks that each runtime operation has a registered handler. The service can start in API-only mode from source. The frontend build generates shared TypeScript types, writes the browser UI to `dist/web/` and stages fonts in `dist/renderer/` for local export and portable backups. [Canonical contracts](../packages/contracts/) · [Build commands](development.md#run-checks).

## From source to notebook

1. The service validates an import, keeps the original bytes as a SHA-256-addressed blob, and stores normalized text as a source revision with chunks in SQLite. [Import service](../apps/local/sources.py).
2. The reader loads that revision and uses saved anchors to navigate between a concept and its source. Notes, topics, and graph data are part of the notebook. [Reader navigation](../apps/web/src/source-context.ts).
3. An explicit Analyze request starts a job on the Python worker after permission checks. The semantic worker checkpoints decisions and notes, then publishes draft nodes, relations and source anchors together. [Extraction worker](../apps/local/extraction.py).
4. The service builds a diagram scene from existing concepts and relationships. Saved scene versions supply the input for local SVG and PNG rendering. [Diagram service](../apps/local/diagrams.py).

The workspace contains `workspace.sqlite`, source blobs, staged uploads, launcher files, and artifacts. A full backup snapshots SQLite and packages the referenced blobs and renderer assets. Restore verifies and stages the archive before switching the active workspace. [Workspace implementation](../apps/local/workspace.py), [backup](../apps/local/backup.py), [restore](../apps/local/restore.py).

## API and implementation status

The [runtime v0.2 specification](runtime-v0.2.md) tracks the Windows alpha. The [Python dispatcher](../apps/local/server.py) registers its operations. Use [implementation status](IMPLEMENTATION.md) for coverage and the [product specification](../README.md#product-specification) for requirements and acceptance criteria.

## Document analysis decisions and evaluation

Status on 10 December 2026 is provisional. FR-04 and FR-05 govern parsing and source anchors, FR-06 and FR-07 govern extraction and draft publication, and FR-09 and QA-01 govern identity and grounding. Use results by layout, language, document type and failure mode when changing the pipeline. Keep user reports as regression cases and independently authored documents as the comparison set. [Requirements](../packages/contracts/requirements.json) · [Current measurements](evidence/document-quality.md).

| Stage | Responsibility | Evidence required for a change |
|---|---|---|
| Import and parse | Validate format and preserve immutable bytes, normalized text and page or cell locators | Text and reading-order accuracy, cell association, empty or unreadable dispositions, latency and memory on real sources |
| Chunk and plan | Define quotable ranges, source-backed node destinations and parent candidates | Boundary coverage, correct parents, wrong assignments, ambiguous cases and anchor validity across chunks |
| Optional classifier and extraction model | Score ambiguous suggestions or generate draft content with quotations | Paired runs with frozen prompt, schema, inputs and model profile. Record precision, recall, latency, usage and every failed or truncated request |
| Identity and publication | Apply source rules, store each accepted range, keep uncertain mappings reviewable and write atomically | Known false merges, exact anchors, repeated-run agreement, retry, cancellation and preservation of user revisions |
| Graph and reader | Display saved structure and make quotations reachable | UI behavior and provenance checks on verified graph outputs |

The current position-aware PDF parser and pypdf's default text order are distinct options. The measured comparison shows a reading-order advantage for default text on the annotated two-column page and a table preservation advantage for the current parser on the ruled grid. A format-aware parser decision requires a broader sample with ground truth for both properties. A third candidate is a local layout and table adapter such as Docling. Benchmark it under the same page-level checks and measure installation, latency, peak memory, failure behavior and citation mapping before considering adoption. OmniDocBench and DocLayNet provide public layout evidence. PubTables-1M distinguishes content, topology and location, which are separate requirements for table evidence. [PDF comparison](evidence/document-quality.md#pdf-strategy-comparison) · [Docling](https://arxiv.org/abs/2408.09869) · [OmniDocBench](https://openaccess.thecvf.com/content/CVPR2025/html/Ouyang_OmniDocBench_Benchmarking_Diverse_PDF_Document_Parsing_with_Comprehensive_Annotations_CVPR_2025_paper.html) · [DocLayNet](https://arxiv.org/abs/2206.01062) · [PubTables-1M](https://openaccess.thecvf.com/content/CVPR2022/html/Smock_PubTables-1M_Towards_Comprehensive_Table_Extraction_From_Unstructured_Documents_CVPR_2022_paper.html).

Use the same normalized source contract at each backend boundary. Parser output can change only through a versioned revision with reproducible anchors. A timeout leaves the readable source and source-backed drafts available. Keep the source/model phases measurable independently. Prefer fixes to a shared format rule that improve an independently labeled category and pass the existing regressions. Expand multi-column, rotated and scanned PDFs, sparse and spanning tables, real Vietnamese sources and long unstructured documents before setting thresholds for those categories. G-02 and G-04 remain open. [Release gates](spec/18-risks-gates.md#decision-gates).

The larger chunk sizes tested locally reduced split blocks and repeated plain-text input. Keep the current target until grounded model extraction, context limits and latency can be compared at the larger size. Treat deterministic reading order, node assignment and model output as separate measurements. [Chunk probe](evidence/document-quality.md#chunk-size-comparison).

The source planner assigned both explicit parents before model extraction. Supplying those decisions to the local model increased valid parent outputs from 0/4 to 4/4 across paired repeats. Both prompt variants timed out on the unmarked prose. Keep the deterministic decisions for explicit structure and record prose coverage separately from structured cases in model evaluations. [Paired model experiment](evidence/document-quality.md#local-model-and-source-planning).

## Semantic analysis boundaries

Manual analysis with Jev can recover a draft outline before the shared semantic pass. Explicit outline-only requests and retries of older chunk jobs retain their saved behavior. The [worker](../apps/local/semantic_analysis.py) coordinates the stages and owns the publication transaction.

- [Decision policy](../apps/local/decision_policy.py) validates choices, retains uncertainty and ranks accepted evidence.
- [Graph resolution](../apps/local/semantic_graph.py) groups ideas, rejects conflicting parents and cycles, and matches prior ownership. [Publication](../apps/local/semantic_publication.py) verifies anchors and persists the resulting nodes, claims and topic links.
- [Provider transport](../apps/local/provider_transport.py) owns connection pools, HTTP errors and retry timing. [Model settings](../apps/local/model_settings.py) owns credentials, consent, provider payloads and metering.
- The [credential vault](../apps/local/vault.py) selects the Windows DPAPI adapter. Unsupported systems reject secret operations. Python HTTP fixtures can inject a process-local test vault. It is unavailable through the application settings and API.
