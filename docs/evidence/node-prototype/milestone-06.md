# Milestone 06 — ReturnContext and source revision deep links

9 November 2026. Scope: FR-08, J-03, WP-06, and WP-08 reader behavior. Partial T-08, T-18, T-27, T-30, T-31, and T-34 coverage.

## Contract and behavior

- Knowledge extension **1.1.0** added GET `evidence/{evidenceId}/location` and `concept-lookup?chunkId&start&end`. Baseline Evidence lacked source, revision, and lookup fields. The baseline and bundle remained intact and schemas resolved offline. [ADR-0002](../../adr/0002-knowledge-api-extension.md).
- Resolve the exact source, revision, chunk, and range through SQLite relationships. Historical revisions work. Deleted or deleting sources return unavailable. Opening the reader rereads source metadata, including when the active revision changed while the concept was open.
- Lookup prefers associations at the exact revision and absolute code-point range, from mentions or concept evidence. One occurrence linked to one concept opens it. Multiple matches and a name or accepted-alias-only match require selection. Pending aliases are excluded. Lookup leaves canonical data unchanged and calls no model.
- Create a separate concept for a term with no suitable match. ReturnContext stores up to 20 tab sessionStorage records with notebook, source, revision, and chunk IDs, range, window scroll, and textarea scroll. It excludes quotations and canonical mutation data. Missing or cross-notebook context offers no fake return path.
- Returning restores exact revision and range. Convert code points to UTF-16 for the textarea, then wait for font and layout before focus and scroll. Reader position compensates for layout shifts such as a historical banner. Direct evidence links include IDs and range in the hash. Without saved scroll, measure wrapped text with reader font and width and bring the selection into view.
- Historical revisions show a banner and link to the active revision. Download uses the displayed revision. AnalyzeControl is hidden for historical revisions. Invalid or deleted source data reports an error and offers the topics route.
- A concept's mentions show quote, review status, and source navigation. Accepting a quote leaves explanation status unchanged. Changing selection or navigating away cancels obsolete lookup.

## Executed verification

`npm run check` passed **24 Node tests**, **6 Chromium tests**, Prettier, and TypeScript/Vite build on Windows x64 and Node 24.11.1. Graphify status was outside the product evidence.

Unit and domain checks covered UUID and range parsing, duplicate parameters, chunk mismatch, emoji and UTF-16 conversion, bad or cross-notebook cache, the 20-record cap, and preserving the CSRF session key. HTTP and SQLite checked occurrences, names, accepted aliases, unchanged graph revision, ID boundaries, range limits, immutable locations, historical revisions, and deleted sources.

Two Chromium tests used the real app and API without a model:

- A 2,200-line reader fixture with emoji exercised keyboard selection, concept and note creation, reload, replacing the active revision through a fixture, and returning to the original revision, selection, textarea scroll, and reader-relative offset within 2px on the measured viewport. Repeated selection reused the concept and a same-name candidate in another source remained advisory with no implicit evidence. The run covered both languages, axe A/AA, and off-origin requests.
- Mention evidence opened the original historical revision and selected quote. Download returned original bytes and the active revision link worked. Revision/chunk mismatch, another source's revision, and source deletion showed errors without a substitute textarea. At 390px there was no horizontal overflow and topics navigation remained available.

The 2,200-line fixture entered through the real API to isolate reader and return behavior from typing time. The application journey separately covers UI ingestion. Ollama did not respond on loopback and this milestone used no real model.

Screenshots: Vietnamese return (`reader-return-vi.png`), English ReturnContext (`return-context-en.png`), and mobile historical reader (`historical-reader-vi-mobile.png`).

## Limits

- The tab context is temporary. Font, viewport, or height changes can clamp scroll. IDs and ranges still need to match.
- Source replacement was seeded by `seedReplacementRevision`, pending a replacement API and UI. WP-13 still needed end-to-end purge and redaction of UI context.
- Name lookup scans the notebook and caps responses at 1,000 IDs. Scale benchmarks, fuzzy lookup, and full OS, browser, and screen reader coverage remained open.
- Direct concept-panel ingestion, general canonical merge and split, split undo, diagrams and export, backup and restore, real Qwen, and G-04/P1 acceptance remained open.
