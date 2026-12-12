# 03 — Local-first architecture

D-05, D-07 as amended, and ADR-0006 define the local-first architecture. The core stores documents, notes, and diagrams on the user's device. Analysis is optional and uses the configured connection. [ADR-0006](../adr/0006-model-providers.md).

## Architectural options

| Driver | A: Local web UI and loopback service | B: Desktop wrapper | C: Browser-only |
|---|---|---|---|
| React Flow and web UI | Direct | Through a webview | Direct |
| File store, SQLite, and backup | Owned by the local backend | Convenient native bridge | Depends on browser storage and filesystem permissions |
| Out-of-process model | Loopback adapter | Adapter or native bridge | CORS and runtime access depend on the environment |
| Initial distribution | Bundled launcher and runtime require a spike | Installer, signing, and updates expand scope | Easy to open, with a different storage model |
| Fit with existing artifacts | React build and Python service share an origin | Tauri or Electron selection needs evidence | Changes the proposed persistence contract |

Use A for the prototype and P1 baseline. Keep B as a packaging option if G-01 finds that A's installation experience is unsuitable. Choose a wrapper and version after a spike. A browser-only deployment or in-browser WebGPU inference has no P1 commitment.

## Context and trust boundaries

The UI calls the backend over loopback. The backend owns SQLite and the file store. The worker uses the selected OpenAI, Anthropic, Gemini, or OpenAI-compatible endpoint. The endpoint can be local or remote. Offline inference uses loopback with Jev disabled. Before authorizing a remote connection, users need to know that passages and classification context may leave the device.

The local OS workspace has one owner. The API and database still enforce notebook boundaries. P1 binds HTTP to loopback and excludes multi-tenant SaaS and remote sharing. Exposing a LAN port changes the trust boundary and requires its own ADR and authentication.

The diagram shows logical responsibilities. Components can share a process.

```mermaid
flowchart LR
    Person["Learner"] --> UI["React UI over loopback"]
    subgraph Machine["User device"]
        UI --> API["Local App API and domain services"]
        API --> DB[("SQLite: graph, scenes, jobs")]
        API --> Files["File store: original sources and backups"]
        API --> Worker["Local worker and checkpoints"]
        Worker --> Draft["JSON draft"]
        Draft --> Validate["Schema, evidence, merge plan"]
        Validate --> Review["Preview and user review"]
        Review --> API
        API --> Render["Scene layout and SVG/PNG rendering in code"]
    end
    Worker --> Model["Configured model on loopback or remote endpoint"]
    Worker -.-> Jev["Optional TypeSafe/Jev"]
    Model --> Worker
    Jev --> Worker
```

## Modules and ownership

| Module | Owns | Outside its ownership | Depends on | Requirements |
|---|---|---|---|---|
| Workspace/Session | Data root, local owner, bootstrap and sessions | Cloud accounts | OS and filesystem | FR-01/02 |
| Sources | Bytes, Source/Revision/Chunk, locators | Canonical concept identity | Storage, parser | FR-03/04/05/22 |
| Extraction | Prompt and configuration, model calls, drafts | Direct graph edits | Runtime adapter, sources | FR-06/07/23 |
| Knowledge | Concepts, relations, evidence review, merge commit | Scene layout | Sources, transactions | FR-08/09/28 |
| Topics | Hierarchy, membership, and suggestions | Semantic equivalence decisions | Knowledge and source read model | FR-10/11 |
| Diagrams | Scope resolution, scenes and versions, dependencies | Inferring new facts | Knowledge snapshot, layout | FR-12…17 |
| Search | Derived index | Canonical records | Canonical data | FR-19 |
| Jobs | Scheduling, leases, attempts, cancellation, events | Other modules' domain commits | SQLite transactions | FR-21 |
| Portability | Backup, export, import, checksums, and restore staging | Arbitrary extraction and deletion | All data owners through their contracts | FR-20 |
| Preferences | UI language, output defaults, and runtime configuration | Private prompt content | Configuration store | FR-18/23 |
| Learning | P2 quizzes, attempts, and mastery | Rewrites of old attempts after graph changes | Accepted snapshot | FR-25 |
| Integrations/Commercial | P3 grants and paid calls | Unrestricted workspace reads | Scoped application API | FR-24/26 |

Dependencies flow from UI to application services, domain rules, and repository, runtime, or export adapters. Domain rules stay independent of React Flow, Excalidraw, the Ollama SDK, and SQLite libraries. Mutations go through the owning service. Shared contracts contain DTOs, schemas, and enum values.

## Deployment and persistence

P1 has one Local App service for static UI and API. A worker loop inside the service or a child process uses the same job contract. Local and remote models run outside the app process. SQLite lives on local disk, blobs use content hashes, and users request backups explicitly. A single writable SQLite connection or queue coordinates writes. Configure foreign keys on each read connection. Complete the LLM call outside the write transaction.

WAL is proposed for databases on the same machine. Keep the workspace database off network shares. SQLite permits one writer at a time regardless of worker count. [SQLite WAL](https://www.sqlite.org/wal.html) · [SQLite foreign keys](https://www.sqlite.org/foreignkeys.html).

## Runtime flows

**Ingestion** streams an upload to staging, checks limits and hashes, atomically renames the blob, and creates the Source, Revision, and job in a transaction. Parsing runs outside the write transaction. The app stages chunks and promotes the active revision in another transaction. A crash before promotion preserves the previous revision. Garbage collection identifies unreferenced blobs.

**Reviewed extraction under FR-07** resolves source revision IDs and settings, creates an idempotent job, calls the runtime for each chunk, validates output, anchors evidence, and saves drafts. Knowledge commits after preview and candidate resolution. If some chunks fail, the user explicitly selects any subset to commit. The job records partial coverage in a warning.

```mermaid
sequenceDiagram
    actor Learner
    participant App as Local app
    participant Model as Configured model
    participant Domain as Knowledge service
    participant Store as SQLite
    Learner->>App: Analyze selected sources
    App->>Model: Chunk, settings, prompt, and schema
    Model-->>App: JSON draft
    App->>App: Validate and anchor quotations to chunks
    App-->>Learner: Preview evidence and merge candidates
    Learner->>App: Choose mappings and review status
    App->>Domain: Commit plan with baseGraphRevision
    Domain->>Store: Check invariants and write a receipt in a transaction
    alt Revision is current
        Store-->>Domain: Commit graph and outbox
        Domain-->>App: Mapping and new revision
        App-->>Learner: Knowledge saved, diagram creation optional
    else Graph changed
        Store-->>Domain: Roll back changes
        Domain-->>App: STALE_VERSION
        App-->>Learner: Preserve draft and request a refreshed preview
    end
```

**Analysis through a connection** uses the saved permission and queues jobs with source and connection revisions. The target worker processes chunk batches, validates output, classifies, and checks graph revision before commit. Connection changes invalidate work that uses the old revision. DPAPI protects keys and portable ZIPs omit keys and analysis grants.

**Diagrams** resolve scope and claims at a revision, build a frozen semantic projection, apply layout and templates in code, and present a draft. Saving creates an immutable `DiagramVersion`. Export uses that exact scene. Moving nodes also uses saved data.

**Deletion** locks the aggregate, cancels related jobs, checks dependencies, marks the object as deleting, then purges or detaches as required by policy. It rebuilds affected indexes, redacts related snapshots, and finalizes. The deletion ledger keeps minimum IDs and hashes and removes deleted quotations.

## Data architecture and consistency

SQLite is authoritative for metadata, graph, and scenes. Immutable blobs are authoritative for original source bytes. Search and rendered exports are derived. A transaction commits the graph changes, audit change set, and outbox event together. The UI reads new revisions through job polling and event cursors. Background jobs have at-least-once execution, so domain changes must be idempotent.

Semantic content and topic membership advance graph revision. A new source revision emits a source event, and scenes check source revisions separately. Viewport and interface language changes leave graph revision unchanged. Diagram versions have their own counter. `schemaVersion` changes for breaking format migrations.

## Size and quality

Unknowns include device RAM and GPU, documents per day, page counts, scan rate, concept and scene counts, and version retention. Benchmark chunk and context sizes on the target hardware and record model digest, quantization, and runtime version. The advertised 256K context window alone cannot establish a whole-document request budget.

Estimate extraction time by summing load, prefill, decode, and validation per chunk, plus queue time and repairs. Peak RAM includes model and runtime, context and KV cache, parser, renderer, and DB cache. Measure the full footprint. Active MoE parameters cover only part of it.

## Decisions, fallback, and gates

Provider failures preserve the selected connection. Users can choose a different model or continue reading and organizing manually. Local Qwen3.5 is a proposal that requires measurements before hardware recommendations. After a worker crash, resume from persisted chunks with the same `inputHash`. Reuse completed chunks while configuration and revision match.

G-01 covers packaging, storage, and browsers. G-02 covers model, schema, and quality. G-03 covers scenes and export. G-04 covers evidence and merge. G-05 covers backup and crash recovery. These are release gates. Pure modules and a fixture-based walking skeleton can proceed while the gates are open.
