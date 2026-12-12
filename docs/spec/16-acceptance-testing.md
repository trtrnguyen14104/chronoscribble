# 16 — Acceptance and testing

Evidence falls into three groups. A covers documentation and contracts, B covers implemented software, and C covers real-hardware model and visual review. Run `python tools/check-specs.py` for group A. Software and model verification have separate evidence.

## Stable test IDs

| ID | Input or trigger | Required result | Evidence |
|---|---|---|---|
| T-01 | Start offline without a model connection | Open notebook and reader. Analyze reports missing runtime. No cloud account required | E2E and network capture |
| T-02 | Same concept name in two notebooks | CRUD stays in the selected notebook and prevents implicit cross-notebook links or merges | Domain and API tests |
| T-03 | Batch of valid, invalid, empty, and duplicate files | Per-file status and retries, with filenames unable to overwrite sources. Empty files return a clear error before staging | Upload integration |
| T-04 | Text PDF, scan, password-protected PDF, malformed file, and a table continued across pages | Correct ready, needs_ocr, or failed state. The exact SOAP/REST/GraphQL/RPC PDF preserves all six numbered sections, four comparison columns, six criteria and PDF locators. Continued and NFD PDF fixtures preserve values and offsets | Parser fixtures and Chromium PDF reader test |
| T-05 | Unicode, CRLF, source updates, and nested document headings | Immutable revisions with matching hashes, offsets, and locators. The reader keeps heading levels, skips code fences, and opens reviewed concept quotations at their recorded revision and range | Provenance assertions and Chromium reader test |
| T-06 | vi/en, no concepts, overlong definition, invalid or duplicate local ID, invalid relation references, truncation, or timeout | Recoverable IDs and previews preserve valid contributions. Incompatible results get one targeted supplement. Explicit source drafts are available before inference and survive timeout. Backend coverage reports missing units and the retry sends only incomplete chunks | Adapter tests and real model run |
| T-07 | Fabricated, repeated, or negated quotation. Source planning and draft outline recovery | Unique anchored matching, planned create or attach, separate homonyms and ambiguous relation diagnostics, canonical section nodes, cross-chunk named parents and relations, classifier excerpt consent, and preserved evidence on degraded replacement | Publication and citation E2E. Measure boundary precision and recall, parent accuracy, exact anchors, and live model calls separately |
| T-08 | MQTT → Pub/Sub → new source → return | Stable concept ID, new source references, and exact return context | Walking skeleton |
| T-09 | Merge, double submit, and undo conflict | Correct mapping, edges, and evidence, with atomicity and conflict resolution | Domain transaction tests |
| T-10 | Child topic, multiple memberships, and deletion | Acyclic topics and preservation of sources during grouping and deletion | Domain and API |
| T-11 | Automation flags on and off | Upload, analysis, grouping, and diagram creation retain separate consent | E2E |
| T-12 | Read, upload, or organize only | Diagram generation requires an explicit request | Job log assertion |
| T-13 | Four scopes and sources missing analysis | Correct projection, clear coverage, and scoped sources | Projection fixture |
| T-14 | Mouse, keyboard, and outline actions on nodes and edges | Open correct concepts and evidence. Expand uses existing data | Interaction tests |
| T-15 | Pin, move, label edit, and auto-layout | Preserve pins and canonical concepts while editing scenes | Scene snapshot |
| T-16 | Source, topic, graph updates, or two-tab save | Dependency-based staleness, diff before update, and stale-write rejection | Concurrency E2E |
| T-17 | Vietnamese and English SVG/PNG from saved scenes | Code-rendered text, geometry, bounds, and fonts with local assets | Visual QA and network checks |
| T-18 | New workspace, English/Vietnamese UI, Vietnamese output from an English source | Initial English UI, saved language across reload, no inference on toggle, and correct metadata, fallback, and labels | Contract and E2E |
| T-19 | Search for ‘đăng ký’, its accent-free form, C++, and an accepted alias | Discover matches and leave identity intact. Search reflects imports, deletion, and restore in the selected notebook | Index and corpus checks |
| T-20 | Backup and staged restore | Valid manifest, hashes, and foreign keys. Keep IDs, text, and scenes | Restore rehearsal |
| T-21 | Cancel, kill, resume, and sleep | Correct terminal states, no post-cancel commit, and valid checkpoints | Fault injection |
| T-22 | Soft delete, restore, and purge linked source | No orphans, with caches and snapshots redacted and out-of-scope data preserved | Privacy and deletion tests |
| T-23 | Local profile with missing model or changed capabilities or endpoint | Correct error and schema state. Re-probe after configuration changes | Adapter settings tests |
| T-24 | P3 agent and extension grants | Scoped reads, revocation, and correct actor provenance | P3 integration suite |
| T-25 | P2 quiz with accepted, pending, and inferred data | Correct eligibility, no answer disclosure, immutable attempt, and sourced explanation | P2 quiz suite |
| T-26 | P3 reserve, execute, retry, or fail | Charge once, release or refund correctly, and keep the core offline | Billing contract tests |
| T-27 | Save and reopen a user note | Preserve user text through model runs and sanitize rendering | Reader and note E2E |
| T-28 | User creates or edits a name, content, or relation | origin=user with provenance | API and domain |
| T-29 | Model timeout or crash during commit | Keep saved edits and previous contributions during failed replacement. Bound transport retries separately and report incomplete chunks | Fault injection |
| T-30 | C/C++/C#/.NET/NET and homonyms | Keep distinct concepts and tolerate reordered candidates | Identity gold suite |
| T-31 | Quote and source revision mismatch | Reject active support tied to the wrong revision | Provenance suite |
| T-32 | Local E2E with outbound blocked | Keep content local across extraction and rendering with no cloud fallback | Network assertion |
| T-33 | Backup under active WAL and restore on another machine | Consistent database and blobs. App opens independently of model weights | Restore rehearsal |
| T-34 | Keyboard, screen reader, and reduced motion | Main flows have a canvas alternative, accessible focus and names, and clear errors | Accessibility review |
| T-35 | Hardware profiles and content scales | Record RAM, latency, load, timeouts, graph size, export, and real limits | Benchmark report |
| T-36 | Import v1, v2, and unknown formats | Reviewed migrators for supported inputs, safe rejection and field preservation for unknown inputs | Migration fixtures |
| T-37 | Cross-origin request, DNS rebinding, or expired session | Prevent private reads and mutations outside the valid session and Origin | Local security tests |
| T-38 | Filename, path, symlink, or ZIP-slip input | Confine operations to managed roots and protect the active workspace during staging | Filesystem boundary tests |
| T-39 | Document asks the model to ignore schema or use a tool | Treat output as data and permit only contract-defined actions | Injection fixture and runtime |
| T-40 | HTML, script, SVG label, or Markdown payload | Safe text rendering and script-free exports | UI and export security |
| T-41 | Backup, log, error, or runtime configuration | Omit secrets, sessions, and private absolute paths according to policy | Artifact inspection |
| T-42 | Oversized content, decompression bomb, or parser hang | Bounded resource use, responsive core, and recoverable errors | Resource stress |
| T-43 | Save and read model and Jev keys under a Windows account | DPAPI CurrentUser. Settings return key status and errors omit secrets | `tests/python/test_local_backend.py` covers DPAPI round trip |
| T-44 | Backup and restore a native or compatible connection with keys | Keys absent in plaintext and protected form. Compatible target is sanitized, consent off, and reconfiguration required | `tests/python/test_local_backend.py` covers key and consent omission |
| T-45 | Change provider, model, Base URL, preset, HTTP consent, Jev, or keys. Verify and enable analysis with automatic imports selected or cleared | Saving the connection keeps analysis off. Successful **Test and enable analysis** activates it and applies the import setting. A failed probe leaves analysis off. Old jobs stop using the old revision and the reader links to analysis settings when access is pending | `tests/python/test_local_backend.py`, `tests/python/test_analysis.py`, and `tests/ui/application.spec.ts` |
| T-46 | Discover or enter a model ID. Refresh the OpenRouter catalog after 24 hours and simulate an outage. Probe native and compatible models through network, auth, quota, missing model, timeout, or 503/529 errors | The editable picker filters suggestions. Local and official OpenRouter lists load without a key. OpenRouter suggests free text chat models and retains the last downloaded list across restarts and outages. Other presets keep their short cache and bundled fallback. Probes return the correct error codes and schema state | `tests/ui/application.spec.ts` and `tests/python/test_local_backend.py` |
| T-47 | Run topic classification with Jev enabled, including an unavailable classifier and a notebook without topics | Jev suggests an existing topic before extraction. Classifier failure falls back to the primary model and records fallback. A notebook without topics proceeds directly to extraction. Evidence validation still applies | `tests/python/test_analysis.py` |
| T-48 | Primary model and Jev responses with or without token usage | Count reported usage separately by model and applicable endpoint, increment unreported when counts are missing or invalid, and include probes | New-request usage recording required |

Referenced files cover the stated evidence. The wider provider and Windows account matrices require separate acceptance.

## Model evaluation

Human readers label gold concepts, relations, evidence, and negation. Record provider, model ID, local or remote endpoint, runtime version, output budget, prompt and schema hashes, and cold or warm status. For local Qwen3.5, include digest, quantization, context, OS, RAM, and GPU. Repeat the same Vietnamese, English, and mixed suite per configuration to measure variance.

Structural first-pass rate is valid shape and local structure divided by initial calls. Grounding precision is human-confirmed stated support divided by reviewed stated claims. False merge rate is inequivalent pairs incorrectly merged divided by automatic merge decisions. Coverage compares against gold concepts. Set statistical thresholds after benchmarking. Known critical data corruption, fabricated evidence commits, and provider switches outside the user's selection block acceptance.

## Visual QA

Create Vietnamese and English baselines for concept_map, process, and comparison. Cover long labels, diacritics, meaningful cycles, dense groups, pins, repeated concepts, and missing translations. Capture canvas and exports from the same saved version. Check fonts, clipping, arrows, sources, and reading order. Set pixel-diff thresholds after baseline approval. Incorrect arrow direction and missing accents are functional failures. [Reference viewports](02-user-journeys-ux.md#responsive-layout-accessibility-and-language).

## Machine-readable contract validation

The local checker parses JSON, resolves references, checks operation IDs, path parameters, request and response schemas, positive and negative fixture shapes, fixture invariants, internal Markdown links, requirement-to-WP-to-test mappings, acyclic dependencies, and document completeness. It runs SQLite DDL in memory and tests foreign keys, anchors, self-loops, and cross-notebook rejection.

`tools/check-specs.py` also runs offline Draft 2020-12 and OpenAPI 3.1 validation, fixture inventory and suffix checks, SQLite FK checks, the SHA-256 documentation inventory, and sensitive-data scanning. Application tests, security verification, and model runs are separate.

## Release acceptance

P1 requires applicable T-01–T-23 and T-27–T-48 for advertised capabilities. T-24, T-25, and T-26 belong to later phases and their UI/API capability is off in P1. Record reason, impact, and owner for skipped tests. G-01–G-05 require evidence. G-06 and G-07 apply to commercial distribution and connectors.
