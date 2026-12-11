# Milestone 02 — Extraction, review, and commit

9 November 2026. Windows x64, Node v24.11.1. [Milestone 01](milestone-01.md).

## Implemented behavior

- Text-only Ollama with metadata and capability probes, digest checks before and after each chunk, runtime version, and prompt and schema hashes. No tools, cloud fallback, or automatic downloads.
- Single inference worker, checkpoints scoped by notebook, chunk and revision, profile, digest, runtime version, language, prompt, and schema. Progress, events, heartbeat, cancellation, and bounded initial, repair, and transport calls.
- Whole JSON parsing with only the outer fence removed. AJV v2 schema, unique local IDs, endpoints, word limits, output language, inference opt-in, and acyclic includes. Quotations had to match uniquely, with Unicode code-point offsets. Fabricated and repeated quotes were not assigned arbitrary anchors.
- Drafts left canonical concepts and claims untouched. Partial coverage showed a warning and required explicit subset selection before planning.
- Planner found exact names and accepted aliases within a notebook. Users chose create, link, or skip. Commit remapped endpoints, flagged removed self-loops, and preserved notes and prior content.
- Contents, aliases, evidence, claims, graph revision, audit, outbox, and the domain receipt committed together. Replay with a new HTTP key returned the plan receipt and conflicts preserved the draft.
- Evidence, content, and relation claims had distinct review with reviewer, timestamp, and audit. Quote acceptance did not accept explanations or relations. Rejected evidence or loss of an active source could remove explained status.
- The UI supported analysis, review, progress and cancellation, saving and reloading plans, both languages, and opening the right source from a quote. It retained the Canva-inspired dashboard shell.

## Executed verification

`npm run check` passed Prettier, 10 Node tests, TypeScript/Vite build, and 3 Chromium tests. HTTP, SQLite, worker, and commit were real. Ollama was simulated.

New tests covered fabricated or repeated quotations, invalid IDs, language and inference rules, local-only metadata, repair limits, checkpoint reuse, partial and truncated output, cancellation, digest changes, cross-notebook targets, duplicate decisions, stale graph, independent support review, and full rollback when a mapping formed an includes cycle.

E2E followed source, extraction, manual link/create, pending commit, independent quote/content/relation acceptance, and return to source. It preserved old notes, reloaded the plan, switched languages, and checked 390px overflow. Axe found no violations in selected WCAG A/AA checks on review. UI traffic stayed on the app origin.

Screenshots: Vietnamese review (`extraction-review-vi.png`), English review (`extraction-review-en.png`), and mobile review (`extraction-review-vi-mobile.png`).

## Open verification

- Ollama did not respond on loopback during this session. Real Qwen quality, latency, RAM, and suitability for 16 GiB remained open at G-02.
- Token and language detection were heuristic. New chunks used 1,200 code points with 120 overlap. Calibrate the profile with a representative tokenizer and measurements.
- Duplicate quotes required repair or blocked the chunk. A manual occurrence picker remained open. Incoming IDs were chunk-local, and coalescing or linking across incoming records was unfinished.
- Undo, split, preferred-content editing, full return context and revision deep links, automatic grouping, and a real false-merge gold suite were unfinished. G-04 remained open.
- Restart marked running jobs interrupted or failed. Retry reused valid checkpoints. WP-12 kill, sleep, reclaim, and resume coverage remained open.
- Diagram export and versions, backup, restore, purge, and hardening were planned. Full P1 and GitHub CI execution remained open.
