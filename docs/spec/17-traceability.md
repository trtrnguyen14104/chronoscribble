# 17 — Requirements traceability

Coverage describes the scope verified on Python or under explicitly historical evidence. `implemented` means direct verification within the recorded scope, `partial` leaves remaining work, and `specified_not_implemented` preserves a target without verified implementation. Application execution and release gates are evaluated separately. [Requirements](../../packages/contracts/requirements.json) · [Work packages](../../packages/contracts/work-packages.json).

| Requirement | Scope | Phase | WP | Test | Coverage | Repository evidence |
|---|---|---|---|---|---|---|
| FR-01 | Start locally without a cloud account | P1 | WP-01 | T-01 | implemented | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| FR-02 | Manage notebooks and enforce knowledge boundaries | P1 | WP-02 | T-02 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| FR-03 | Import a drag-and-drop batch | P1 | WP-03 | T-03 | partial | `tests/ui/application.spec.ts`, `tests/python/test_local_backend.py` |
| FR-04 | Parse sources and detect when OCR is required | P1 | WP-03 | T-04 | partial | `tests/python/test_local_backend.py` |
| FR-05 | Preserve revision and chunk provenance | P1 | WP-02 | T-05 | partial | `tests/python/test_local_backend.py`, `tests/source-context.test.ts` |
| FR-06 | Compare structured Jev and LLM decisions on shared source units | P1 | WP-04 | T-06 | partial | `tests/python/test_semantic_analysis.py` |
| FR-07 | Publish anchored draft ideas, typed relations and topic review | P1 | WP-05 | T-07 | partial | `tests/python/test_semantic_analysis.py` |
| FR-08 | Explore concepts and return to source context | P1 | WP-06 | T-08 | partial | `tests/ui/application.spec.ts`, `tests/source-context.test.ts` |
| FR-09 | Merge, remap, and undo safely | P1 | WP-06 | T-09 | specified_not_implemented | — |
| FR-10 | Manage topics and memberships manually | P1 | WP-07 | T-10 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| FR-11 | Suggest topics and offer opt-in automatic grouping | P1 | WP-07 | T-11 | specified_not_implemented | — |
| FR-12 | Create diagrams on request | P1 | WP-09 | T-12 | partial | `tests/python/test_local_backend.py` |
| FR-13 | Apply diagram scopes accurately | P1 | WP-09 | T-13 | partial | `tests/python/test_local_backend.py` |
| FR-14 | Support node, edge, and outline interactions | P1 | WP-10 | T-14 | partial | `tests/ui/application.spec.ts` |
| FR-15 | Edit scenes and preserve pinned nodes | P1 | WP-10 | T-15 | partial | `tests/python/test_local_backend.py` |
| FR-16 | Snapshot scenes, detect staleness, and preview updates | P1 | WP-11 | T-16 | partial | `tests/python/test_local_backend.py` |
| FR-17 | Render SVG and PNG in code | P1 | WP-10 | T-17 | partial | `tests/python/test_local_backend.py` |
| FR-18 | Provide an English default and support English and Vietnamese UI and content | P1 | WP-08 | T-18 | partial | `tests/ui/application.spec.ts` |
| FR-19 | Search locally | P1 | WP-08 | T-19 | implemented | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts`, `tests/domain.test.ts` |
| FR-20 | Back up and restore portable archives | P1 | WP-13 | T-20 | partial | `tests/python/test_local_backend.py` |
| FR-21 | Cancel and resume jobs | P1 | WP-12 | T-21 | partial | `tests/python/test_local_backend.py` |
| FR-22 | Delete and purge safely | P1 | WP-13 | T-22 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| FR-23 | Configure and probe a local model profile | P1 | WP-04 | T-23 | partial | `tests/python/test_local_backend.py` |
| FR-24 | Scope agent and extension grants and preserve provenance | P3 | WP-16 | T-24 | specified_not_implemented | — |
| FR-25 | Create quizzes and learning snapshots | P2 | WP-15 | T-25 | specified_not_implemented | — |
| FR-26 | Require paid-service consent, quotas, and idempotency | P3 | WP-16 | T-26 | specified_not_implemented | — |
| FR-27 | Save personal notes and flag the need for more material | P1 | WP-08 | T-27 | implemented | `tests/ui/application.spec.ts` |
| FR-28 | Create and edit concepts and relations as a user | P1 | WP-06 | T-28 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| FR-29 | Select and test a model connection across providers | P1 | WP-04 | T-46 | partial | `tests/python/test_local_backend.py` |
| FR-30 | Use optional Jev classification with primary-model fallback | P1 | WP-04 | T-47 | partial | `tests/python/test_analysis.py` |
| FR-31 | Record separate primary-model and Jev usage by model and applicable endpoint | P1 | WP-04 | T-48 | partial | `tests/python/test_analysis.py`, `tests/ui/application.spec.ts` |
| QA-01 | Preserve data when a model fails | P1 | WP-14 | T-29 | partial | `tests/python/test_local_backend.py` |
| QA-02 | Prevent false merges after normalization | P1 | WP-14 | T-30 | partial | `tests/overlap.test.ts` |
| QA-03 | Anchor evidence to the correct revision | P1 | WP-14 | T-31 | partial | `tests/python/test_local_backend.py`, `tests/source-context.test.ts` |
| QA-04 | Keep document content local in the offline profile | P1 | WP-14 | T-32 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| QA-05 | Preserve data and IDs during restore | P1 | WP-14 | T-33 | partial | `tests/python/test_local_backend.py` |
| QA-06 | Support keyboard access and a canvas alternative | P1 | WP-14 | T-34 | partial | `tests/ui/application.spec.ts` |
| QA-07 | Measure performance and memory by hardware profile | P1 | WP-14 | T-35 | partial | `docs/evidence/node-prototype/qwen-local-hardware.json` |
| QA-08 | Verify schema and API migration compatibility | P1 | WP-14 | T-36 | partial | `tests/python/test_local_backend.py` |
| CON-01 | Let the user select a model connection under ADR-0006 | all | WP-01 | T-06 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| CON-02 | Keep the core local-first | all | WP-01 | T-01 | implemented | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| CON-03 | Render diagrams in code | all | WP-01 | T-17 | implemented | `tests/python/test_local_backend.py` |
| CON-04 | Support English and Vietnamese | all | WP-01 | T-18 | partial | `tests/ui/application.spec.ts` |
| CON-05 | Make diagrams optional | all | WP-01 | T-12 | implemented | `tests/python/test_local_backend.py` |
| CON-06 | Defer quizzes until after the MVP | all | WP-01 | T-25 | implemented | `tests/ui/application.spec.ts` |
| CON-07 | Keep the core open source and services optional | all | WP-01 | T-26 | partial | `docs/THIRD-PARTY.md` |
| SEC-01 | Enforce loopback sessions, Origin, and CSRF | P1 | WP-14 | T-37 | partial | `tests/python/test_local_backend.py` |
| SEC-02 | Keep file and archive operations inside managed paths | P1 | WP-14 | T-38 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| SEC-03 | Treat documents and model output as untrusted | P1 | WP-14 | T-39 | partial | `tests/extraction.test.ts`, `tests/python/test_local_backend.py` |
| SEC-04 | Render text, Markdown, and SVG safely | P1 | WP-14 | T-40 | partial | `tests/python/test_local_backend.py`, `tests/ui/application.spec.ts` |
| SEC-05 | Prevent unintended cloud transfers | P1 | WP-14 | T-32 | partial | `tests/python/test_local_backend.py` |
| SEC-06 | Keep exports and secrets private | P1 | WP-14 | T-41 | partial | `tests/python/test_local_backend.py` |
| SEC-07 | Bound parser and resource use | P1 | WP-14 | T-42 | partial | `tests/python/test_local_backend.py` |
| SEC-08 | Purge derived content | P1 | WP-14 | T-22 | partial | `tests/python/test_local_backend.py`, `tests/python/test_analysis.py` |
| SEC-09 | Protect API keys with DPAPI and omit them from ZIPs | P1 | WP-13 | T-43, T-44 | partial | `tests/python/test_local_backend.py` |
| SEC-10 | Grant data-sharing permission per connection and renew it when the connection changes | P1 | WP-14 | T-45 | partial | `tests/python/test_local_backend.py` |

## Quality scenarios

| ID | Stimulus or environment | Artifact or response | Measure and verification |
|---|---|---|---|
| QA-01 | Runtime failure or crash during a local mutation | Sources and saved edits survive, with atomic transactions | T-29 injects a timeout or mid-commit failure and reopens the workspace |
| QA-02 | Distinct symbols and homonyms across documents | Different meanings retain IDs and candidate order leaves decisions stable | T-30 checks C/C++/C#/.NET/NET, homonyms, and reversed candidates against a gold set |
| QA-03 | Source update, duplicate quote, and Unicode | Quote resolves to the correct revision, chunk, and range. Wrong-revision support is rejected | T-31 compares bytes and offsets, then tests a mismatched revision |
| QA-04 | Offline profile with private text | Reading, extraction, and rendering stay inside the local boundary | T-32 blocks outbound traffic and checks for content transfers |
| QA-05 | Backup under WAL with saved graph and scene | Restore opens with consistent IDs, sources, graph, and scenes | T-33 restores in another environment and checks hashes, IDs, and foreign keys |
| QA-06 | Keyboard, screen reader, and small screen | Main flows expose keyboard actions, names, and a canvas alternative | T-34 checks focus, screen reader, reduced motion, and narrow viewports |
| QA-07 | Increasing document and graph sizes on hardware profiles | Record latency and memory at actual loads and settings | T-35 measures RAM, load time, timeouts, graph size, and export on reference profiles |
| QA-08 | Import v1, v2, unknown formats, and app updates | Migrate supported formats and reject unknown ones while preserving originals | T-36 runs versioned fixtures and compares data before and after |

## Coverage and decisions

CON-01–CON-07 trace to D-03, D-05–D-10, PB-01–PB-08, and ADR-0006. FR-29–FR-31 and SEC-09–SEC-10 trace to ADR-0006. FR-25 is P2, FR-24 and FR-26 are P3, and the remaining FR items are P1. Later-phase test contracts specify target behavior and have separate execution evidence.

Historical findings map to identity (F01/F06), graph integrity (F02), evidence (F03), scenes and revisions (F04), languages (F05), mentioned-only and no-concept output (F07), jobs and runtime (F08), and templates and visual QA (F09). [Historical migration review](19-existing-code-migration.md).

Change the requirements catalog, owner specification, affected API and schema, work package, and acceptance test together. Coverage rows need the evidence stated in the catalog.
