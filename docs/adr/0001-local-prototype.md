# ADR-0001 — Local web prototype on Node 24

Status: Superseded by [0005](0005-python-local-service.md)

## Decision

Run a Node 24 service with the React/Vite UI and Local App API on the same loopback origin. Use `node:sqlite` and the v2 DDL baseline, with no ORM or native SQLite addon. The reference build and tests used Node 24.11.1 on Windows. `node:sqlite` emitted an ExperimentalWarning, and broader packaging and OS support were open.

The prototype copied baseline JSON Schema and OpenAPI bytes into `packages/contracts/` and resolved them offline with AJV. Tests checked the hashes against the original spec bundle where present. The original bundle and manifest remained intact. Unimplemented endpoints returned `UNSUPPORTED_IN_PHASE`. The P1 APIs covered a subset of P1 capabilities at this milestone.

The UI followed the Canva dashboard reference with a cream background, sidebar, purple accent, recent documents, and activity. It preserved readable contrast and keyboard navigation. Thumbnail dimensions did not establish approved design measurements. The prototype had the application shell and excluded a landing page and quiz UI.

## Persistence and trust boundary

- A 256-bit CSPRNG bootstrap token was valid once for 120 seconds. It lived in the launcher fragment and workspace launcher file and stayed out of logs.
- The session cookie used HttpOnly, SameSite=Strict, and path `/api`. Sessions lived in memory with a 120-minute idle timeout. The tab stored CSRF in sessionStorage. Bootstrap and cookie values stayed out of localStorage. Refresh worked in the same tab, and a new tab required a new launcher session.
- Mutations checked exact Host, Origin, session, CSRF, schema, and required idempotency and preconditions. The API used managed paths.
- Uploads were limited to 50 MiB per file. Staging used UUIDs and blobs used SHA-256. Original bytes and normalized text and hashes were stored separately. A finalize receipt prevented duplicate sources.
- Text used NFC and LF. Chunk offsets counted Unicode code points. New chunks used up to 1,200 code points with 120 overlap to leave room for system prompt, schema, and output. Existing chunks were preserved. Qwen token estimation still needed G-02 measurements.
- PDF parsing ran in a child process with a 256 MiB heap, 30-second timeout, 500-page cap, and two-million-code-point cap. The reader presented normalized text. PDFs without text reported `needs_ocr`.
- Runtime configuration used HTTP loopback, pinned `localhost` to an IP literal, rejected redirects and remote model metadata, and probed with JSON Schema and `think:false`. Probes omitted tools and automatic model downloads.

## Open limits at the milestone

G-01 needed an installer, a runtime bundle, an OS and hardware matrix, and workspace picker UX. G-02 still needed a real Qwen Vietnamese and English benchmark despite digest checks before and after extraction. G-03–G-05 needed release evidence for diagrams, merge and undo, and restore.

Source revision replacement, ingestion recovery checkpoints, leased staging/blob garbage collection, soft deletion and purge, notebook deletion, portable import, and backup were unfinished. Automation required a corresponding owner service. The worker supported ingest, probe, and extract. Running jobs became failed on process exit. Extraction retry could reuse matching digest, runtime, prompt, schema, and settings checkpoints. Full automatic reclaim and resume were open.

Search read canonical notebook data directly and returned graphRevision and indexGraphRevision. An incremental index and scale benchmark remained open. Some list repositories fetched all rows before slicing a page. WP-14 tracked evaluation of SQL keyset pagination.

A guarded textarea with `aria-readonly` supported keyboard caret movement on Chromium. The control left source text immutable. Unsaved note drafts lived in memory by concept ID. Reload or tab close warned about unsaved work.

Extraction commits stored aggregate pre- and post-images to check undo dependencies. Undo, audit, outbox, and receipts shared a transaction and revisions increased. The conservative check needed large-notebook benchmarks and a previewed split flow. Purge would need to redact old audit values. Automatic undo required pre-images for legacy changes.

New plans froze `exact_overlap_v1`, group IDs, and the draft/chunk-context fingerprint in additional metadata. The rule grouped exact overlap occurrences only. Similar names and aliases did not authorize linking. Plans without metadata kept earlier semantics. The metadata tables left the baseline and portable schema version intact.

## References

- [Node 24 SQLite API](https://nodejs.org/download/release/v24.16.0/docs/api/sqlite.html)
- [Vite prerequisites](https://vite.dev/guide/)
- [Ollama structured outputs](https://ollama.com/blog/structured-outputs)
- [Ollama thinking control](https://ollama.com/blog/thinking)
