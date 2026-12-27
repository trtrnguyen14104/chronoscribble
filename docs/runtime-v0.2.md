# Chronoscribble runtime v0.2

The Windows alpha serves React and the local API from one Python process. This runtime specification is 0.2. The API remains under `/api/v1`, the SQLite baseline is 2 with migration ledger version 7, and the portable ZIP format is 2. The v0.1 bundle remains the provisional product target and source of requirement IDs. [Runtime OpenAPI](../packages/contracts/openapi.json) · [v0.1 requirements](../packages/contracts/requirements.json).

## Local workflow

| Capability | Runtime behavior | Traceability |
| --- | --- | --- |
| Import and read | Paste text or upload TXT, Markdown or a PDF with a text layer. The app stores original bytes and immutable source revision offsets. The PDF reader defaults to original page layout and the citation reader preserves text offsets. Recognizable headings form a nested outline with links to reviewed concept quotations. Ready documents have named nodes in the graph. Reading, notes, manual topics and search work before model setup. | FR-01/03/04/05/10/27, QA-04, SEC-05 · T-01/T-03–05/T-10/T-11/T-27/T-32 |
| Delete | Confirm permanent deletion of a document or notebook. Document deletion removes its revisions, citations, dependent analysis and diagram versions. Personal notes and still-referenced originals remain available. Cancel or finish related jobs first. | FR-02/22, SEC-08 · T-02/T-22 (partial) |
| Analyze | **Test and enable analysis** verifies and activates the saved compatible connection. Automatic analysis of new imports is selected by default. Remote automatic runs remain capped at 32 chunks. Each job targets one source revision. The reader shows the remaining chunks and their errors. | FR-06/21/23/29, SEC-10 · T-06/T-21/T-23/T-29/T-45/T-46 |
| Draft graph | Standard analysis groups ideas across source units and shows valid notes alongside unclassified passages. Concept graphs offer one to three relation hops. Review cross-document grouping in the topic graph. Reanalysis preserves existing results until coverage is complete. | FR-07/08/28, QA-01 · T-07/T-28/T-29/T-31 |
| Diagrams | Create and save scene versions, then export SVG or PNG locally. A document scope uses its completed extraction coverage. Study map remains in the product backlog. | FR-12–17 · T-12–17 |
| Backup and restore | Full ZIP includes SQLite and referenced blobs. Verification and migration run on a staging database. Apply keeps the previous workspace in a sibling rollback directory. After restore, verify the connection and enable analysis again. | FR-20, QA-05/08, SEC-02/06/09 · T-20/T-33/T-36/T-38/T-41/T-43 |

Open an analyzed source from Documents, a graph search result, or a citation. Pasted structured text opens in Markdown view with an exact citation-text mode. The PDF parser cleans and preserves headings and detectable ruled tables before the chunker groups small sections. Reanalyzing a source from an earlier parser can create an updated revision of the same source while retaining its existing citation locations. The reading view remains available when a model returns incomplete results. Review lists partial or failed passages in source order.

The semantic worker checkpoints decisions and verified notes before publishing the resolved graph in one transaction. Historical chunk-based jobs checkpoint each chunk alongside its graph changes. Restart resumes unpublished work. Each chunk allows an initial model response, one targeted supplement and two separate transport retries with bounded backoff. Canceling keeps earlier transactions and prevents late writes. Stored PDF locators connect normalized quotations to original pages and to cell boxes when available. With consent, optional Jev topic suggestion remains contextual input to extraction.

When Jev is enabled in Settings, manual analysis uses explicit source structure and Jev's judgments of ambiguous boundaries to build a draft outline. The draft records uncertain entries and classifier failures for review. Recovered context feeds the same semantic analysis as automatic imports. The primary model writes the resulting notes. A pair of concepts can carry separate composition, prerequisite, causal and comparison links. Table excerpts keep their individual offsets and supply bounded row context. The writer schedules summaries alongside the first members. Partial semantic runs expose the number of published notes and the interrupted stage when known.

The notebook graph promotes the main concepts of analyzed sources. A focused branch requests two descendant levels by default and allows one to three levels. The optional `browse=overview` projection groups wide sets of siblings before applying the 200-node limit. Presentation sections use the earliest eligible citation in the first matching source, with the selected document preferred. Other citations remain attached to the original concept. Ranges cover unstructured and very wide lists. Use a returned section ID as `browse` to retrieve its members. Section IDs are scoped navigation hints and never become persisted concepts, topics or claims. The canvas fits readable branches, paginates peers and retains only edges with both endpoints visible.

Source search builds an in-memory FTS5 trigram index for the current notebook on demand. It uses the reader's active source revisions and rebuilds after the notebook's graph revision changes. Short queries use literal matching against the same folded text. SQLite builds without trigram FTS5 use the local scan. Accepted aliases are searchable alongside canonical concept names. Source and notebook deletion clear the corresponding index, and restore creates a new connection. [Corpus and search checks](development.md#check-an-external-corpus)

Model settings offer one editable Model ID field. Ollama and LM Studio attempt discovery automatically at the default or saved address with an optional key. The OpenRouter preset loads free chat IDs from the official API and keeps the last successful refresh. Other models use the existing short-lived discovery cache and bundled suggestions. [Model connections](spec/06-qwen-extraction.md#connections-and-reference-local-profiles).

The alpha uses permanent deletion. The P1 target also specifies soft deletion and recovery. Managed files locked by the operating system are retried on the next launch or deletion. Previously created backup archives and copies outside the active workspace can still contain deleted data. Older cached diagram exports without a recorded version are cleared from that notebook when a dependent version is removed.

## Workspace and backup formats

| Input | Supported behavior |
| --- | --- |
| Earlier Python SQLite v2 with the verified baseline and known extensions | A first-open snapshot preserves the previous SQLite database. Migration 1 reconciles the known extension tables, records its application and clears permission granted under the old import workflow. Enable analysis and select Analyze again for unfinished older jobs. |
| ZIP format 2 with the verified Python SQLite v2 schema, renderer assets and blobs | The ZIP is hashed and validated before migration and switch. Recognition uses the supported format and schema shape. The app version in the manifest records provenance. |
| Other workspace or backup formats | The app reports an unsupported schema and keeps the original. Reopen it with the version that produced it and retain the workspace and original files. Each additional format needs an authenticated fixture and a tested migration. |

The pre-migration SQLite snapshot shares the workspace's original blob files. Use a full ZIP for portable copies. Keep these backups private because they contain source content and are unencrypted.

Migration 5 adds a local cache for E5 vectors and preserves the previous TypeSafe alias for existing keys without an explicit model selection. The cache belongs to the source revision. ZIP exports clear the cache and restore rejects archives with populated cache rows. The app can rebuild vectors locally using the installed E5 bundle. Older binaries may reject the newer migration history.

Migration 6 binds each semantic revision to its source and notebook, and both endpoints of a semantic topic link to the topic's notebook. Publication, migration, backup and restore also check the concept IDs inside semantic node maps. [Current DDL](../packages/contracts/semantic-storage.sql) · [Legacy table definitions for recognition only](../packages/contracts/semantic-ownership-v5.sql).

Opening a recognized older workspace validates ownership before rebuilding either table. Invalid references stop the upgrade with the table and row number. Keep the original workspace and its blobs together for recovery. Valid upgrades save a private `workspace.before-migration-7-*.sqlite` snapshot before replacing the tables in one transaction. A failed transaction leaves the old generation in place. Restore upgrades the staged copy before switching workspaces. Preserve an original ZIP for older binaries, which cannot open generation 7.

Migration 7 records edited concept names by notebook, concept and language. These markers contain no title text. Editing or removing one translation protects that translation on reanalysis. Notes and authored summaries are independent. On upgrade an existing name remains eligible for automatic refresh only when exactly one content row in its language exists and is a matching pending extraction. Earlier versions did not record removed translations or edits identical to the original draft. Those edits cannot be inferred reliably.

Semantic publication checks the active source and compares concept revisions within one write transaction. Changed names are protected and the worker uses current notes, preferred content and review decisions. A changed set of active concepts requires a new analysis. The editor retains the original revision with each draft. A stale save returns HTTP 409 and keeps the unsaved text available for comparison.

Cleanup preserves reviewed content and claims. An accepted extraction with missing or superseded citations keeps its review and returns the optional `needsSourceReview` flag. Inspect the original in the detail view. Its summary is excluded from current previews and new diagrams. Explicit source deletion still purges source-derived material.

## Contract and release evidence

- Track the released surface in `packages/contracts/openapi.json`. The bundled UI and Python are versioned together. The old extension namespaces belonged to earlier builds. Historical study and knowledge data remain covered by the supported workspace and backup format.
- Required Windows checks run a built UI, a Python service, and a synthetic provider on loopback. CI saves the commit, test command and digest of the checked runtime inputs. Node tests cover TypeScript helpers and contract structure. Model quality requires a separate real-model report and human gold review.
- A related requirement, contract, user-visible behavior and acceptance test change together. Release G-01 to G-05 according to their original criteria. [Acceptance scenarios](spec/16-acceptance-testing.md) · [Release gates](spec/18-risks-gates.md).
- Add a migration for each storage change and retain the earlier schema definition and a fixture to verify upgrading it.

