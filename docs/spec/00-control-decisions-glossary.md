# 00 — Document control, decisions, and glossary

Version 0.1 · Updated 11 December 2026 · Provisional. Product owner: the user. The implementation owner is still to be assigned. The intended readers are product, design, engineering, QA, and self-hosters.

## Authoritative decisions

| ID | Decision | Source | Status |
|---|---|---|---|
| D-01 | Accept documents through drag and drop, user actions, agents, or suitable connectors | Product discussion | Goal confirmed. Connectors have a separate phase |
| D-02 | Users create topics or receive AI suggestions, and can adjust grouping | Product discussion | Confirmed |
| D-03 | Diagram creation is optional and can use a document, multiple documents, a topic, or a selection | Product discussion | Confirmed |
| D-04 | Users can add material for an unfamiliar concept and retain a link back | User's MQTT → Publish/Subscribe example | Confirmed |
| D-05 | Code owns source ranges and explicit structure. An authorized classifier judges ambiguous outline boundaries and parents. An optional LLM proposes anchored concepts or rewrites selected summaries. Code renders diagrams | Updated product decision on document structure | Confirmed |
| D-06 | Use an Alibaba Qwen3.5 model | User instruction | Superseded by ADR-0006. Users choose the model family |
| D-07 | Run locally on the user's device as the first profile | Configuration discussion | Amended by ADR-0006. The workspace is local-first and inference uses a permitted connection |
| D-08 | The MVP focuses on notebooks and diagrams, with quizzes in a later phase | Scope discussion | Confirmed |
| D-09 | Open source with an optional study diagram service subject to limits or charges | Product model discussion | Direction confirmed. The repo uses the MIT License. P3 prices and quotas are undecided |
| D-10 | Vietnamese and English, content with provenance, stable JSON enum values | Bilingual code and descriptions from the user | Baseline, subject to review fixes |
| D-11 | Offer a daily free OpenRouter catalog. Verify and enable document analysis in one action, with automatic analysis of new imports selected by default | Product decision, 10 December 2026 | Confirmed |
| D-12 | Use Chronoscribble as the product name | Product decision, 11 December 2026 | Confirmed |
| D-13 | Derive nodes from source ideas and require review for cross-document grouping in a topic | Semantic chunking alpha plan, 14 December 2026 | Confirmed |

ADRs and the requirements catalog use these IDs. Supported languages are Vietnamese and English. Directory names and host locale provide no additional market or language requirements.

## Baseline proposals

| ID | Proposal | Rationale | Verification gate |
|---|---|---|---|
| PB-01 | React/TypeScript UI and Python/aiohttp backend on loopback | Same origin for UI and API, local SQLite, Node.js for frontend builds | G-01 |
| PB-02 | SQLite and a local file store, with one writer process and leased background jobs | Single-user local app with no demonstrated need for distributed services | G-01/G-05 |
| PB-03 | Local Ollama adapter as the reference runtime | JSON Schema API and convenient Qwen3.5 testing on Windows. Amended by ADR-0006 to use the compatible API for the preset | G-02 |
| PB-04 | Test qwen3.5:9b as the default candidate and 4b/35b as separate profiles | RAM and GPU vary by device. ADR-0006 keeps these as local examples that require measurement | G-02 |
| PB-05 | Separate the concept graph from the scene, with immutable scene versions | Preserve provenance and manual edits | G-03 |
| PB-06 | Use React Flow for the MVP editor and consider Excalidraw later | Keep a single presentation format in the MVP | G-03 |
| PB-07 | Publish validated draft contributions atomically per chunk | Preserve citations and user-authored content across retries and reanalysis | G-02 and G-04 |
| PB-08 | Make paid cloud connections opt-in and keep provider quotas off the local runtime | Maintain clear commercial boundaries. ADR-0006 allows user-owned API keys in P1 and keeps the separate P3 scope | G-06 |

PB entries are **proposed baselines**. Document rationale, contract impact, migration, and tests when changing a baseline. The bundle, transport API, data schema, and content revision have separate versions. [Current provider decision](../adr/0006-model-providers.md) · [README](../../README.md).

## Glossary

| Term | Definition |
|---|---|
| Workspace | The data directory and its local owner. The MVP supports one owner |
| Notebook | Boundary for knowledge and operations. Concept merges are scoped to the same notebook by default |
| Topic | A goal-oriented group of sources and concepts. Topics can have children |
| Source | A logical document. URLs and filenames are separate from concept identity |
| SourceRevision | Immutable version of a parsed source. Reprocessing under a different parser creates a new revision |
| Chunk | Immutable NFC-normalized passage from a source revision with its own locator and offsets |
| Concept | Canonical concept with a server-assigned ID, names, aliases, Vietnamese or English content, and sources |
| Relation | Directed, typed, labeled connection. Claims retain their individual origins and evidence |
| Evidence | A quotation anchored to a chunk. Text matching and semantic acceptance are separate |
| Mentioned only | A source names a term without explaining it. The learner's understanding is tracked separately |
| LearningState | Private quiz-phase status for the learner, such as unclear, learning, understood, or due for review |
| Diagram | Diagram identity with one or more versions, created on request |
| Scene | Frozen shapes, labels, groups, connectors, and coordinates for a diagram version |
| Graph revision | Counter that advances when canonical knowledge or topic membership changes |
| Stale | A dependency has changed since a diagram version was saved. Updates require an explicit action |
| Merge plan | Preview of IDs, candidates, edges, and provenance before commit |
| Job | Durable background work with state, attempt, lease, and result |

## Sources and evidence

- The prototype schemas, prompt, and helpers were reviewed and serve as historical references for migration.
- Six helper checks were run. C, C++, and C# shared a key, C# could match C++, and intra-batch duplicates remained. Positive checks for Vietnamese/English aliases and Unicode normalization passed. Model benchmarking is separate.
- The supplied reference images illustrate diagram readability, hierarchy, and the organization of subdiagrams.
- Ollama exposes a chat API and structured output. Verify support for the exact runtime and model combination in use. [Ollama Qwen3.5](https://ollama.com/library/qwen3.5) · [Chat API](https://docs.ollama.com/api/chat) · [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs).
- The model cards document licensing and serving. Measure project-specific Vietnamese and English extraction separately from general benchmarks. [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) · [Qwen3.5-35B-A3B](https://huggingface.co/Qwen/Qwen3.5-35B-A3B).
- Alibaba documents non-thinking JSON Object output for its hosted Qwen3.5. Strict JSON Schema and local constrained decoding require separate verification. [Alibaba structured output](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output).
- These references inform the contract baseline. The compatibility spike determines the pinned dependency versions for release. [React Flow JSON](https://reactflow.dev/api-reference/types/react-flow-json-object) · [SQLite foreign keys](https://www.sqlite.org/foreignkeys.html) · [SQLite WAL](https://www.sqlite.org/wal.html) · [SQLite backup](https://www.sqlite.org/backup.html) · [OpenAPI 3.1.1](https://spec.openapis.org/oas/v3.1.1.html).

The source review recorded 8 November 2026 as its verification date. Release packages require pinned versions.
