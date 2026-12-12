# Milestone 03 — Dependency-aware undo

9 November 2026. Scope: extraction commit undo for FR-09, WP-06, and T-09. G-04 and P1 acceptance remained open. [Milestone 02](milestone-02.md).

## Behavior

- New commits stored affected concept, relation, and evidence pre- and post-images along with reverse references to contents, claims, aliases, mentions, topics, suggested sources, uploads, and redirects. Evidence tracked source status and active revision. Audit stored affected data only.
- `POST /notebooks/{notebookId}/changes/{changeId}/undo` used the existing contract, session, CSRF, idempotency, and `baseGraphRevision`. Stale graph returned 409 and another notebook returned 404.
- Undo compared current state to the post-image before deletion. New dependencies, edits, or reviews returned `UNDO_CONFLICT` with object counts. Missing or redacted pre-images were also blocked.
- A safe undo removed only IDs created by the commit and restored changed fields on existing concepts, relations, and evidence. Old shared sources and evidence stayed intact. Revisions advanced. Audit, outbox, and receipt shared a transaction. Replay with a new key returned the existing result.
- Undo invalidated the plan and retained draft choices for replanning. The Vietnamese and English UI offered confirmation, keeping the save, conflict details, and concept links. Undo and replanning did not call a model.
- Multilingual alias tests identified an extra `id` in the response DTO. The fix retained stored IDs and removed the undeclared response field.

## Executed verification

On Windows x64 and Node 24.11.1, `npm run check` passed formatting, 13 Node tests, TypeScript/Vite build, and 3 Chromium tests. HTTP, SQLite, and domain commit were real. Extraction used simulated Ollama.

Three new tests verified restarting before undo, restoring aliases, contents, claims, and localized labels, returning old evidence to pending, preserving notes and sources, increasing revisions, allowing unrelated changes, receipt replay, concurrent retries, and notebook, schema, and stale boundaries. Blocking cases included notes, membership, claim review, source links, inactive revisions, new evidence references, and legacy or redacted audit. Fault injection after early deletes rolled back the full transaction. FK checks passed.

E2E reopened review, dismissed confirmation, undid a commit, reloaded its invalidated state, replanned and saved, reviewed quote/content/claim, and verified that another undo was blocked. At 390px there was no horizontal overflow. Axe found no violations in the selected WCAG A/AA conflict-state rules. UI requests stayed on origin and the flow made one extraction call.

Mobile conflict screenshot (`undo-conflict-vi-mobile.png`).

## Limits

- Scope was undo of extraction commits. General canonical merges and previewed splits remained open. The UI explained conflicts and offered checking affected concepts. G-04 and WP-06 remained open.
- Conservative aggregate checks can block same-aggregate edits that do not conflict semantically. Large-workspace audit size and undo time were unbenchmarked.
- Pre- and post-images were stored in unencrypted local SQLite. Purge would have to redact them. The redacted fixture covered the guard only.
- Plan and change IDs lived in sessionStorage. Backend undo survived restart, but a new browser session lacked a history view for discovering old IDs.
- Real Qwen, diagram export, backup and restore, and GitHub CI execution remained open.
