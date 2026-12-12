# ADR-0002 — Knowledge API v1 extension

Status: Superseded by [0007](0007-canonical-contracts.md)

## Gap and decision

FR-09, WP-06, document 07, and T-09 require a reviewed split when undo conflicts. Baseline OpenAPI had undo and extraction merge plans. A split and history needed separate DTOs and endpoints.

Add machine-readable `knowledge-api-v1.json` under `/api/v1/extensions/knowledge-v1`. Register it in the same offline validator and router as the baseline, with Host, Origin, session, CSRF, idempotency, and transaction handling. Preserve baseline paths, schemas, operation IDs, and bundle hashes. The extension is a versioned implementation decision.

## Split scope

From an audited extraction change with provenance, the user selects a linked concept, additions to content, aliases, and claims, and a name for the new concept. Preview before confirmation and transfer only selected IDs. Preserve other names, notes, contents, claims, and memberships. Copy memberships only when selected. Keep canonical IDs and historical scenes intact.

Evidence anchors and review remain unchanged. Transferred contents, aliases, and claims return to review in the new identity. Keep the current preferred content on the original concept and resolve new preferences separately. Preserve relations with remaining claims and remove empty ones. Check notebook/source ownership, FKs, and includes acyclicity before commit. Stale graph or changed input returns 409 and rolls back.

Preview leaves canonical data untouched. Commit writes a split-plan receipt, audit, and outbox in one transaction. Retries create one concept. Plans survive reload and require no model calls. History is notebook-scoped and keeps redacted content hidden.

## Source navigation in extension 1.1.0

Journey J-03 requires occurrence, name, and accepted-alias lookup plus the exact revision, chunk, and range for evidence. The baseline Evidence DTO exposed only chunk ID. Add two scoped GET operations with request and response schemas: `evidence/{evidenceId}/location` and `concept-lookup?chunkId&start&end`.

Resolve immutable IDs and offsets. Historical revisions can still be read. Deleted or deleting sources return unavailable. Lookup prefers exact occurrence by revision and absolute range. Name and accepted-alias results are advisory and require no writes or inference. Convert Unicode code points to UTF-16 at the browser textarea boundary.

`ReturnContext` uses tab sessionStorage for IDs, ranges, scroll, and reader position so layout shifts can be corrected. It carries neither evidence content nor access grants. Reopen using current source metadata to avoid a stale active revision. Revision, chunk, and range links work independently of cache. Restore scroll only for a matching notebook and location while context is available.

## Later addition and limits

Extension 1.2.0 adds canonical merge preview, commit, and undo plus concept split options and mention selection. `SplitInput.changeId` is optional. With it, scope stays on extraction history and requires selected content. Without it, the user selects current contents, aliases, claims, and mentions. Preferred content and notes remain. Recheck ownership, source revisions, and fingerprints at commit. The shared split UI identifies transferred interpretation as pending.

Canonical merge marks the source identity merged and creates an acyclic same-notebook redirect. Preserve source notes and pre-images as well as target notes and preferred content. Remap relation endpoints and preserve separate claims from equivalent relations. Reject self-loops and includes cycles. Omit the private undo snapshot from public DTOs. Receipts replay after restart. Undo uses a conservative whole-notebook identity fingerprint and advances the revision.

The extension also adds layout and promotion for diagram update jobs. Promotion checks diagram ETag, preview ownership and version, and dependency fingerprint before writing a new version. The baseline update-preview did not define a separate promotion step. The original routes, schemas, and bundle stayed intact.

The confirmation UI explains that automatic split undo is unavailable. Redacted history and legacy records without a pre-image cannot restore old data. Purge must redact identity and split previews, audits, and dependent caches. G-04 requires false-merge tests and gold evidence.
