# 04 — Domain model, storage, and invariants

The machine-readable domain schema defines which fields may be absent. Omission and `null` have distinct meanings. JSON uses UTF-8, English keys and enum values, and display strings with their original accents. Timestamps are RFC 3339 UTC and the UI displays them in the user's timezone. String offsets count Unicode code points. [Domain schema](../../packages/contracts/domain.schema.json).

## Versions and identity

- `schemaVersion: 2` replaces prototype version 1. Export and import handle v1 through its own migration.
- Canonical `id` values are UUIDs assigned by the server. Fixtures use examples. LLM `localId` values are temporary and unique within one extraction.
- `graphRevision` is a monotonically increasing nonnegative integer in a notebook.
- Each editable entity has a positive integer `revision` that supplies its HTTP ETag. Scene `version` advances independently on save.
- The notebook scopes identity and merging. Cross-notebook imports map IDs to new values. Full workspace restore may keep IDs after staging and collision checks.

## Data dictionary

| Entity | Owner and key | Important fields and meaning |
|---|---|---|
| Notebook | Workspace, id | name, graphRevision, revision, createdAt, updatedAt |
| Source | Sources, id + notebookId | title, kind, addedBy, status, optional activeRevisionId, revision |
| SourceRevision | Sources, id + sourceId | Immutable ordinal, contentHash, parserVersion, optional blobHash, mediaType, byteSize, createdAt |
| Chunk | Sources, id + sourceRevisionId | index, NFC text, textHash, locator, start/end in normalized source text |
| Evidence | Knowledge, id + notebookId | chunkId, start/end in chunk.text, quote, matchStatus, reviewStatus, review metadata |
| Concept | Knowledge, id + notebookId | Optional Vietnamese or English names, contents by language, aliases, contentStatus, userNote, revision |
| ConceptContent | Embedded in Concept | lang, name, summary, origin, evidenceIds, reviewStatus. Writing style does not establish confidence |
| Relation | Knowledge, id + notebookId | fromConceptId, toConceptId, type, labels, claims, revision |
| RelationClaim | Embedded in Relation | id, stated/inferred/user origin, evidenceIds, reviewStatus. One relation may have claims from multiple sources |
| Topic | Topics, id + notebookId | name, optional parentId, sourceIds, conceptIds, revision |
| Diagram | Diagrams, id + notebookId | name, scope, optional currentVersionId, revision, createdAt |
| DiagramVersion | Diagrams, id + diagramId | version, inputGraphRevision, sourceRevisionIds, scopeSnapshot, scene, dependencyFingerprint, createdAt |
| Scene | Diagrams, embedded | schemaVersion, template, displayLang, nodes, edges, viewport. Text and layout are frozen |
| MergePlan | Knowledge, id + notebookId | extractionJobId, baseGraphRevision, decisions, status, revision |
| Job | Jobs, id + notebookId where applicable | kind, state, attempts, progress, inputHash, optional error, optional resultRef, timestamps |
| JobEvent | Jobs, id + jobId | Increasing per-job seq, type, timestamp, and schema-limited payload |

The schema defines shape. Domain services and transactions enforce the following invariants, with dedicated tests.

Concept status is active, merged, or deleted. Merged concepts require `mergedIntoConceptId`. `suggestedSourceIds` lists material a user wants to add, pending explanation review. `mentionEvidenceIds` holds source-anchored occurrences. Topic status is active or deleted. A purged topic can retain a tombstone ID with private text removed. Diagram status is draft, ready, stale, missing_dependency, or redacted, independent of job state.

Each `ConceptContent` has its own content status. Canonical `Concept.contentStatus` follows explanations accepted by the owner. The LLM's explained flag enters as proposed content. New manual concepts start as `mentioned_only`. User-authored explanations and accepted source explanations can advance the status.

`Notebook.automation` stores `autoAnalyze`, `autoGroup`, and `autoCreateTopics`. Creation copies workspace defaults, and notebook mutations edit them thereafter. Automatic topic grouping runs after canonical graph commit. Changing its flag leaves review states intact.

## Named invariants

| ID | Condition |
|---|---|
| INV-01 | Canonical IDs are unique per entity type. Canonical foreign keys and notebook IDs match within one notebook. Historical scene references follow the storage rules below |
| INV-02 | Relation endpoints exist and are active. Canonical self-loops are invalid |
| INV-03 | `includes` edges and topic parents form acyclic hierarchies. `uses` and `leads_to` graphs may contain valid cycles |
| INV-04 | Evidence quote equals chunk.text[start:end] by code points, with start < end and end ≤ chunk length. Newly anchored exact matches use `matchStatus=exact` |
| INV-05 | `origin=stated` requires at least one matching quotation. A nearby quote alone cannot make an inferred claim accepted |
| INV-06 | Accepted review requires `reviewedAt` and `reviewer=local_owner`. Model confidence cannot provide those fields |
| INV-07 | Committed SourceRevision, Chunk, and DiagramVersion are immutable under ordinary editing. Edits create versions. Privacy purge may remove or redact dependent content with a minimal audit and no private pre-image |
| INV-08 | Canonical concept content tracks language and provenance. New sources preserve content edited by the user |
| INV-09 | A topic parent belongs to the same notebook and is a different topic. Membership IDs are unique and exist |
| INV-10 | Diagram scope IDs belong to the notebook. Source/sources use logical source IDs and resolve revisions when creating a version |
| INV-11 | Scene node IDs are unique and edge endpoints resolve to those node IDs. When creating a version, relationId exists and matches concept endpoints and direction. Historical snapshots can retain inactive relation IDs |
| INV-12 | Presentation node IDs are distinct from concept IDs. One concept can appear at several positions with one canonical identity |
| INV-13 | Scene versions preserve display labels, summaries, and provenance IDs. Reopening uses those frozen values |
| INV-14 | graphRevision advances in the same transaction as semantic changes. Optimistic concurrency rejects stale writes |
| INV-15 | A repeated merge or job commit with the same idempotency key creates data once. Different input with the same key is invalid |
| INV-16 | Exports after deletion exclude deleted quotations. Dependent versions are redacted or deleted within the dependency transaction |
| INV-17 | Exports use claims and content sourced within scope, or user notes explicitly selected for it |
| INV-18 | Inference in the local profile uses its probed loopback endpoint. Graph exports omit runtime metadata and secrets |

## Relation normalization

| Type | Read from → to | Properties |
|---|---|---|
| includes | A includes B | Directed, acyclic hierarchy |
| prerequisite | A is a prerequisite for understanding B | Directed, with direction independent of display wording |
| leads_to | A leads to B under the stated conditions | Directed, with adequate source context required |
| alternative | A is an alternative to B | Symmetric meaning. Canonical key orders the endpoints. Scenes may present both sides |
| uses | A uses B | Directed |
| other | A is related to B | Source-directed or neutral label, without an implied causal claim |

If a negative or conditional claim exceeds the vocabulary, omit the edge or leave it pending with an explanation. Preserve negation. P1 has no general-purpose logic encoding. Deduplicate by endpoints, type, and applicable context. Materially different conditions create separate claims. Display source disagreements for review.

Editing the meaning of an existing relation requires a replacement claim or relation, review, and removal or rejection of the incorrect claim. PATCH cannot reuse its claim and evidence with new endpoints or type. Localized labels have their own operation. Accepted ConceptContent, RelationClaim, and Evidence records require a reviewer, a review timestamp, and an audit mutation. Evidence anchors are immutable, with a review revision for concurrency.

A knowledge merge may remap an endpoint to an equivalent ID in an audited transaction. The merge plan records any resulting self-loop removal. Historical scenes keep logical concept IDs and relation IDs plus the frozen labels and evidence. The UI follows a valid redirect or opens the archived read-only item after a merge or removal. New scenes validate their input graph revision and canonical references.

## Evidence and concept content

`matchStatus` is exact, normalized, or failed. Use normalized only when the importer maps the quotation to an exact anchor. Preserve the original quote and ensure newly persisted start/end offsets match the stored text. `reviewStatus` is pending, accepted, or rejected. Code checks text matching, and the local owner reviews support. Acceptance records the user's reading of the source.

`contentStatus` is `mentioned_only` or `explained`. A mentioned-only concept can have a name, aliases, and a summary of where it is mentioned. Definitions require source support. A concept may have several contents in one language for different sources or perspectives. The UI selects preferred content by ID. `names` holds short canonical labels. `aliases` records known language, user or extracted origin, and an acceptance flag. Unreviewed aliases are only candidates for equivalence.

## Proposed physical storage

SQLite has tables for the main entities, with topic_sources, topic_concepts, and evidence usage join tables. The baseline stores contents and claims in child tables. Foreign keys for evidence and endpoints enforce references beyond JSON text. Index by notebook and search projection, source revision and chunk index, topic parent, relation endpoints, and job state and lease. Enforce `inputHash` uniqueness only in the appropriate job kind and scope. Matching hashes in different notebooks represent separate work. Accent-free search keys are derived indexes that Search can rebuild.

The SQLite v2 baseline creates new workspaces. Contents, claims, evidence, and memberships use relational tables. Scenes and scopes use schema-validated JSON and domain checks. Repository adapters map SQL snake_case to JSON camelCase. DDL verifies foreign keys, local shape, and quotation anchors. Domain services enforce semantic support, graph cycles, aliases, and revision immutability. Version 1 workspaces require a migration. [SQLite v2 DDL](../../packages/contracts/storage-v2.sql).

The data root stores blobs by content hash. Referenced blobs remain until their final source reference is removed. Deleting a notebook removes its metadata from access. Staging files and backups have defined owners. Search can rebuild its index from canonical data.

## History, deletion, and migration

Soft delete permits undo before purge. Purge removes source bytes, text, quotations, and related derived exports. It retains a minimal tombstone so redacted scenes can explain missing dependencies. The UI explains that separately stored backups may still contain the data.

A merge change set records before/after mappings, coalesced edges, added aliases and provenance, and affected scene dependencies. Automatic undo requires that no conflicting later changes depend on the merge. Otherwise produce a split proposal for review.

JSON exports carry `schemaVersion` and use version-specific migrators. Reject an unsupported version safely and preserve its fields for recovery. [Version 1 migration](19-existing-code-migration.md).
