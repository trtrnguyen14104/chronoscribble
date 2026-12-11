# 18 — Assumptions, risks, and decision gates

This register tracks proposals, unknowns, and open risks. The product owner owns product decisions. Assign a technical owner when implementation begins.

| ID | Type | Item | Impact | Resolution |
|---|---|---|---|---|
| A-01 | Proposal | Local web UI and loopback service for P1 | Installer, launcher, and file access | G-01 packaging spike |
| A-02 | Proposal | SQLite and file store in a single-owner workspace | Design writer limits and backup carefully | G-01/G-05 |
| A-03 | Proposal | Qwen3.5 through the Ollama preset, including qwen3.5:9b | Hardware inventory is unknown and some configurations may be too small | G-02 measurements for 9b, 4b, and supported profiles |
| A-04 | Proposal | React Flow first, Excalidraw in P2 | Smaller MVP scope and delayed freeform canvas | G-03 prototype and user feedback |
| U-01 | Unknown | Minimum RAM, GPU, and OS | Latency and default model size remain open | Collect hardware profiles before release |
| U-02 | Unknown | Distribution licenses for dependencies, assets, and models | The repo uses MIT. Packaged notices require separate verification | G-06 before distribution |
| U-03 | Unknown | Cloud pricing, quotas, processor, region, and retention | Commercial policy remains open | G-06 before the paid service. Local prototype can proceed |
| U-04 | Unknown | RPO, RTO, and backup cadence | Recovery time and data-loss commitments remain open | G-05 rehearsal and owner decision |
| R-01 | Risk | Valid JSON with wrong meaning, direction, or aliases | Incorrect knowledge and later quizzes | Review evidence, merge gates, and a gold suite |
| R-02 | Risk | Incompatible model, runtime, or schema version | Failed extraction or wasted repairs | Probe capabilities and pin digest and version |
| R-03 | Risk | Old snapshots retain purged content | Deletion expectations fail | Redact dependencies and purge caches |
| R-04 | Risk | Font or renderer changes overflow Vietnamese text | Poor readability and incorrect exports | Bundle font metrics and run visual QA |
| R-05 | Risk | Model or context too large for the device | OOM, freezes, or slow inference | Chunk budget, proposed concurrency of one, and measurements |
| R-06 | Risk | Another origin reaches the loopback API | Unauthorized local reads or writes | Host, Origin, CSRF, session, and managed paths |
| R-07 | Risk | Incorrect merge cannot be undone after later changes | Lost identity and context | Change sets and conflict-aware undo or split |
| R-08 | Risk | Open-source package promises enforceable local billing quotas | Conflict between user experience and commercial model | Separate core and service |
| R-09 | Risk | Remote provider or Jev receives document context | Data egress and API charges | Clear disclosure, scoped consent, and T-43–T-46 |

## Decision gates

| Gate | Evidence required | Closure criteria | Scope |
|---|---|---|---|
| G-01 Packaging and storage | Local startup, supported browser and OS, pinned SQLite driver and dependencies, model setup | Launch and back up on the reference profile with correct routes and sessions | Publish verified OS and GPU configurations |
| G-02 Model compatibility and quality | Provider, model ID, runtime version, local digest and quantization when available, probes, Vietnamese and English gold set, RAM and latency | Select a measured profile and identify limits and unresolved targets | Measure project extraction quality separately from vendor benchmarks |
| G-03 Scene and export | Templates, fonts, canvas, SVG, and PNG baselines | The same snapshot preserves text, direction, and provenance, with pins, staleness, and diffs | Fidelity depends on an approved baseline |
| G-04 Knowledge correctness | Anchors, false merge tests, remap and atomic commit, and undo | Resolve known critical corruption and false merge issues and show support review | Covers grounding in the recorded source |
| G-05 Release resilience and privacy | Kill, cancel, restore, purge, and security suites, plus runbooks | Execute recovery and deletion and define RPO/RTO and support policy | Release evidence for the tested scope |
| G-06 License and commerce | License inventory, module boundary, and paid pricing, quota, region, and consent policies where applicable | Owner approval before the corresponding distribution or billing | Core development can proceed while pricing is open |
| G-07 Integrations | Grants, token revocation, extension permissions, and MCP schemas and API | Verify scope, explicit browsing actions, and notebook boundaries | External messages and publication require user intent |

## Readiness

The specification remains provisional. Historical Qwen3.5 measurements apply to the tested configuration and leave G-02 open. Close gates with specific evidence. Update ADRs, contracts, and tests together when changing a baseline. [Traceability](17-traceability.md).

## Definition of done

- Every requirement ID has an existing module, work package, and test.
- References, internal links, operation IDs, and fixtures pass documentation checks.
- P1 keeps quizzes and billing inactive and renders diagrams in code.
- Each unknown has an impact and due gate. Unmeasured numeric targets are labeled proposals.
- Collect executed evidence for the relevant phase, local network behavior, backup and restore, provenance, merges, and exports.
- Release when high-impact risks are mitigated or have an owner and a bounded accepted exception.
