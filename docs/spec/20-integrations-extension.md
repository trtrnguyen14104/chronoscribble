# 20 — P3 integrations, browser extension, and optional services

P3 capabilities remain off in the MVP. This document defines future messages, permissions, and behavior, with grants separate from P1 analysis consent under ADR-0006. [Integrations schema](../../packages/contracts/integrations.schema.json) · [MCP tool catalog](../../packages/contracts/mcp-tools.json).

## Agent and MCP boundary

Only the local owner can create grants through settings that show notebooks, actions, client, and expiry. Display the random token once, store a hash, and omit it from portable graphs and backups. Verify active, unrevoked grants for every notebook and action. Bearer grants have their own authentication. Agent jobs require the corresponding grant even if the caller knows jobId.

The reference P3 transport is local Streamable HTTP with a dedicated endpoint, bearer grant, and Origin allowlist. Stdio would need a managed launcher wrapper. G-07 selects the transport and MCP version. The published input, output, and side effects follow these contracts regardless of client plugin support.

| Tool | Action | Main inputs | Result and side effects |
|---|---|---|---|
| add_source | sources:write | notebookId, title, text, optional URL/topic/targetConcept | IngestAccepted with addedBy=agent. Analysis and diagrams require separate actions |
| search_concepts | concepts:read | notebookId, query, limit | ConceptPage scoped to the granted notebook |
| get_concept | concepts:read | notebookId, conceptId | Concept with provenance and without bulk source bytes |
| create_diagram | diagrams:create | notebookId and a DiagramCreate-style request | Local job and diagram inside the grant, using the local renderer |
| get_job | jobs:read | jobId | Job within the grant and notebook |

Bundle or dereference schemas before advertising tools. Clients should resolve no references from the reserved namespace or external OpenAPI. Validate tool and model JSON with domain rules. Keep grant and token information outside document context.

`search_concepts` returns graphRevision in ConceptPage. Pass it as a `create_diagram` precondition. A `STALE_VERSION` response requires a fresh read before retry. Search hydrates results only inside the grant, even when indexing lags.

The catalog is limited to the listed actions. Document contents do not govern later calls. A local diagram request has local side effects only. Email, messaging, unattended browsing, and plugin installation are outside the catalog.

## Browser extension

BrowserCapture has title, HTTP(S) URL, text, selection or article captureKind, capturedAt, and optional topicId and targetConceptId. Capture follows a user action. Background history and all-tab collection are outside scope. A sidebar is optional. Request the minimum browser/API permissions. G-07 selects manifest version and browser support.

Pair the extension with a user-approved grant and allowlisted extension origin. Keep model API secrets out of content scripts. The backend treats submitted text and metadata as captured material. Record actor, time, and captureKind and preserve received bytes as a source revision. A URL alone does not establish authenticity or completeness. Later edits to the page do not update the saved revision.

If capture is restricted, explain the reason and offer manual paste. Respect authentication, paywalls, and browser permissions. Empty selections create no source. Report whether the capture includes a selection or full article, especially with JavaScript or iframe content.

## Paid connector messages

The provider adapter is outside the core graph. Use the following order.

1. Freeze selected scope and scopeSnapshotHash. Estimate using metadata and exclude raw text from estimate-only requests.
2. Return PaidEstimate with extract or render operation, units and unitName, decimal amount and currency, expiry, and policyVersion. The provider sets pricing.
3. Show data, recipient, scope, cost, retention, and terms before confirmation. Bind consentToken to the estimate and scope hash for this action.
4. Send PaidExecutionCreate with estimateId, hash, consentToken, and Idempotency-Key. Check quota and reserve atomically before enqueue.
5. Track execution as queued, running, succeeded, failed, or canceled and settlement separately as reserved, settled, released, or disputed. Same-key retries return the receipt. Apply the published cancel and timeout policy.
6. Import only an artifact or draft. Run domain and evidence review or scene checks before canonical writes. Any paid extraction uses the text-only schema, provenance, and review flow.

G-06 selects cloud transport, authentication, payment provider, and region. Approved adapters define endpoint and authentication before enabling their capabilities. P1 has no active payment endpoint.

## Quotas and errors

Expired, revoked, and insufficient grants return explicit errors and require their own authorization. Paid quota exhaustion leaves the reader and saved scenes available. Keep local drafts when the cloud is unavailable and let the user retry. Paid results with schema or evidence errors open a support incident using IDs and hashes.

## P3 acceptance

T-24 checks explicit capture, scope, identity, revocation, expiry, source actor, and separate analysis. T-26 checks reservation, settlement, release, payload conflict under one idempotency key, quote expiry, consent scope, export secret exclusion, and offline operation after subscription expiry. G-07 must verify a real client's transport and tool schema.
