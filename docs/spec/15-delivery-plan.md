# 15 — Dependency-based delivery plan

`apps/local` contains the Python backend, including model settings and probes in `model_settings.py` and rendering in `scene.py`. `apps/web` contains the React UI. Run `npm run check` and `python tools/check-specs.py` for verification. [Shared contracts and prompts](../../packages/contracts/).

## Critical path and waves

A simple execution order is WP-01 → WP-02 → WP-03 → WP-04 → WP-05 → WP-06 → WP-07/WP-08 → WP-09 → WP-10 → WP-11 → WP-12 → WP-13 → WP-14. Start WP-15 (P2) and WP-16 (P3) after P1 and their gates. WP-02 provides the minimal job store for WP-04. WP-12 adds resilience later.

Each work package delivers a reviewable result and includes acceptance evidence.

## Work packages

| ID | Goal and scope | Inputs → outputs | Dependencies | Constraints, risks, and acceptance |
|---|---|---|---|---|
| WP-01 | Compatibility spike and foundations | D-05–D-08 and docs 03/06 → decision records, repository and runtime profile, standard commands | None | Probe model and schema, loopback packaging, and Vietnamese and English export. Report measurements or open status for G-01/G-02. T-01/T-23 and constraint tests |
| WP-02 | Domain and storage contracts | Domain shape and invariants → DTOs, schemas, AJV validation, SQLite migration, source/graph/job repositories | WP-01 | Canonical UUIDs, FKs, transactions, and notebook boundary. T-02/T-05/T-36 |
| WP-03 | Upload, parsing, and chunking | Doc 05 and file fixtures → source API, reader data, immutable chunks, needs_ocr | WP-02 | Stream limits, hashes, cancellation, and per-file failures. T-03/T-04/T-05 |
| WP-04 | Model connections and extraction | Prompt, schema, and runtime profile → model picker, OpenRouter free catalog, adapters, jobs, and usage diagnostics | WP-02/WP-03 | Discovery, text analysis, schema and invariants, adapter retry limits. T-06/T-23/T-45–T-48 and G-02 |
| WP-05 | Evidence and draft publication | Source blocks → pre-extraction node plan. Validated output → anchors, draft graph and user-authored summary | WP-04 | Validate quotes and preserve distinct senses under colliding model IDs. T-07/T-31, negation, reversed direction, and duplicate quotations |
| WP-06 | Concept identity, merging, and return context | Doc 07 and evidence → planner, remap, commit, undo, concept forms, and deep links | WP-05 | Prevent false merges, record atomic receipts, and preserve edits. T-08/T-09/T-28/T-30 and G-04 |
| WP-07 | Topic management and grouping | Graph and source data → topic CRUD, suggestion preview, and automation flags | WP-06 | Acyclic hierarchy, deliberate creation, and source multi-membership. T-10/T-11 |
| WP-08 | Reader, shell, i18n, search, and notes | S-01–S-07/S-09 and contracts → routes, components, local index, and preferences | WP-02/WP-03/WP-06 | Core available without inference. Accessible alternatives. T-18/T-19/T-27 |
| WP-09 | Scope projection and scene generation | Doc 08 and graph revisions → scoped projection, templates, and preview job | WP-06/WP-07 | Enforce scope, require permission for inference, and show missing analysis. T-12/T-13 |
| WP-10 | Editor and export | Scene contracts and fonts → interaction, outline, pinned layout, and SVG/PNG adapters | WP-08/WP-09 | Render shapes and text in code. T-14/T-15/T-17 and G-03 visual baseline |
| WP-11 | Versions, staleness, and updates | Source/graph events and editor → immutable versions, dependency fingerprints, and diff preview | WP-10 | Two-tab conflicts and correctly scoped source and topic changes. T-16/T-29 |
| WP-12 | Job resilience and events | Job store and checkpoints → lease recovery, cancellation, backoff, event cursor, and diagnostics | WP-04/WP-06/WP-10 | Recovery commits once with bounded retries. T-21/T-29 |
| WP-13 | Backup, restore, and deletion | Docs 12/13 → manifest, checksums, staging restore, soft deletion, purge, and redaction | WP-03/WP-11/WP-12 | Consistent WAL backup and safe archive extraction. T-20/T-22/T-33/T-38/T-41/T-44 |
| WP-14 | P1 acceptance hardening | P1 modules → QA bundle, hardware report, release and rollback runbooks | WP-07/WP-08/WP-11/WP-12/WP-13 | Run applicable T-01–T-23/T-27–T-48. Record actual benchmark results and explicit G-01–G-05 exceptions |
| WP-15 | P2 quiz | Accepted knowledge, doc 09, and quiz contracts → snapshots, public and private DTOs, attempts, and learning state | WP-14 | Check the specific claim and exclude mentioned-only definitions. T-25 and real-data verification before enabling P2 endpoints |
| WP-16 | P3 agent, extension, and paid services | Doc 14 and integration ADR → scoped grants, connector API/MCP, consent, and quota ledger | WP-14 | User-initiated transfers, idempotent billing, and offline core. T-24/T-26 and G-06/G-07 |

## Implementation status

The work-package catalog supplies coverage and evidence. [Implementation status](../IMPLEMENTATION.md).

## Required walking skeleton

Choose a Vietnamese MQTT passage and an English Pub/Sub passage with sources. On reference hardware, create a notebook, import and read, analyze with a permitted profile, verify quotes, and keep Pub/Sub mentioned_only if the first source gives no explanation. Add the second source and link the canonical concept. Optionally make a concept_map, open the source from it, save and reopen, export SVG and PNG, restart, and restore the backup into another workspace.

The flow uses real modules. Mock-only UI checks are identified in evidence. Close G-04 and G-03 with end-to-end evidence.

## Handoff and review

Each PR or package lists requirement IDs, contract and schema versions, any migration, executed tests, and open risks. Update OpenAPI, fixtures, validators, and traceability with API or schema changes. Later-phase work uses its own capability rollout and pricing decisions.

For changes with data side effects, verify boundaries, idempotency, concurrency, and rollback before merge. Before release, review dependencies and licenses, build from the lockfile, verify or sign the package where applicable, and rehearse restore.
