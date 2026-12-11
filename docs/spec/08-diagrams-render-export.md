# 08 — Diagrams, layout, interaction, and export

CON-03/05 require explicit diagram creation and code-rendered text, shapes, and connectors. The graph stores knowledge and scenes store presentation. React Flow is the P1 reference editor. The application owns the canonical knowledge format.

## Structured scope

`scope` is a discriminated union by `kind`.

| Kind | Required fields | Rule |
|---|---|---|
| source | sourceId | Use this source and resolve its active revision at generation start |
| sources | sourceIds, at least two | Unique sources from one notebook. Show the list before generation |
| topic | topicId, includeDescendants | Use membership at inputGraphRevision and explicitly choose whether to include descendants |
| selection | conceptIds, relationIds | Require at least one concept and include both endpoints of each selected relation |

Source, sources, and topic scopes use claims and explicitly selected user content from the applicable projection. Selection uses chosen concept and relation IDs and their existing claims. Show dependent sources before generation. P1 selection has no source filter. To restrict by document, choose source or sources scope.

Missing extraction appears in preview coverage. The user can analyze first or omit the affected source for this run. Record actual `resolvedSourceRevisionIds` in the version. Show omissions even when the user accepts a subset.

## Scene contract

A scene has schemaVersion 2, template, displayLang, nodes, edges, and viewport. Concept, group, and note nodes have presentation IDs, absolute coordinates, width and height, pinned state, styleToken, frozen text, and optional groupId. Concept nodes reference the conceptId and evidenceIds used. Notes and groups leave canonical concepts and topic hierarchy unchanged.

Each edge has an ID. Relation edges carry a relationId, presentation node endpoints, and frozen label. Annotation edges are presentation-only. Code or the user supplies waypoints. Relation type and direction determine arrowheads. An alternative can use a two-sided style or a symmetric label without arrowheads.

Freeze `contentStatusSnapshot` and `reviewStatusSnapshot` on concepts. Freeze `typeSnapshot`, `originSnapshot`, and `reviewStatusSnapshot` on relations. Render badges and arrows from these snapshots. Mixed review states produce a pending badge until the projection contains only accepted claims. Use `originSnapshot=mixed` where appropriate.

Saved text comes from the version. One concept can appear in several subdiagrams, and its presentation nodes open the same canonical concept.

## P1 templates

| Template | Purpose | Rules | Limits |
|---|---|---|---|
| concept_map | Overview of relationships | Group by topic or user group. Emphasize primary edges and expand by depth | Collapse or filter dense graphs |
| process | Mechanism or flow | Order only when supported by source, relations, or user confirmation. Lanes use sourced roles | `uses` alone gives no temporal order |
| comparison | Compare concepts | Use matching attributes in each column and mark missing data **Unavailable in source** | Source evidence is required to fill cells |

The ByteByteGo reference informs a light background, typographic hierarchy, a limited palette, and explanatory subdiagrams. A central wheel is optional. Pie or wedge proportions require data. Default exports exclude the reference's logos and content.

The optional `goal` is metadata and a frozen `goalSnapshot`, with only the three defined template behaviors in P1. If a requested transformation falls outside the templates, explain the limit and let the user choose an available template.

## Layout algorithm

Start with a projection fixed to graphRevision. Code groups nodes, measures text with loaded fonts, sizes nodes, and routes edges. ELK or an equivalent layout engine remains subject to a spike. Stable seeds and ID order aid repeatability within renderer and font versions.

Resolve content language and fallback, measure text, build bounds, place groups, preserve pinned nodes, route edges, place labels, then check overlap and clipping. If the view exceeds its node budget, offer collapse. Test pixel width in addition to label word counts. The budget limits the view, and larger graphs stay queryable by scope. [Defaults](../../packages/contracts/defaults.json).

## Interaction and editing

Selecting a node opens its concept, and selecting an edge opens its source or claim. Double-click does not open outside sites. Provide equivalent keyboard actions in the outline. Expand and collapse leave graph revision unchanged. Save creates a version, including the viewport snapshot when saved.

Scene labels and summaries are presentation edits. **Edit knowledge** creates an evidence-aware canonical mutation and marks affected scenes stale. Auto-layout preserves pins and lists unresolved conflicts. Editor undo and redo apply to drafts. Knowledge merge undo is separate.

## Revisions and staleness

Metadata holds logical scope. A DiagramVersion includes scopeSnapshot, inputGraphRevision, resolved source revisions, dependencyFingerprint, and scene. Dependencies include concept and relation revisions, topic membership revision for topic scope, source revisions and evidence used, and template and font versions.

Unrelated graph changes can leave a version current. Topic membership or scoped source changes invalidate the relevant dependencies even when the new source has no concepts yet. An update job produces a draft, and promotion follows a diff review. Earlier versions remain readable while their data is retained. Privacy purge redacts affected versions and requires safe regeneration of exports.

Historical labels survive a removed relation or merged concept. Open a valid concept redirect or an archived read-only explanation from the stored label and evidence, with a historical version badge. Privacy purge also redacts archived views.

## SVG and PNG export

Export uses only the selected DiagramVersion and its frozen asset and font versions. The renderer runs locally from that data. Canvas and export share a projection and maintain matching geometry and text wrapping across adapters.

Static SVG has correct viewBox and bounds, Unicode text, clean shapes and paths, licensed bundled or embedded fonts, and inline icons. It excludes scripts, external font URLs, and local paths. PNG rasterizes the checked render model using the chosen background, scale, and padding. Scene and graph JSON preserve editable data and links.

Load fonts before measuring and rasterizing. Test the Vietnamese string ‘Xuất bản/Đăng ký — dữ liệu, kết nối, truyền nhận’ in NFC and NFD, including accents, line breaks, and clipping. Converting glyphs to paths is an optional fallback that loses searchable and selectable text.

Export jobs are keyed by scene and options hash. Retrying an unchanged input returns the same artifact. Cache expiry does not delete the diagram version. Downloads stream through an authenticated endpoint. Invalidate dependent cached exports before exporting after a purge.

## Excalidraw in P2

Add a scene-to-Excalidraw adapter mapping element IDs to concepts and relations. Freeform text and decorative shapes are presentation-only. A round trip must preserve groups, arrow bindings, Unicode, and semantic links. If those guarantees fail, document a one-way export. Establish ownership before allowing two editors to change the same scene.

## Acceptance

T-12–T-17 cover zero inference during export, move, and expand, correct scopes, alternative direction, repeated presentation nodes per concept, frozen labels, correct staleness, pins, two-tab conflicts, self-contained SVG, correct Vietnamese rendering, PNG bounds, and purge redaction. G-03 requires approved Vietnamese and English baselines as well as valid schemas.
