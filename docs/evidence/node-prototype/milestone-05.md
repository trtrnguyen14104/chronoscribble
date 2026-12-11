# Milestone 05 — Knowledge history and split preview

9 November 2026. Scope: FR-09, WP-06, T-09, and parts of T-28 and T-30. WP-06 and P1 remained open.

## Contract

Specification 07 requires reviewed splits for undo conflicts. The baseline lacked split and history DTOs and routes. ADR-0002 introduced `knowledge-api-v1.json` under `/api/v1/extensions/knowledge-v1` with the shared offline validator and router. Tests checked route, schema, and operation ID collisions and baseline hashes. The bundle remained intact. [ADR-0002](../../adr/0002-knowledge-api-extension.md).

## Implemented behavior

- Notebook-scoped history shows graph revision, time, operation, undo or redacted status, and current extraction source names. It supports finding a change in another session. It still scans the notebook before pagination.
- The user selects a concept linked by the extraction change, a new name, and that change's contents, aliases, and claims to transfer. Topic membership copies require an explicit selection. Current preferred content stays on the original concept.
- Preview shows contents, remapped relation direction, quotations, read-only evidence review, counts, and scope. It writes no canonical data. SQLite keeps previews available by URL after refresh or restart. Confirmation is separate and no model is called.
- Commit verifies namespace and notebook, schema, graph and plan revisions, provenance, active source revision, and fingerprint. It creates a canonical UUID and transfers selected records. Other names, notes, contents, and claims remain on the original concept. Existing memberships remain and new ones are opt-in. Status and revision, audit, outbox, and receipt update atomically.
- Preserve a relation when other claims remain and remove it when empty. The transferred claim goes to the new relation with its evidence and pending review. Transferred content and aliases also need review. Evidence anchors and prior quote acceptance stay intact.
- Concurrent or retried identical commits return the same result, including with a new HTTP key. Drift returns 409 and preserves the preview. Redacted changes expose no split options or preview.
- The Canva-inspired app shell included history navigation, both languages, and a 390px mobile layout.

## Executed verification

`npm run check` passed Prettier, **20 Node tests**, TypeScript/Vite build, and **4 Chromium tests** on Windows x64 and Node 24.11.1. Fault tests deliberately logged INTERNAL_ERROR from injected SQLite failures to verify rollback.

Real HTTP and SQLite tests checked preview isolation, restart before commit, moving one of multiple claims, preservation of source, evidence, and notes, explicit membership copies, other accepted claims remaining accepted, moved claims returning to pending, receipt replay despite JSON key order, simultaneous requests, stale graph after edits, cross-notebook input, CSRF, Origin, schema, preferred content, inactive sources, redaction, and mid-transaction failure. Empty relations were removed and FK checks passed.

E2E seeded the real Store and Knowledge services without inference. The UI opened history, selected content, aliases, and a claim, opened a quote, previewed, reloaded, switched languages and mobile layout, confirmed, reloaded, and opened both concepts. Later notes and expected claim and evidence counts remained. No implicit review, extraction, or off-origin request occurred. Axe covered selected WCAG A/AA rules.

Screenshots: English preview (`split-preview-en.png`) and Vietnamese mobile preview (`split-preview-vi-mobile.png`).

## Open work

- Splits covered contributions from an extraction linked to an existing concept. Arbitrary canonical splits, canonical merge, and automatic split undo remained open. The UI explained the scope before confirmation.
- Other sessions can open a saved preview URL. A listing UI, retention, cleanup, and privacy redaction of previews and audit remained open under WP-13.
- Full ReturnContext, revision deep links, and paraphrased incoming records remained open. G-04 needed gold evidence, and simulated and seeded flows did not exercise real Qwen.
- Diagram and export, backup and restore, purge, model benchmarks, and release gates remained open.
