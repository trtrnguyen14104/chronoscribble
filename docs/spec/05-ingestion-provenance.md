# 05 — Document ingestion and provenance

P1 accepts PDF with selectable text, UTF-8 Markdown and TXT, pasted text, and user notes. URL metadata accompanies text supplied by the user. Scanned PDFs are retained and marked `needs_ocr`. Separate images and OCR belong to P2, and the P1 API reports unsupported capabilities. Agents and extensions use the same ingestion contract when enabled in P3.

## Source lifecycle

`importing → processing → ready`, with `processing → needs_ocr | failed` and `ready/failed/needs_ocr → deleting → deleted`. A temporary upload becomes a canonical source only after finalization. A failed new revision preserves the previous `activeRevisionId`. Retry creates a new job linked to the staged revision if the input still matches and preserves readable content.

A SourceRevision is immutable. It hashes the original blob when available and normalized extracted text separately. Title and membership can change without changing content revision. Changing parser versions or rerunning OCR creates a new revision and preserves the old anchors.

## Upload protocol

1. POST an upload session with notebookId, fileName, mediaType, byteSize, and optional expected SHA-256. The server checks the capability and limits and returns uploadId. An empty supported file returns `INVALID_DOCUMENT` before creating a session.
2. PUT all bytes for the upload ID as `application/octet-stream`. The MVP uses single-part uploads. Check Content-Length when present and count streamed bytes. File names are metadata.
3. POST finalize to verify byte count and any supplied hash. The server returns the Source and ingest Job. Finalization is idempotent per session.
4. Unfinalized sessions expire according to the proposed configuration. Clean staging under a lease. A full disk returns `INSUFFICIENT_STORAGE` even if metadata was already created.

Same-device uploads use the managed endpoint and file bytes. Within a notebook, byte or text hash matches trigger a preview that offers source reuse or a meaningful new revision. Different hashes create distinct sources even when filenames match, unless the user explicitly replaces the revision of an existing source.

## Parsing and normalization

- Check file signature, MIME type, and extension. Treat Markdown, HTML, and scripts from sources as data.
- Password-protected PDF returns `ENCRYPTED_DOCUMENT`. Keep passwords out of logs and artifacts.
- Parse by page or block. Record pageStart/pageEnd and a block ID where the parser supports it. The reader renders the original PDF bytes for visual reading and keeps a separate normalized-text view for citation offsets. It derives a nested outline from identifiable headings in source order without model access. A concept with accepted source content and an accepted quotation appears under the heading preceding the quotation. The link opens that quotation in its recorded revision.
- Preserve the rows and columns of recognizable ruled PDF tables in the reading view. Join a table across a page break when its column headings repeat. Normalize wrapped cell text in reading order. Recognize unruled tables when a header and consecutive rows share clear column alignment. Keep ambiguous layouts as reading-order text and retain the original PDF.
- Use the Markdown table header to determine the grid width. Preserve empty cells and the positions of supplied cells in ragged rows. Retain front matter in the immutable source while keeping it out of heading extraction.
- Convert CRLF and CR to LF, normalize to NFC, and coalesce horizontal whitespace in prose and cell text before assigning offsets. Preserve Markdown row breaks and code indentation. Use a versioned list of non-display control characters to remove. Preserve accents, casing, and terminology.
- Keep immutable normalized text, its hash, and parser version. PDF positioning can be approximate at page level. The UI describes locator precision accurately. Store ranges mapping normalized code-point offsets to PDF pages and reliable cell boxes. Synthesized Markdown delimiters have no page coordinates. A matching box is transformed in the PDF viewport. Page-only anchors open that page alongside the normalized quotation.
- If parsing yields no meaningful text, report `needs_ocr` with diagnostics. Empty extraction is a legitimate outcome.

## Chunking

Prefer heading, paragraph, and sentence boundaries. Keep code points intact and each chunk within one source revision. Use a compatible tokenizer or a conservative estimate and record the method. The total budget covers system prompt, glossary and context, chunk, output, and a safety margin.

The local parser cleans PDF reading-order text before storing the revision and its page and table locators. The local chunker groups smaller sections toward 3,200 Unicode code points, favoring paragraph and line boundaries. Keep structured Markdown and PDF ranges contiguous, and split long tables between rows. A continued table can receive column headings as context outside its quotable range. Unstructured text uses a 120-code-point overlap.

Proposed defaults can be adjusted in `defaults.json`. G-02 determines them after benchmarking. Overlap preserves context and every chunk stores a range in normalized text. Deduplicate overlap evidence by source revision, absolute range, and quotation hash.

The local model reads one target chunk at a time. Any neighboring passage must be labeled context. Evidence must point into the allowed range. To use evidence from another chunk, the request would have to include that chunk's anchor. P1 restricts evidence to the target chunk. A title is context and does not by itself support claims.

## Evidence anchors

The LLM returns verbatim quotations. Code locates them in the NFC/LF text sent to the model and computes code-point offsets. If several occurrences match, the draft offers candidates or uses enough local context to disambiguate. A failed match is marked failed and cannot support a valid stated claim.

Matching normalization must be reversible and preserve accents and negation. If whitespace normalization finds a match, store the precise source text and mark it `normalized`. Semantic review remains separate.

## Partial failures, updates, and deletion

A parser crash preserves staging and safe diagnostics. With missing chunks, the UI reports coverage. When only some sources are analyzed, retain the missing source and chunk list and surface gaps when resolving a diagram scope.

Existing quotations remain attached to their original revision. When the user replaces a source revision, only successful parsing promotes the new revision. Review and commit knowledge changes separately. Old graph claims can remain visible with a superseded source label and a review route. Quiz policy can exclude superseded sources from new questions.

Before deletion, determine which concepts and claims have other evidence. User-created concepts and personal notes can survive without sources. A hard purge removes the source's quotations, chunks, and derived snapshots as required by INV-16.

## Acceptance

T-03, T-04, T-05, T-22, and T-31 cover decomposed Vietnamese Unicode, CRLF, repeated quotations, scans, password-protected PDFs, malformed files, cancellation during upload, hash mismatches, disk full, parser version changes, and deletion of a source linked to multiple topics. Check text and anchor accuracy.
