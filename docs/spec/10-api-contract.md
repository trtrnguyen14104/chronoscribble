# 10 — MVP API v1

The canonical OpenAPI 3.1.1 document lists routes registered by Python. The shared domain and extraction schemas define data shape. This specification describes target behavior and links it to acceptance evidence. [OpenAPI](../../packages/contracts/openapi.json) · [Domain schema](../../packages/contracts/domain.schema.json) · [Extraction schema](../../packages/contracts/extraction.schema.json) · [Traceability](17-traceability.md) · [Acceptance](16-acceptance-testing.md).

## Transport and sessions

The launcher supplies `http://127.0.0.1:{port}/api/v1` using the selected local port. P1 binds to loopback and serves the UI and API on the same origin. Browser sessions use an HttpOnly, SameSite=Strict cookie scoped to `/api`. Mutations require X-CSRF-Token and the exact Origin. Set the Secure cookie attribute when serving over HTTPS.

Generate a one-time bootstrap token with a CSPRNG and pass it in the launcher fragment. POST `/session/bootstrap` verifies Host, Origin, and expiry before exchanging it. Keep tokens out of server URLs and logs. `/health` reports minimal process status without private data. Other routes require a session. Future agent tokens use their own scoped grants.

## Conventions

- Use UTF-8 JSON with `application/json`, canonical UUIDs, RFC 3339 UTC timestamps, and positive resource revisions. Return the resource shape directly.
- Lists use `{items,nextCursor}`. Opaque cursors bind filters and sort order and end with `nextCursor=null`. Limit is at least 1 and bounded by `defaults.json`. Break sort ties with ID. Invalid cursors return `INVALID_CURSOR`.
- ConceptPage includes graphRevision for preconditioned requests. SearchHitPage has graphRevision and indexGraphRevision at page level, including empty pages.
- Resource and job creation uses Idempotency-Key where OpenAPI requires it. Scope keys by session owner, method, and path. Replaying the same hash returns the same status and body. A different hash returns `IDEMPOTENCY_CONFLICT`. HTTP deduplication has a configured expiry.
- Existing aggregate writes use If-Match and ETag. Missing preconditions return 428. Stale writes return 409/STALE_VERSION with currentRevision. PATCH permits only the operation's editable fields.
- Job creation returns 202 with Job. Synchronous creation returns 201, and successful deletion without a body returns 204. GET of a failed persisted job can return HTTP 200 with `state=failed`.
- Endpoints accept managed resource IDs and structured inputs. Arbitrary file paths, raw SQL, shell commands, and executable SVG are outside the API.

## API groups and ownership

| Group | Behavior |
|---|---|
| /health, /session/bootstrap, /capabilities | Process health, local session, and phase and runtime capabilities |
| /settings/preferences | Interface language and default notebook flags |
| /settings/model and /test, /setup, /models, /usage | Python API for configuration, probes, onboarding, native and compatible model discovery, and usage reads |
| /notebooks | Create, list, read, rename, and delete with dependency handling |
| /notebooks/{notebookId}/uploads | Session, bytes, and finalize or cancel |
| /notebooks/{notebookId}/sources | Create text or URL with text, list or read revisions and chunks, delete, and analyze |
| /notebooks/{notebookId}/topics | Manage hierarchy and memberships, with separate suggestion and apply operations |
| /notebooks/{notebookId}/concepts | Allowed-field CRUD for names, aliases, content, and notes. Use the owning endpoint for relations |
| /notebooks/{notebookId}/relations | Create or edit with origin=user |
| /notebooks/{notebookId}/evidence/{evidenceId}/review | Accept or reject support while preserving the quote |
| /notebooks/{notebookId}/merge-plans | Create and edit plans, then commit with baseGraphRevision and idempotency |
| /notebooks/{notebookId}/changes/{changeId}/undo | Check dependencies and resolve undo conflicts |
| /notebooks/{notebookId}/diagrams | Create metadata and generation jobs, read versions, save scenes, preview updates, and export |
| /notebooks/{notebookId}/search | Find literal substrings in source titles, source text, topic and concept names, notes, and accepted aliases without inference |
| /jobs, /jobs/{jobId}, /jobs/{jobId}/events, /jobs/{jobId}/cancel | Poll, read event cursors, and cancel idempotently |
| /artifacts/{artifactId}/content | Stream managed artifacts without exposing filesystem paths |
| /backups, /restores | Backup jobs and staged restore, with separate confirmation for applying restore |

OpenAPI defines operation shape. The table describes target semantics. Report capabilities explicitly. P2 quiz and P3 agent and billing are outside the MVP API.

The Node prototype used `/settings/runtime`, `/extensions/analysis-v1/settings`, `/extensions/analysis-v2/settings`, and `/extensions/knowledge-v1`. [Python decision](../adr/0005-python-local-service.md) · [Prototype evidence](../evidence/node-prototype/).

## Model connections

The four provider values are `openai`, `anthropic`, `gemini`, and `openai_compatible`. The compatible branch also has preset, Base URL, HTTP consent, regular and cold-start timeouts, and schema support status. Both branches have model ID, key and Jev configuration status, revision, probe state, and `autoAnalyze`. `apiKey` and `jevKey` are write-only. GET and PATCH responses expose status flags. PATCH uses If-Match and CSRF. Where supported, omission retains the key and an empty string clears it.

Workspace `autoAnalyze` records whether a saved connection may analyze documents. Changing provider, model ID, preset, Base URL, HTTP acknowledgement, Jev enablement, or a key requires saving with permission off and enabling analysis for the new connection. For compatible connections, POST `/settings/model/test` with `automaticImports=on` or `automaticImports=off` and `If-Match` verifies the connection with synthetic input and enables analysis in the same transaction after success. Omitting the query parameter only tests the connection. Output budget and timeout changes may retain document permission. Running or queued jobs cannot continue under a stale connection revision.

Source analysis reads include a machine-readable `blockedReason` when the worker or saved connection is unavailable for analysis. The reader distinguishes model setup, verification, and whether analysis is enabled. The connection UI selects automatic import analysis by default before activation. GET and PATCH `/settings/model/import-automation` expose the effective setting for saved connections, including local models. PATCH uses CSRF and the model revision. The graph projection promotes an analyzed source's main concepts to the surrounding graph. A source with concepts is a virtual focus in its own view, with its main concepts visible. A focused concept returns up to two descendant levels and `parent` identifies the branch to open when navigating up.

Analyze and Reanalyze accept optional `structureOptions` for explicitly authorized outline recovery. `extractConcepts` runs regular concept extraction alongside recovery. In the outline and candidate flow, `suggestConcepts` enables LLM candidate proposals and `rewriteSummaries` requires candidate proposals. Source analysis reads expose `canRecoverStructure` and a `draftOutline` with parent IDs, review flags, and chunk-relative anchors for the active revision.

Source analysis and the study job result can report `ambiguousRelations`. The count covers relations whose endpoint resolves to multiple concepts after publication. The valid nodes remain available for review.

Source analysis includes `sourceDrafts` while an incomplete run has source-backed drafts and `sourceDraftsOutdated` when those drafts can be refreshed. `POST /analysis/retry` with `sourceOnly: true` publishes or refreshes source-backed drafts for a terminal incomplete run and returns the existing job. The action uses the saved revision, requires no model connection, and preserves the original coverage and error.

Semantic source analysis exposes the decision engine, candidate retrieval mode and exact unclassified ranges in `missing`. Concept projection accepts `hops=1..3` and visits incoming and outgoing relations while preserving direction. Topic projection exposes groups and reviews. The topic semantic group review mutation accepts or removes a proposal.

The knowledge graph projection supports `kind=source` with the source ID. With `depth=limited`, it returns the focus node and two levels of descendants through hierarchy and accepted inclusion relationships. Edges link returned nodes, and `hiddenDescendants` counts deeper descendants. The canvas requests `kind=notebook&depth=all` for **Show all**, subject to the projection's size limits.

GET `/notebooks/{notebookId}/tree` also returns note placements for Notebook overview. Each placement identifies the inclusion parent and a source with supporting evidence when available. The same parent selection rules apply to the tree and canvas.

The notebook source list includes optional `analysis` with the latest connected job state and progress for the active revision. `reviewPending` indicates that a completed draft awaits review. The document analysis endpoint provides job actions and errors.

POST `/test` probes with synthetic data. HTTP 200 returns `ok`, `classifier`, `revision`, and `schemaSupport` for compatible connections. Successful native probes verify structured output. Failures use the standard error body.

| Category | Representative codes |
|---|---|
| unreachable | MODEL_NETWORK_ERROR, MODEL_LOCAL_OFFLINE |
| auth | MODEL_KEY_REQUIRED, MODEL_KEY_REJECTED |
| quota | MODEL_QUOTA, MODEL_RATE_LIMIT |
| overloaded | MODEL_PROVIDER_BUSY for HTTP 503/529 |
| model_not_found | MODEL_NOT_FOUND |
| timeout | MODEL_TIMEOUT |
| endpoint/output | MODEL_ENDPOINT_INVALID, MODEL_ENDPOINT_OR_MODEL_NOT_FOUND, MODEL_OUTPUT_INVALID, MODEL_OUTPUT_TRUNCATED |

POST `/models` accepts a target and optional write-only key for compatible discovery. If the provider returns no listing, return an empty list and allow manual IDs. GET `/usage` reports input tokens, output tokens, request count, and responses without valid usage. Jev has its own rows with `provider: "jev"` and the classifier preset and endpoint.

## Standard errors

The body includes stable `code`, potentially localized `message`, `requestId`, `retryable`, and any allowed `fieldErrors`, `currentRevision`, or `details`. Diagnostic responses omit prompts, raw responses, secrets, and absolute paths.

| HTTP | Example codes | Client behavior |
|---|---|---|
| 400 | INVALID_REQUEST, INVALID_CURSOR | Correct the request before retry |
| 401/403 | SESSION_REQUIRED, ORIGIN_FORBIDDEN, CSRF_FAILED | Reestablish the session or stop. Writes require deliberate retry |
| 404 | NOT_FOUND | Keep other notebooks' resources private |
| 409 | STALE_VERSION, MERGE_REVIEW_REQUIRED, IDEMPOTENCY_CONFLICT, UNDO_CONFLICT | Keep the draft, fetch current state, and resolve |
| 410 | SOURCE_CONTENT_UNAVAILABLE | Report missing or purged original bytes |
| 413/415 | PAYLOAD_TOO_LARGE, UNSUPPORTED_MEDIA_TYPE | Remove the affected file and continue the rest of the batch |
| 422 | INVALID_SCOPE, INVALID_GRAPH, EVIDENCE_MISMATCH, UNSUPPORTED_IN_PHASE | Show the domain error and a recovery action |
| 428 | PRECONDITION_REQUIRED | Fetch the revision before writing |
| 429 | LOCAL_QUEUE_FULL | Wait or cancel a local job |
| 503 | MODEL_UNAVAILABLE, MODEL_INCOMPATIBLE | Keep the reader available and offer runtime settings |
| 507 | INSUFFICIENT_STORAGE | Stop writing and offer safe backup or cache cleanup |

## Operation details

**Analyze with review** prepares an ExtractionDraft before commit. The connection flow handles one source per request, requires analysis permission, and freezes source and connection revisions and output settings. Reviewed results can be committed with pending evidence. **Merge commit** checks planRevision, baseGraphRevision, and evidence state in one transaction.

Uploads and pasted text can carry `targetConceptId`. Sources and Knowledge add the source ID to `suggestedSourceIds` in the same notebook pending review. A selection-based concept includes a mention range. The server checks the range and reads the quote itself. Accepted reviews carry a server-assigned timestamp and `local_owner`.

The revision chunks endpoint accepts `include=reviewedConcepts`. Each returned chunk includes the canonical IDs and chunk-relative code point ranges for accepted concept content with accepted evidence in that chunk. Historical revisions use the same query with their own revision ID.

Revision downloads stream the matching managed blob by notebook, source, and revision. New uploads and pastes preserve original bytes. Legacy and portable sources that lack bytes return `SOURCE_CONTENT_UNAVAILABLE`. Downloads default to attachment with a sanitized filename. Fetch a DiagramVersion directly by ID.

PreferencesUpdate merges the patch into existing settings and validates the result. `autoCreateTopics=true` requires `autoGroup=true`, or the API returns `INVALID_SETTINGS`. Workspace preferences default only new notebooks. Change `Notebook.automation` with notebook PATCH and If-Match. Model data-sharing permission is separate under `/settings/model`.

**Scene save** validates draft relation mappings, scope, and font and template versions against the base diagram revision before creating a new DiagramVersion and moving the pointer atomically. **Export** uses diagramVersionId, SVG or PNG, scale, and background, with no graph mutation. **Restore** validates into staging before requiring a confirmationToken bound to the validated manifest.

## API evolution

Add fields in ways compatible with client DTOs and strict schemas. Use `/v2` or formal negotiation for breaking changes and versioned migrators for exports. Contract tests cover success and error examples, required parameters, request and response schemas, security, and all references.
