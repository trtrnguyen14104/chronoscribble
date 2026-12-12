# Chronoscribble architecture and technical plan

Proposal v0.1 · 30 November 2026 · Windows alpha, runtime v0.2

The findings in this assessment describe the build reviewed on 30 November 2026. The architecture diagram reflects the Windows alpha on 12 December 2026. [Runtime specification](runtime-v0.2.md)

Chronoscribble helps learners turn documents into notes, concepts, and relationships they can trace back to the source. Learners should be able to read and organize a document as soon as it is imported, understand the analysis status, and add only reviewed items to the graph. The architecture needs to protect that workflow when the model is slow, the network is unavailable, the model returns incorrect results, or the user revokes permission to send data. [Product goals](spec/01-product-requirements.md) · [Runtime specification](runtime-v0.2.md)

**Proposal to proceed with the existing modular monolith, subject to the release criteria below.** Keep React, Python, SQLite, and local files for P1. Prioritize reproducible releases, the workflow from import to graph, the accuracy of reviewed data, and control over what data leaves the workspace. The measurements below inform decisions about making Jev the default, raising limits, and closing release gates. [ADR-0005](adr/0005-python-local-service.md) · [Release gates](spec/18-risks-gates.md)

## Scope and decision sources

| Source | What it governs | Limits |
| --- | --- | --- |
| Confirmed product decisions and requirements | One workspace owner on one device, bilingual support, source provenance, and optional diagrams generated in code | Commercial quotas, minimum hardware, and performance targets remain open. [Decisions](spec/00-control-decisions-glossary.md) · [Requirements](spec/01-product-requirements.md) |
| ADR-0005, ADR-0006, ADR-0007, and repository contracts | The Python runtime, permission to send documents, provider selection, and API and data compatibility | Contracts and tests must change alongside approved behavior. [ADR index](adr/README.md) · [Contracts](../packages/contracts/) |
| Runtime, source code, and executable tests | Windows alpha behavior and the implemented data flows | Tests with simulated providers verify workflows and invariants. Real-model quality and hardware capacity require separate evidence. [Runtime v0.2](runtime-v0.2.md) · [Tests](../tests/) |
| P1/P2/P3 specification and prototype evidence | The next work to prioritize and the test cases to retain | Historical Node and model results apply to the recorded configurations. [Traceability](spec/17-traceability.md) · [Python evidence](evidence/python-recovery.md) |

Use the precedence order in the README when sources disagree. Code and tests describe the reviewed build. Confirmed requirements describe what the next build must achieve. This assessment informs implementation decisions. The accepted ADRs remain in effect. [Source precedence](../README.md#product-specification)

**P1** covers notebooks, sources, authorized extraction, evidence review, the knowledge graph, diagrams, and data recovery. **P2** adds quizzes based on reviewed knowledge. **P3** covers agents, MCP, connectors, and commercial services. Study Map has a separate draft contract. Adding query-driven RAG for answering questions about documents requires its own problem definition, test data, and release decision. [Phases](spec/01-product-requirements.md#phases) · [ADR-0007](adr/0007-canonical-contracts.md)

## Architecture of the current Windows alpha

```mermaid
flowchart LR
  U["Learner"] --> UI
  subgraph Device["User device and workspace"]
    UI["React · library, reader, review, graph"]
    subgraph Service["Python / aiohttp service"]
      API["Loopback API · sessions and permissions"]
      Ingest["Source import and revisions"]
      Worker["Analysis worker · source planning and extraction"]
      Models["Model connections and provider calls"]
      Knowledge["Knowledge · evidence and graph projection"]
      Render["Versioned scenes · SVG/PNG"]
      Recovery["Backup and staged restore"]
      API --> Ingest & Worker & Models & Knowledge & Render & Recovery
      Worker --> Models
    end
    Parser["PDF parser subprocess"]
    DB[("SQLite · workspace data, drafts and job state")]
    Files[("Local blobs and artifacts")]
    LocalModel["Ollama / LM Studio over loopback"]
    UI -->|"Same origin · /api/v1"| API
    Ingest --> Parser
    Ingest --> Files & DB
    Worker -->|"Saves draft notes, edges and checkpoints"| DB
    DB -->|"Saved knowledge and drafts"| Knowledge
    Knowledge -->|"User edits"| DB
    Models -->|"Extraction requests"| LocalModel
    Render --> DB & Files
    Recovery --> DB & Files
  end
  Models -->|"Authorized passages and extraction context"| Remote["Remote generative provider"]
  Models -->|"Authorized topic suggestion and outline recovery requests"| Jev["Optional Jev classifier · remote connection shown"]
```

The worker can publish drafts from explicit headings and recognized tables before making a model request. It saves each chunk's validated contributions and checkpoint in one transaction. The graph projection reads those saved drafts from SQLite, so they can appear while analysis is still running. [Source drafts](../apps/local/extraction.py#L738) · [Chunk publication](../apps/local/extraction.py#L811) · [Graph projection](../apps/local/graph.py#L79)

With permission, Jev can receive the document title, an opening excerpt, and candidate notebook topics for a topic suggestion. On manual Analyze or Reanalyze, it can also receive excerpts from multiple locations and candidate headings to judge ambiguous outline boundaries and parents. The configured primary model extracts concepts. An offline profile uses loopback inference with Jev disabled. [Topic suggestion](spec/06-qwen-extraction.md#topic-classification-and-typesafejev) · [Draft outline recovery](spec/06-qwen-extraction.md#draft-outline-recovery) · [Runtime specification](runtime-v0.2.md#local-workflow)

| Component | Responsibility | References |
| --- | --- | --- |
| UI and API | The UI tracks user actions and displays progress. The dispatcher authenticates sessions, validates requests against schemas, and routes them to the responsible module. | [UI](../apps/web/src/App.tsx) · [Dispatcher](../apps/local/server.py#L152) |
| Sources and provenance | Import stores the original bytes by SHA-256 and creates an NFC-normalized text revision, chunks, and source locators. The PDF parser runs in a subprocess with a timeout. | [Import](../apps/local/sources.py#L19) · [Data formats](spec/05-ingestion-provenance.md) |
| Models and analysis | Manages endpoints, models, permissions, connection probes, and provider calls. The worker tracks the source and connection revisions, leases, and checkpoints. | [Model settings](../apps/local/model_settings.py#L125) · [Worker](../apps/local/extraction.py#L719) |
| Knowledge and graph | Stores concepts, content, claims, evidence, and topics. The visible graph is a notebook-scoped projection that includes published drafts. Python assigns canonical IDs when saving. | [Notebook content](../apps/local/notebook_content.py) · [Projection](../apps/local/graph.py#L79) · [Draft publication](../apps/local/extraction.py#L571) |
| Diagrams | Manages scope, scene versions, layout, and exported artifacts. Preserves the mapping from stored data to its visual representation. | [Diagrams](../apps/local/diagrams.py) · [Renderer](../apps/local/scene.py) |
| Workspace and recovery | Manages SQLite WAL, exclusive workspace ownership by one process, migrations, snapshots, and workspace switching through staging. | [Workspace](../apps/local/workspace.py#L46) · [Migrations](../apps/local/migrations.py) · [Backup](../apps/local/backup.py) · [Restore](../apps/local/restore.py) |

## Data, interfaces, and trust boundaries

This section describes the 30 November review baseline. [Current runtime behavior](runtime-v0.2.md#local-workflow)

| Data or interface | Source of truth and consistency rules |
| --- | --- |
| Sources, revisions, chunks, and evidence | Blobs hold the originals. SQLite holds metadata and text by revision. A quote must map to its exact text range. String matching verifies the location. The reviewer verifies meaning and relationship direction. [DDL](../packages/contracts/storage-v2.sql#L31) · [Validator](../apps/local/extraction.py#L24) |
| Jobs and graph | Jobs and drafts exist before commit. When the user confirms, the transaction writes knowledge, revisions, the change set, and outbox entries. Replaying a commit returns the saved result. The worker makes network calls outside the write transaction. [Commit](../apps/local/extraction.py#L342) · [Consistency](spec/11-jobs-consistency.md) |
| Scenes and backups | Scenes have independent versions, and exports use the selected version. ZIP format 2 contains a snapshot and referenced blobs. Restore validates in staging, switches the workspace, and retains the previous copy for recovery. API v1, SQLite schema 2, the migration ledger, and the ZIP format are versioned separately. [Runtime](runtime-v0.2.md#workspace-and-backup-formats) |
| HTTP and job progress | The runtime OpenAPI contract must match the registered handlers at startup. The browser polls job status and uses revisions or idempotency keys where the contract requires them. The internal outbox records changes in the same transaction. [API](../packages/contracts/openapi.json) · [Dispatcher validation](../apps/local/server.py#L90) · [Analysis status](../apps/web/src/SourceAnalysis.tsx) |
| Sessions and sensitive information | The service binds to loopback, checks Host and Origin, uses a one-time bootstrap token and an HttpOnly cookie, and checks CSRF tokens on writes. DPAPI CurrentUser protects keys. SQLite and ZIP files hold readable documents subject to operating-system file permissions. ZIP backups omit keys, sessions, and permissions to send data. [Sessions](../apps/local/server.py#L270) · [Vault](../apps/local/vault.py) · [Backup](../apps/local/backup.py#L47) |

Each transfer out of the workspace crosses a trust boundary. The payload inventory, destination, and connection revision must match what the user confirmed. Validate topic names, documents, model output, and archives at the boundary. Deletion policy covers originals, derived data, scenes, and older backups. Claims about purge, recovery, and offline operation require corresponding test evidence. [Security and privacy](spec/12-security-privacy.md)

## User workflows and recovery conditions

| Scenario | Behavior at review | Criteria before expansion |
| --- | --- | --- |
| Import and read offline | File imports go through upload, transfer, finalization, and parsing. The document is readable after import. The user starts analysis separately. PDFs without a text layer report a clear error. | Imported sources become ready and the provider call count stays at zero during import, including when the provider is unreachable. Show the next action in the document list. T-01/T-03/T-04/T-32. |
| Analyze and review | Verify the connection and grant permission, then create a job for one source revision. The worker optionally calls Jev when topics exist, calls the primary model, saves checkpoints, and presents the draft for review. | Distinguish permission, queued work, active calls, partial results, drafts ready for review, and saved results. Retry and cancellation must avoid duplicate records. T-06/T-07/T-21/T-45/T-47. |
| Change the connection or revoke permission during a run | The worker rechecks the lease, permission, and revision before sending and before writing. It interrupts in-flight requests when possible and discards late results. | Test with two endpoints. Hold a request open and change the connection while it is pending. Data sent before revocation remains subject to the recipient's policy. T-29/T-45. |
| Invalid evidence or duplicate concepts | A quote that cannot be located unambiguously blocks the corresponding item. In the reviewed build, committing the selected items creates new concepts. | Before releasing concept linking, add semantic review, preserve distinct meanings, remap references, and test transactional undo. T-07/T-09/T-30/T-31. |
| Restart after power loss or restore a ZIP | The worker reads checkpoints. Restore validates the format and journals the workspace switch. | Rehearse on copies with a full disk, interruptions during copy or switch, and concurrent writes. Measure RPO and RTO on representative data. T-20/T-21/T-33/T-38. |

[Acceptance scenarios](spec/16-acceptance-testing.md) · [Analysis tests](../tests/python/test_analysis.py) · [Backend tests](../tests/python/test_local_backend.py)

## Findings to address

| Priority | Finding and impact | How to verify the fix |
| --- | --- | --- |
| High · release | **The reviewed build could not be reproduced from HEAD.** At the time of review, commit `6b4449d` tracked only LICENSE. Code, contracts, and tests were in the working tree. CI could record digests for a commit. The local results applied to the working tree. [CI](../.github/workflows/ci.yml) · [Release evidence](../tools/release-evidence.py) | Review the file list, exclude live workspaces and sensitive information, and run from a clean checkout of a commit that includes the lockfile and fixtures. Record the source hash, build artifact, and results. G-01/G-05. |
| High · before making Jev the default or expanding inference availability | **End-to-end quality evidence for the default configuration was missing.** In a historical Qwen report, an English sample passed schema validation but produced an incorrect relationship from a negated sentence. Recent Jev fallback tests used a simulated provider. G-02 remained open. [Model evidence](evidence/python-recovery.md#real-model-run) · [Jev tests](../tests/python/test_analysis.py#L98) | Compare configurations on the same labeled Vietnamese and English documents. Measure extraction quality, topic selection, errors, latency, and cost. Set thresholds before choosing the default. |
| High · before expanding data transfers | **The consent notice did not cover the full payload.** The worker sent suggested topic names to the primary model in `topicHint`. The classifier fallback also sent the title, opening excerpt, and candidate topic names to the primary model. The confirmation screen described the primary model as receiving text and listed the Jev fields separately. [Classification and payload](../apps/local/extraction.py#L160) · [Consent screen](../apps/web/src/ModelSettings.tsx#L998) | Disclose exactly what each destination receives or reduce the payload. Use two simulated providers to inspect requests before and after permission is granted, when the revision changes, and during fallback. SEC-05/10, T-32/T-45/T-47. |
| High · before closing G-04 | **Draft review was further along than canonical identity resolution.** Committing a draft used a transaction and preserved source references. Adding a document about the same term could create a separate concept because commit assigned a new ID. Linking, merge, split, and undo remained P1 work. [Runtime](runtime-v0.2.md#local-workflow) · [Chunk commit](../apps/local/extraction.py#L376) | Implement a reviewed linking workflow that preserves distinct meanings and remaps evidence and relationships. Verify undo before automating identity decisions. |
| Medium · P1 user experience | **The import UI offered no clear next step after import.** Review took place in the reader. When permission was missing, a generic notice directed the user to Settings. The `autoAnalyze` model setting represented permission, and import automation used a separate workflow. [Upload](../apps/web/src/App.tsx#L811) · [Analysis panel](../apps/web/src/SourceAnalysis.tsx) · [Permission contract](spec/10-api-contract.md) | Show a status and next action specific to the cause. Test the user journey from upload to graph, including when Jev fails. |
| Medium · capacity still unmeasured | **Search scanned text in Python, and export rendered synchronously.** Search read concept names and notes, source titles, and source text. It did not query aliases in the reviewed build. Larger datasets could increase latency, and rendering could block API responses. Both effects needed measurement. [Search](../apps/local/notebook_content.py#L197) · [Export](../apps/local/diagrams.py#L280) · [HTTP transactions](../apps/local/server.py#L185) | Verify alias search against FR-19. Measure search, reader, and cancellation responsiveness during export on realistic data volumes. Use the results to decide whether to add a SQLite index or move rendering outside the transaction. |

## Technical decisions and when to revisit them

| Problem | P1 choice | Alternatives and conditions for change |
| --- | --- | --- |
| Local reads and writes with minimal setup | Keep one Python runtime serving the API and React from the same origin. Keep module boundaries for import, inference, knowledge, rendering, and recovery. [ADR-0005](adr/0005-python-local-service.md) | Move the worker into its own process if measurements show CPU or I/O delays in reading and cancellation, or if parser or renderer failures require more isolation. Revisit multiprocess services and centralized infrastructure when requirements for multiple users or devices are confirmed. |
| Preserve evidence links and recover a single workspace | Use relational SQLite and content-addressed blobs with transactions, a workspace owner lock, versioning, and backups. [Data model](spec/04-domain-data-model.md) · [Workspace](../apps/local/workspace.py) | A graph database would add a data store to synchronize and recover. Revisit it only if required graph queries miss measured targets after optimizing projections and SQL. |
| Import PDFs while users read and take notes | Keep import independent of inference. Keep the parser subprocess and existing limits, and store the original bytes and versioned text. [Parser](../apps/local/sources.py#L64) · [Provenance](spec/05-ingestion-provenance.md) | Evaluate local OCR if scanned documents become common. Test character accuracy, citation locations, and RAM. When changing parsing or chunking, preserve stored data and verify older citations. |
| Cancel and resume long-running work | Keep the SQLite queue and one worker for P1, with checkpoints and polling. [Worker](../apps/local/extraction.py) · [Jobs](spec/11-jobs-consistency.md) | Move heavy work to a separate worker when measurements identify a bottleneck. Consider server-sent events if polling proves too expensive or slow. A distributed queue requires a clear workload and recovery requirements across processes. |
| Limit the scope of provider changes | Keep the Chat Completions adapter for generative inference in the tested analysis workflow. Model discovery and native connection probes have separate purposes. Share schemas, permission checks, and retry budgets. [ADR-0006](adr/0006-model-providers.md) | Add native extraction when the existing adapter cannot meet a concrete need. Test the path from probe through commit and verify error reporting. |
| Suggest topics and preserve source coverage | Keep Jev optional. Classify once per document when candidate topics are available, provide a fallback, and let users ignore the suggestion. Analyze every eligible chunk. [Classification](spec/06-qwen-extraction.md#topic-classification-and-typesafejev) | Showing the Jev suggestion for review alone provides a control for measuring the effect of including it in `topicHint`. Reranking or filtering helps select relevant passages when a user asks a question. Measure retrieval and answer quality before choosing lexical, hybrid, or vector retrieval. |
| Move between builds and preserve diagram consistency | Use one runtime contract with corresponding handlers, recognized migrations, versioned scenes, and a renderer that uses bundled fonts. [ADR-0007](adr/0007-canonical-contracts.md) · [Renderer](spec/08-diagrams-render-export.md) | Change the engine or extend the scene format when an actual workflow needs it. Compare export results, compatibility with older scenes, and layout stability before switching. |

## Measurement and operations

- **Source accuracy and meaning.** Keep the structure fixtures and add labeled Vietnamese, English, and mixed-language documents. Include negation, reversed relationships, repeated quotes, and identical names with different meanings. Report concept and relationship precision and recall, citation accuracy, repair rates, and errors by configuration. G-02/G-04. [Evaluation](spec/06-qwen-extraction.md#evaluation-and-gate-g-02)
- **Controlled comparison of Jev configurations.** Hold documents, candidate topics, primary model, base prompt, and schema constant. Compare the default workflow, a workflow that only shows the suggestion for review, and one that includes `topicHint`. Record sample sizes, uncertainty, latency, token use, and fallback count. Score topic selection and extraction separately, including documents with no suitable topic. The owner must approve acceptance thresholds before the results inform a change to the default.
- **Capacity.** At the time of review, the limits were one document per job, up to 32 chunks, and two generation calls per chunk. Classification could add one Jev call and one fallback call. For `C` chunks, the theoretical call limit for a job with classification was `2 × C + 2`, excluding probes and discovery. This calculation bounds call counts. Latency requires separate measurement. Python chunked by code point, while token-based targets were proposed settings. Record page and chunk counts, blob size, node and edge counts, p50 and p95 search and render latency, and RAM and VRAM by profile. [Chunking](../apps/local/sources.py#L39) · [Retries](../apps/local/extraction.py#L211) · [Defaults](../packages/contracts/defaults.json)
- **Diagnostics.** Record request ID, job ID, stage, error code, fallback outcome, and duration. Prioritize usage metering under FR-31 by provider, model, and endpoint. Mark cases where the provider does not return usage. Keep logs limited to operational metadata and omit document content and credentials. [API diagnostics](../apps/local/server.py#L118) · [Usage in the reviewed build](../apps/local/model_settings.py#L229)
- **Release and recovery.** Build the UI and backend from the same commit, run the Windows suite in a fresh workspace, and rehearse restores on copies. Test data migrations against fixtures from older versions and verify how to recover writes made after an upgrade. Confirm supported operating systems and browsers, hardware profiles, RPO and RTO, retention periods, and purge scope before committing to them. [Development](development.md#run-checks) · [G-01/G-05](spec/18-risks-gates.md#decision-gates)

## Sequence before implementation

The steps below use existing work packages. The product owner confirms scope and criteria. UI, backend, and QA owners take responsibility when assigned. The first three steps can proceed in parallel in test workspaces. Decisions about default models, broader data transfers, and published hardware profiles depend on the relevant gates.

| Order and scope | Minimum change and inputs | Evidence to proceed |
| --- | --- | --- |
| 1 · Release baseline · WP-01/14 · QA-08 | Identify a commit containing source code, the lockfile, contracts, and safe fixtures. Use the existing CI workflow. | Build, start, and back up on Windows from a clean checkout. Record the commit SHA and digest in the output. G-01. |
| 2 · Import-to-analysis workflow · WP-03/04/08 · FR-03/07/21/29 | Use existing import status and API data to show the next action where the user needs it. If the UI lacks the data it needs, propose a contract field explaining why analysis is blocked. | Run two end-to-end scenarios starting with a new file, one with a healthy provider and one with missing permission or provider failure. Import completes in both cases. The graph changes only after review. |
| 3 · Permissions and inference data · WP-04/12 · FR-30, SEC-05/10 | Inventory the payloads for the primary provider, Jev, and fallback. Decide context limits before updating the consent screen and tests. | Inspect actual payloads using fixtures. Test cancellation and permission changes during a run. Verify that a Jev failure still allows the authorized workflow to continue. T-32/T-45/T-47. |
| 4 · Quality and canonical identity · WP-05/06/07/14 · FR-06/07/09/11/30, QA-02/03 | Use a reproducible baseline for A/B tests. Complete a reviewed linking workflow using documents in both languages. | Record G-02 results and test preservation of meaning and evidence, atomic remapping, and undo for G-04. |
| 5 · Data and release · WP-09–14 · FR-12–17/19–22 | Measure reading, rendering, and search while jobs run. Test large scenes, older backups, purge, sleep and resume, and a full disk during staging. | Record a Vietnamese SVG/PNG baseline, compare data before and after restore, and confirm operational limits and targets. G-03/G-05. |

The canonical work-package catalog defines detailed scope and order. Quizzes, agents, MCP, and commercial services follow WP-15/16 and their corresponding gates. [Work packages](spec/15-delivery-plan.md) · [Traceability](spec/17-traceability.md)

## Review evidence

| Windows check on 30 November 2026 | Result | Scope of evidence |
| --- | --- | --- |
| `npm run check` | Format, type check, and build passed. All 10 TypeScript, 21 Python, and 5 Chromium tests passed. | The working tree at the time of review. The analysis tests used a simulated provider. |
| `python tools/check-specs.py` | 450/450 checks passed. | Contracts, traceability, fixtures, and document integrity. |
| `git ls-files` | HEAD tracked LICENSE. | The reviewed build needed a candidate commit so CI could reproduce it and record a digest. |

## Criteria for approving a change

1. Describe the user scenario or reproducible failure, the relevant requirement, and the expected outcome. Choose a measurement that fits the scenario.
2. For a decision that is hard to reverse, compare at least two approaches. Account for outgoing data, stored data, cascading failures, operations, and rollback. Record what would change the decision.
3. Define success, timeout, cancellation, and retry behavior. Test what happens when a secondary provider fails, permission is revoked, or a job runs again. Identify which core features remain available in each case.
4. When behavior changes, update the owning specification, contract, fixtures, work package, and acceptance criteria as applicable. For schema changes, verify migration and restore on copies. For AI default changes, use a labeled evaluation set and measurements from the selected profile.
5. Record the commands, environment, and observed results. Close gates with evidence from the candidate build. Give each open item a concrete verification condition.

The plan still needs decisions on representative hardware profiles and document types (G-01/G-02), acceptable quality with and without Jev (G-02), recovery and deletion expectations (G-05), and whether question answering over documents warrants a separate RAG workflow. [Decision gates](spec/18-risks-gates.md)
