# Milestone 07 — Reviewed document grouping suggestions

9 November 2026. Scope: FR-10/WP-07 and parts of T-10, plus default-off and manual consent aspects of FR-11/T-11. WP-06, WP-07, G-04, and P1 remained open.

## Implemented behavior

The baseline list and apply operations and Topics UI use the rule in ADR-0003. Preview reads committed, accepted content and accepted evidence on active revisions. Name matches are advisory. The user can read sources, select up to 100 suggestions, preview, and confirm. Apply adds source memberships and preserves existing notes, concepts, and topics. It requires no model. Topic creation uses a canonical key and durable receipt to survive retry and restart. [ADR-0003](../../adr/0003-reviewed-topic-grouping.md).

The UI handles loading, empty, and error states, reload, selection edits, and confirmation. Stale requests preserve canonical data. Re-select after a reload or language switch. The app kept the cream and purple dashboard reference.

## Executed verification

`npm run check` passed **28 Node tests**, **7 Chromium tests**, Prettier, and TypeScript/Vite build on Windows x64 and Node 24.11.1. Four new HTTP and SQLite tests covered:

- Stable preview IDs, unchanged graph, jobs, and concepts, a single graph revision increase for multiple memberships, and source and child membership preservation on deletion. A diagram fixture covered the `missing_dependency` guard.
- Several sources sharing a topic from one canonical proposal, restart across preview, apply, and receipt, and GET preserving a removed membership.
- Excluding mentioned-only content and pending or rejected evidence. Homonymous canonical IDs retain distinct keys, and punctuation-preserving name candidates stay advisory.
- Schema, Origin, CSRF, notebook boundaries, stale graph and source, and injected SQLite failures mid-batch. The deliberate 500 preserved memberships and revision, with clean foreign keys.

New Chromium E2E covered preview and edits, stale rejection and reload, confirmation, both languages, 390px without horizontal overflow, and axe A/AA. The browser stayed on origin and grouping required no inference. A fixture supplied accepted canonical data.

Reviewed screenshots were English preview (`topic-grouping-en.png`) and Vietnamese mobile (`topic-grouping-vi-mobile.png`). A full OS/browser and screen reader matrix, plus a pixel-fidelity baseline, remained open.

## Limits

AutoAnalyze, AutoGroup, and AutoCreateTopics were still false. Attempts to enable them returned `UNSUPPORTED_IN_PHASE`. Independent toggles and auto rules under T-11 remained open. Preview cache needed retention and redaction, and notebook scanning needed scale measurements. Real Qwen, general merge and split, diagrams and export, backup and restore, and release gates remained open. The baseline stayed unchanged, with Graphify used only for documentation integrity.
