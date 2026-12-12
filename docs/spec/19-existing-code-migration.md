# 19 — Prototype comparison and schema migration

This historical comparison covers prototype v1 and data schema v2. The ADR-0006 update retains spec version 0.1, transport `/api/v1`, and schema version 2. [Provider decision](../adr/0006-model-providers.md).

## Recorded differences

| Prototype | Target contract | Impact |
|---|---|---|
| version:1 in extraction and graph | schemaVersion:2 with independent spec, API, and content revisions | Use a version-specific migrator |
| Model concept.id is an ASCII slug | Temporary localId and app-assigned canonical UUID | Remap endpoints and memberships |
| normalizeKey strips marks and punctuation and takes the first match | Separate discovery from identity and keep meaningful symbols | Prevent C/C++/C# false merges |
| splitNewAndExisting compares only preexisting entries | Planner resolves intra-batch and canonical candidates | Preserve mappings and check self-loops |
| Evidence strings and sourceRef with sourceId, page, and quote | Revision- and chunk-anchored code-point ranges with review | Keep v1 quotes with uncertain revisions pending |
| v1 limits extraction summary and evidence to 300 characters | v2 proposed 600 code points for summary and quote with total budget guards | Version the change and measure at G-02 |
| One concept summary and language | Localized contents, preferred content, and provenance | Preserve existing summary and notes |
| One relation origin and sourceRefs | Claims by source, origin, and review with bilingual labels | Track inferred and stated claims separately |
| Diagram scope enum and x/y nodes | Scope IDs, frozen scene geometry and edges, versions and dependencies | An underspecified v1 scope may require user resolution |
| graphVersion without a matching graph revision | graphRevision, entity revisions, and schemaVersion | Initialize revisions with audit |
| At most two parse retries | Two repairs plus total budget, timeout, cancel, and error classes | Handle transport failures separately |
| extractJson removes all fences | Parse the whole JSON and strip only an identified wrapper | Preserve backticks in quotes |
| i18n only localizes enum labels | UI, source, output, and display languages with fallback | UI language changes leave graph content intact |

## Import process for v1

1. Keep the immutable original, hash it, and create a staged copy and manifest. Back up before migration.
2. Check duplicate IDs and v1 references. When a duplicate is ambiguous, create a migration issue for user resolution.
3. Assign UUIDs and build a notebook-scoped v1-to-v2 map. Remap source, concept, topic, and relation references. Record old IDs in the audit.
4. Rebuild revisions and chunks from real sources where possible. Quote-only references with unknown revisions stay pending or unresolved. Require real offsets and review for acceptance.
5. Move summary and language into ConceptContent. Use user or extracted origin only where the old data establishes it. Preserve user notes verbatim and report unknown flags.
6. Convert relation claims and check endpoints, evidence, direction, and type. Leave uncertain claims pending and detect self-loops after identity resolution.
7. Preserve coordinates when the mapping is known. Missing source IDs or edge selection produces `legacy_unresolved` and requires scope selection before creating a v2 version. A topic ID alone does not prove the full selected scope.
8. Validate schema, domain, and visual preview. Report converted, pending, and blocked counts. Apply to a new workspace after confirmation.

## Loss policy and compatibility

Record loss and warnings by field path and stop on unsupported versions. Preserve the v1 artifact when diagram edges or scope are undefined. Offer a previewed rebuild. Full round-trip fidelity requires adequate v1 evidence and scope.

TypeScript tests use AJV Draft 2020-12 for contract validation. Python uses jsonschema for API request and response checks. Zod v3 belongs to the historical prototype.

JSON Schema counts Unicode code points. JavaScript length and range checks use an equivalent such as `Array.from(text).length`. Use emoji and combining marks in parity fixtures as well as ordinary Vietnamese and English text.

## Model settings migration

Ollama `/settings/runtime*` and the old DTO are historical references. Analysis v1/v2 routes were also historical. Current Python model settings use `/settings/model`. `model_connection` and `model_usage` keep persisted settings and metering. Python verifies v2 DDL on workspace startup and ZIP restore. Baseline `runtime_settings` retains the historical profile.

Restore keeps a sanitized compatible profile and asks the user to configure credentials and consent again. Historical native ZIPs can be read when they match a supported schema. [Deployment and recovery](13-deployment-operations.md).

## Links to historical review findings

F01/F06 map to WP-06 and T-09/T-30, F02 to WP-02/WP-06 and T-36, F03 to WP-05 and T-07/T-31, F04 to WP-09/WP-11 and T-13/T-16, F05 to WP-08 and T-18, F07 to WP-03/WP-04/WP-15, F08 to WP-04/WP-12, and F09 to WP-10. This historical review records target changes and their verification references.
