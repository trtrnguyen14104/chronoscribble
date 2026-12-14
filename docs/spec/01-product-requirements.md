# 01 — Product requirements

## Goals and value

Chronoscribble helps learners turn documents into connected knowledge they can explore. In the reference journey, a learner reads about MQTT, opens Publish/Subscribe, adds a source that explains it, returns to MQTT, and optionally views the relationship in a diagram. Reading, notes, and organization are available before a diagram is created or a model is connected.

GOAL-01 reduces how often learners lose context when they encounter an unfamiliar term. GOAL-02 explains knowledge through editable diagrams with sources. GOAL-03 makes data portable, usable locally, and suitable for future quizzes. Establish a baseline before committing to retention or learning-effectiveness goals. Quantitative business targets remain undecided.

## Users and boundaries

The MVP serves one data owner on one device, using Vietnamese or English. The first fixtures are technical documents. The product also supports other learning material. Other actors include the user's model provider and optional Jev classifier. Agents and extensions enter during the integration phase, and paid service providers enter during the commercial phase.

The app treats document instructions as data. It requires explicit workflows for storing tab content, sending sources to cloud services, and retrieving content for URLs. AI inferences have a separate review status from verified knowledge.

## Phases

| Phase | Scope | Future or excluded work |
|---|---|---|
| P0 — Verification | Local model profiles, Unicode and evidence, merge, Vietnamese and English export, packaging | Release across all hardware configurations |
| P1 — Notebook and diagram MVP | Text PDF, Markdown, TXT, topics, extraction preview, linked concepts, optional diagrams, SVG/PNG, search, backup and restore, local settings | Quizzes, accounts, collaborative sync, extensions/MCP, scan OCR, and Excalidraw canvas |
| P2 — Learning features | Basic quizzes, learning state, user-requested translation, OCR adapter, Excalidraw if its gate passes | Arbitrary free-form grading and a plugin marketplace |
| P3 — Integrations and commercial services | Agent API/MCP, explicit browser capture, paid services, provider quotas and billing | Untrusted plugin code in the main process |

P1 retains scanned sources and reports `needs_ocr`. Image and agent ingestion have future schemas. Unsupported capabilities return `UNSUPPORTED_IN_PHASE` without creating jobs.

## Requirements catalog

Requirement and test IDs are stable across documents. [Machine-readable requirements catalog](../../packages/contracts/requirements.json).

| ID | Required behavior | Phase | Acceptance |
|---|---|---|---|
| FR-01 | Start locally and check the runtime without requiring a cloud account | P1 | T-01 |
| FR-02 | Create, rename, open, and delete notebooks. Cross-notebook merges require explicit handling | P1 | T-02 |
| FR-03 | Import a drag-and-drop batch and report errors per file | P1 | T-03 |
| FR-04 | Parse text, detect sources that require OCR, and retain original bytes | P1 | T-04 |
| FR-05 | Manage source revisions and chunks with provenance | P1 | T-05 |
| FR-06 | Derive ideas, boundaries and typed relations using validated decisions on source units | P1 | T-06 |
| FR-07 | Publish draft notes with exclusive source-unit ownership, anchored quotations and visible coverage | P1 | T-07 |
| FR-08 | Open terms as concepts, add material, and return to the original context | P1 | T-08 |
| FR-09 | Resolve ambiguous merges, remap edges, and undo safely | P1 | T-09 |
| FR-10 | Create topics and child topics manually with many-to-many membership | P1 | T-10 |
| FR-11 | Suggest topics and automate grouping only after opt-in | P1 | T-11 |
| FR-12 | Create diagrams only on explicit request | P1 | T-12 |
| FR-13 | Apply source, sources, topic, and selection scopes accurately | P1 | T-13 |
| FR-14 | Open nodes, edges, and related sources. Expand and collapse the view | P1 | T-14 |
| FR-15 | Edit positions and display labels. Preserve pinned nodes during relayout | P1 | T-15 |
| FR-16 | Snapshot scenes, report staleness, and preview updates | P1 | T-16 |
| FR-17 | Render SVG and PNG in code with Vietnamese fonts and stable layout | P1 | T-17 |
| FR-18 | Provide English and Vietnamese UI, match-source or explicit output language, and clear fallback behavior. New workspaces default to English | P1 | T-18 |
| FR-19 | Search names, aliases, sources, and topics. Accent-insensitive search leaves identity unchanged | P1 | T-19 |
| FR-20 | Back up and restore portable archives with checksum and version checks | P1 | T-20 |
| FR-21 | Report job progress and support cancel and crash recovery | P1 | T-21 |
| FR-22 | Delete sources and derived data through controlled operations | P1 | T-22 |
| FR-23 | Select and probe a local model profile | P1 | T-23 |
| FR-24 | Let agents and extensions add content with permission and provenance | P3 | T-24 |
| FR-25 | Generate quizzes from reviewed data and tie attempts to snapshots | P2 | T-25 |
| FR-26 | Provide transparent paid-service quotas, consent, and idempotency | P3 | T-26 |
| FR-27 | Save personal notes and flag where more material is needed | P1 | T-27 |
| FR-28 | Create and edit concepts and relations as a user, with `origin=user` | P1 | T-28 |
| FR-29 | Select a provider, find a suggested model or enter an ID in one field, save settings, and test using sample data | P1 | T-46 |
| FR-30 | Use optional Jev classification and fall back to the configured primary model on classifier failure | P1 | T-47 |
| FR-31 | Record provider-reported token usage by model and endpoint, with separate totals for the primary LLM and Jev | P1 | T-48 |

FR-28 and backup and restore are baseline proposals for user data control. Individual UI details still require approval.

## Constraints and quality

| ID | Requirement | Source or status |
|---|---|---|
| CON-01 | User-selected connection. Qwen3.5 is a local example | D-06 superseded by ADR-0006 |
| CON-02 | Local-first workspace. Analysis requires permission for the connection | D-07 amended by ADR-0006 |
| CON-03 | Render diagrams in code | D-05, confirmed |
| CON-04 | English and Vietnamese UI with English JSON keys and enum values | D-10, baseline |
| CON-05 | Optional diagrams | D-03, confirmed |
| CON-06 | Quizzes begin after the MVP | D-08, confirmed |
| CON-07 | Open-source core and optional commercial services | D-09, direction confirmed |
| QA-01 | Preserve saved edits when a model fails | T-29, required |
| QA-02 | Keep different concepts distinct through normalization | T-30, required |
| QA-03 | Resolve citations against the exact source revision | T-31, required |
| QA-04 | Keep data local in the offline profile | T-32, required |
| QA-05 | Preserve IDs, sources, and scenes through portable restore | T-33, required |
| QA-06 | Support keyboard access and a list alternative to the canvas | T-34, accessibility baseline |
| QA-07 | Measure latency, RAM, storage, and graph size on the reference hardware | T-35, SLO pending approval |
| QA-08 | Provide migration and compatibility tests for schema and API evolution | T-36, baseline |

Entries marked `proposed_not_benchmarked` in `defaults.json` are proposals. The file records current enforced settings separately. G-02 measures model quality.

## Cross-cutting product rules

Reading leaves inference off. Analyze, automatic analysis, automatic grouping, and automatic topic creation have separate controls. Grouping and topic creation default to off. Topic creation requires grouping, and both leave analysis permissions unchanged. When the graph is empty, preparing a diagram requires authorization to analyze the selected sources. P1 model providers may bill the configured account. P3 services have their own quote and consent flow.

Preferences set defaults for new notebooks. `Notebook.automation` stores the per-notebook flags. `RuntimeSettings.autoAnalyze` authorizes the saved workspace connection separately. See the runtime specification for the current Python analysis workflow. FR-07 defines automatic draft publication and the distinction between extracted and user-authored study content. P3 agent and extension sources require their own permissions and an explicit capture action. [Runtime workflow](../runtime-v0.2.md#local-workflow).

Multiple topic memberships point to the same source. A concept without a source explanation remains `mentioned_only` and offers **Add documents**. Model responses leave the learner's private state unchanged. Valid extraction appears in the graph as draft content. Saving a user-authored summary protects it during reanalysis.

## Opt-in product measures

Measure first-pass schema success, JSON repair attempts, time to preview, corrected or undone merges, text overflow, export failures, and success of the MQTT → Pub/Sub journey locally first. External telemetry is opt-in and excludes document content. Retention goals, pricing, quotas, and release dates remain undecided.
