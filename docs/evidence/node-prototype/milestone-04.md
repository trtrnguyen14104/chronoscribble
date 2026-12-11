# Milestone 04 — Group exact occurrences across overlapping chunks

9 November 2026. Scope: FR-09 and WP-06, partial T-09/T-30, and T-05/T-31 overlap rules. G-04 remained open. [Milestone 03](milestone-03.md).

## Behavior

- `exact_overlap_v1` groups records from different chunks only when source revision, absolute Unicode code-point anchors, name, summary, language, status, aliases, and relation context match exactly. Keep accents and punctuation. Distinguish C/C++/C#, .NET/NET, REST/rest, different explanations, directions, labels, origins, and occurrences.
- If a chunk has indistinguishable records, missing quotes, or duplicate or unmatched quotes, the rule avoids arbitrary grouping. Paraphrases remain separate.
- `merge_plan_inputs` stores groups, rule version, and input fingerprint. Baseline schema, OpenAPI, SQL, and bundle stayed intact. Commit uses frozen groups. Changed inputs or unsupported rules return 409 before writes. Legacy plans keep their earlier semantics.
- Each group retains an explicit create, link, or skip choice. Commit maps all raw IDs, deduplicates exact contents and claims, and preserves other sources and meanings. Skipping a group lists omitted dependent relations. Names alone cannot authorize linking.
- The Vietnamese and English UI shows repetition counts and chunk contexts. An invalidated input or rule allows replanning on the same revision and retains valid choices. Grouping, commit, undo, and replanning require no model.
- Audit records the rule version. Receipts, transactions, and undo preserve commit guarantees. Sources and evidence keep their identities and immutable revision/range anchors.

## Executed verification

`npm run check` passed Prettier, 16 Node tests, TypeScript/Vite build, and 3 Chromium tests on Windows x64 and Node 24.11.1. Axe found no violations in selected review and conflict state WCAG A/AA checks. Full screen reader review remained separate.

Three tests used emoji before the overlap and covered code-point offsets, reordered chunks and IDs, distinct meanings, revisions, occurrences, contexts, and ambiguous records within one chunk. Real Store, Knowledge, and SQLite verified no canonical writes during planning, input drift and unsupported rule rejection, restart and commit, four raw IDs mapped to two canonical IDs, two contents and one relation, claim, and evidence, receipt replay, whole-group skip, undo, legacy semantics, and clean FK checks.

E2E used real HTTP, worker, and SQLite and simulated Ollama. Two chunks yielded four raw concepts and two review choices. The flow linked MQTT, created Broker, rejected an unsupported rule, created a new plan without reusing the old receipt, reloaded, switched languages, opened context on mobile, committed, undid, recommitted, and reviewed evidence, content, and claim separately. It made two extraction calls and stayed on the app origin.

Screenshots: desktop review (`overlap-review-vi.png`) and mobile review with context (`overlap-review-vi-mobile.png`).

## Open work

- Paraphrase grouping and incoming-to-incoming links remained open. Automatic canonical links still needed gold and model-quality evidence.
- Canonical merge, previewed split, cross-session history, and complete return context remained open under WP-06/G-04.
- Large notebooks were unbenchmarked. Duplicate quotes within one chunk required repair or rejection, pending an occurrence picker.
- Ollama did not respond at `127.0.0.1:11434/api/tags`. Real Qwen, diagrams and export, backup and restore, purge, and release acceptance remained open.
