# 02 — User journeys and interface architecture

Status: Provisional. The routes, tokens, and breakpoints below are prototype proposals. Product screens and Figma designs are pending approval. The ByteByteGo image informs readability and hierarchy.

## Routes and surfaces

The UI uses hash routes. The one-time bootstrap token stays in the fragment and reloading works with the same server route. The API lives under `/api/v1`.

| Surface | Route or trigger | Components | Required states |
|---|---|---|---|
| S-01 Setup | #/setup | WorkspacePicker, RuntimeProbe, ModelPicker | no workspace, missing model, runtime offline, probe passed, probe failed |
| S-02 Library | #/notebooks | NotebookList, NewNotebookDialog | empty, populated, creating, I/O error |
| S-03 Notebook | #/n/:notebookId | TopicTree, SourceList, JobTray | empty, unfiled, filtered, data error |
| S-04 Source reader | #/n/:notebookId/s/:sourceId | RevisionSelector, TextReader, SelectionToolbar | loading, ready, needs_ocr, parse_failed, deleted |
| S-05 Topic | #/n/:notebookId/t/:topicId | TopicHeader, SourcesTab, ConceptsTab, DiagramsTab | empty, grouped, suggestions pending review |
| S-06 Concept | #/n/:notebookId/c/:conceptId | ConceptPanel, SourcesPanel, RelatedConcepts | mentioned_only, explained, missing translation, merged redirect |
| S-07 Extraction review | #/n/:notebookId/review/:jobId | ChunkReview, EvidenceReview, MergeCandidates | running, draft, unresolved, committable, committed, conflict |
| S-08 Diagram | #/n/:notebookId/d/:diagramId | Canvas, Outline, Inspector, UpdatePreview | new, draft, saved, dirty, stale, missing dependencies |
| S-09 Settings | #/settings | RuntimeSettings, LanguageSettings, BackupPanel | valid, unreachable, unsaved, backup in progress |
| S-10 Upload overlay | Drop files or choose Add documents | FileQueue, FileStatusRow | accepted, duplicate, rejected, canceled, partial batch failure |
| S-11 Merge dialog | Ambiguous candidate | CandidateList, EvidenceDiff | no candidate, one candidate, ambiguous, rejected |
| S-12 Delete dialog | Delete a source or notebook | DependencySummary, Confirmation | checking, ready, blocked by active job, deleting, failed |
| S-13 Export dialog | Export diagram | FormatSelector, BoundsPreview | preparing fonts, ready, rendering, success, failed |
| S-14 Quiz | P2, #/n/:notebookId/quiz/:quizId | Question, Progress, Review | unavailable in P1, with no control for an unimplemented endpoint |

## Journey J-01 — Start locally

The user selects a data directory through the local launcher. The app opens a loopback URL with a one-time bootstrap token, and the UI removes the token fragment from browser history after exchanging it. The user can use the local core, or save a native or OpenAI-compatible API connection and test it with sample data. Setup requires a successful probe for AI features. Reading and notes work with a missing model or an unreachable endpoint.

Settings accepts suggested or manually entered model IDs and optional Jev configuration. The interface shows key status and grants analysis permission separately. When the user enables analysis, it identifies the recipient and potential charges. [ADR-0006](../adr/0006-model-providers.md).

## Journey J-02 — Import and organize documents

1. Drop multiple files on a notebook or topic. The browser sends file bytes and the API accepts those bytes through managed uploads.
2. Report each file independently. A rejection leaves the rest of the batch running. Matching filenames never overwrite sources automatically.
3. If content hashes match within a notebook, offer reuse and a new revision. Default to reuse to avoid another copy.
4. Make parsed text available to read. Analyze is a separate action unless automatic analysis for the saved connection has been explicitly enabled.
5. Create source membership for the drop target. Show grouping suggestions when automatic application is off.
6. Offer diagram creation after the source or graph is ready. Import itself finishes without generating a diagram.

Canceling before finalization removes temporary bytes. Canceling parsing retains the original and prevents an incomplete revision from becoming active. Retry applies to the selected file or job.

The reader uses normalized text and locators. Open the reader from a completed upload. If a verified connection is awaiting document access, the reader links to the permission confirmation and back to the same document. **Download original** calls the content endpoint for the exact revision. If a portable import lacks the original bytes, the UI explains why the download is unavailable and avoids resolving other files by filename.

Pasted clipboard HTML can supply Markdown headings, lists, code, and tables. The reader opens structured text in Markdown view and offers **Citation text** for selecting an exact source range. A citation link opens the saved range directly.

## Journey J-03 — MQTT → Publish/Subscribe

In the reader, select **Publish/Subscribe**, open the selection toolbar with a mouse or keyboard, and choose **Explore concept**. Look up an existing linked occurrence first, then search names and aliases in the same notebook. The user decides ambiguous matches. When there is no concept, create a user draft with a **No source explanation yet** label and an anchor to the selection.

The concept panel keeps a `returnContext` with source ID, revision ID, chunk ID, selection range, and scroll position. This is UI state. Dropping a new source onto the panel links it as suggested reading for the concept. Extraction review determines whether it supplies an explanation.

After commit, the concept ID stays stable. The new content has provenance and only accepted source explanations qualify it as `explained`. **Return to MQTT** opens the exact revision and range. If the source has been deleted, the UI reports its absence and offers a route back to the topic.

## Journey J-04 — Extraction and review

This section describes the target review flow. The runtime specification records the Python workflow available in the current build. [Runtime workflow](../runtime-v0.2.md#local-workflow).

The notebook graph connects its root to the main branches. Opening a concept emphasizes the selected node and its immediate descendants. Its second descendant level fades and blurs lightly. Deeper descendants are hidden in this view. **Go to parent branch** opens the immediate parent, and **Show all nodes** expands the notebook view. Documents remain accessible through the document list and citations.

**Notebook overview** shows child topics under their parents. Notes and source documents have separate groups. At the notebook root, **Notes** contains notes without a topic and **Unfiled documents** contains documents without a topic. A note with children in the same group appears as a folder. Opening it shows the parent note content first, followed by its child notes.

The user chooses `outputLang` and whether to permit inferred relationships. Jobs show completed chunks and failures, or indeterminate progress until the total is known. Review shows source text, highlighted quotations, relation type and direction, merge candidates, and language labels. The quotation-match status records text matching. Semantic acceptance is a separate user action.

Opening a document on the knowledge graph shows its Markdown reading view beside the graph, preserving headings and detected tables. The review orders supported items by their first source anchor and identifies missing or partial passages by their original chunk order.

Commit requires resolution of ambiguous candidates and valid quotation matches for stated claims. The user chooses pending or accepted status for each claim. Pending items carry a review label and remain ineligible for quizzes. Preserve edited user notes when applying extraction. If the graph changes before commit, request a refreshed merge plan and leave candidate selection to the user.

## Journey J-05 — Create and study with a diagram

The user chooses scope, goal, template, and display language. The preview lists sources and revisions and identifies unprocessed material. When extraction is missing, offer **Analyze these sources** and **Use existing results only** as explicit alternatives.

Selecting a node opens its concept and sources. Selecting an edge opens the source claim or shows the inferred label. Expand reveals existing graph content. **Analyze more** requires a separate action. Collapse changes the view. The outline covers the same scope as the canvas and supports keyboard and screen reader use.

Moving items or editing display labels updates a scene draft. Saving creates a new `DiagramVersion`. Display labels and canonical concept names are edited independently. **Edit source knowledge** goes through its own input and provenance flow. Auto-layout preserves pinned nodes and reports overlaps it cannot resolve.

## Journey J-06 — Graph changes and stale diagrams

Saved diagram labels and edges stay frozen. A change to a related source or topic displays a stale badge and the changed dependencies. The user opens a diff and decides whether to apply it or keep the old version. Old versions remain available while their sources are retained. A privacy deletion marks affected snapshots as redacted and hides the deleted content.

When two tabs edit the same diagram, the later save returns `409/STALE_VERSION` and preserves the draft for comparison with the latest version. Knowledge and scene writes use revision checks.

## Interface state ownership

| Owner | State | Rules |
|---|---|---|
| URL router | Open notebook, topic, source, concept, or diagram | Query parameters exclude quotations and sensitive content |
| Local view | Focus, scroll, panel size, selection, viewport draft | View changes leave graph revision unchanged |
| Server | Canonical sources, evidence, graph, topics, and jobs | Mutations require validation and revisions |
| Diagram editor | Draft scene and unsaved undo stack | Canvas undo affects only scene edits |
| Preferences | Interface language, local model, automation | New workspaces use English. Automation flags are independent and default to off |

Primitives include Button, Input, Dialog, Menu, Badge, Tabs, List, Toast, and Progress. Shared components include SourceRow, EvidenceCard, JobRow, EmptyState, and ConflictNotice. Feature components include ConceptInspector, ExtractionReview, TopicSuggestionReview, and DiagramCanvas. Adapters turn local API DTOs into view models used by the canvas and the rest of the UI.

## Responsive layout, accessibility, and language

Proposed QA viewports are 1440×900, 1280×720, 768×1024, and 390×844. Supported breakpoints and browsers are confirmed at G-01. On small screens, use a drawer for the inspector and a single main panel. Keep toolbar controls clear of selected nodes. P1 prioritizes desktop and supports basic mobile reading.

Every canvas action needs an outline or inspector equivalent. Tab order follows the reading order. Dialogs contain focus and return it to the trigger on close. Escape clears a selection or closes an overlay before canceling a job. Icon buttons have accessible names. Form errors attach to fields. Badges distinguish inferred, pending, and stale states with text as well as color. Document shortcuts in the app and support normal text editing. Reduced-motion settings disable automatic camera transitions.

Bundle Be Vietnam Pro locally and use consistent font metrics in the reader, scene, and exports. Proposed semantic tokens include `text.primary`, `surface.canvas`, `relation.stated`, `relation.inferred`, and `evidence.pending`. Confirm palette and exact dimensions through prototype review. The local profile avoids CDN font requests.

## Design acceptance

S-01–S-13 cover relevant loading, empty, error, and success states and preserve expected cancel and focus behavior. Capture separate Vietnamese and English baselines and verify the same scene in canvas, SVG, and PNG. Fidelity claims require an approved prototype and repeatable comparisons.
