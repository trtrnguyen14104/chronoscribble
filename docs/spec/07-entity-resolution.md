# 07 — Identity resolution, concept merges, and undo

MQTT and Pub/Sub can share knowledge when they refer to the same concept in context. Preserve distinctions between C, C++, C#, homonyms, and meanings of “topic.” P1 resolves identity within a notebook. Canonical IDs come from the application.

## Key types

**Exact identity candidate key.** Normalize to NFC, trim, collapse whitespace, and apply appropriate case folding. Preserve meaningful punctuation such as +, #, ., and /. Use an approved glossary to reconcile hyphens or symbols where appropriate.

**Search key.** Add accent-free or tokenized forms for discovery. A search key alone cannot authorize a merge. **Semantic candidates.** Future embeddings, fuzzy matching, or model suggestions can supply candidates for review.

An alias records text, language when known, origin, and acceptance. Only accepted aliases are strong candidates, and the domain and context still matter. Identical names can be ambiguous. Candidate decisions must be stable across array orders.

## Source-based node planning before extraction

Standard semantic analysis follows D-13. Approved same-idea groups across source documents affect the topic graph projection and retain each source node. An exact, unique source-unit match carries approval across reanalysis. Split, ambiguous and absent matches require renewed review. An explicit different-idea judgment vetoes a proposed union. The heading-based protocol below applies to the explicit outline workflow and historical saved runs.

The Python analysis worker derives a node plan from immutable source structure before it calls the extraction model. The plan includes substantive headings, labeled list items, and the study axis of recognizable tables. Each entry has a source block ID, exact label, parent when the source identifies one, and an action. The stable destination for an explicit entry is scoped to its notebook, source revision and block. The LLM receives labels and block IDs for the requested passages. It writes candidate content and copies evidence quotations.

| Source evidence available before the call | Decision |
|---|---|
| New substantive heading or defined table member | `create` a draft destination scoped to that source block |
| Continued block or a previously published destination for the same block | `attach` another contribution to the same planned destination |
| Repeated label under different explicit source blocks | Keep separate destinations. The parent branch and source range distinguish them |
| Passage with insufficient structure | `propose`. The passage has no assigned topic. An anchored proposal can become a draft under the existing identity rules |

The worker routes returned content using the verified quotation ranges and the planned label. When the same label appears in nested source regions, the most specific matching region owns the quotation. A proposal that uses evidence from two distinct destinations for the same label needs separate quotes and notes. A later response can supplement a destination with additional content or evidence. Distinct definitions keep their own quotations and coexist in one node. Identical contributions can reuse an existing entry. For unplanned passages, exact name and qualifying anchored context support reuse. A shared name leaves existing notes available as review candidates. The application preserves user-edited content and keeps the confirmed concept merge flow separate.

`localId` exists to connect records in a model response. The worker repairs invalid string IDs and gives colliding records separate internal handles. Each relation endpoint is resolved through those handles after the grounded records have been assigned. If every handle resolves to the same canonical concept, the relation can be stored. If more than one concept matches, the run reports the ambiguous relation and keeps the valid nodes. A shared model ID supplies no identity evidence. Reanalysis reuses the same block destination, and writes and evidence remain atomic per chunk.

The [entity resolution survey](https://arxiv.org/abs/2008.04443) treats candidate matching and canonicalization as distinct problems. [SKOS](https://www.w3.org/TR/skos-reference/#mapping) separates exact equivalence, close matches, and hierarchical links. [GraphRAG](https://arxiv.org/abs/2404.16130) separates graph extraction from higher-level summarization. The local worker uses source structure to establish identity before summarization. Similarity or classifier judgments about identity are candidate signals for a future review workflow. Evaluate same-concept precision and recall, wrong-destination rates, omitted ambiguous relations, evidence retention, and replay stability on labeled Vietnamese and English examples before using those judgments to automate merges.

## Merge planner

Inputs are a validated extraction draft, `baseGraphRevision`, a canonical concept snapshot, `ruleVersion`, and user choices. Output contains incoming local IDs, candidates with reasons, create/link/review decisions, a local-to-canonical mapping finalized on commit, relation rewrites, warnings, additive provenance, and affected topics and scenes.

1. Group incoming items by candidate and context before comparing them to canonical concepts. Avoid appending new concepts one by one based on `existing.find`.
2. Prefer exact names, then accepted aliases. Treat search and fuzzy matches as advisory. Require review for multiple meanings or candidates.
3. Suggest links from the same confirmed source occurrence or glossary entry. Identical names may still need review. Automatic links require a qualifying versioned rule.
4. Record create, link, or skip for every incoming `localId`. List edges omitted because a dependency was skipped.
5. Remap all relation endpoints and coalesce evidence by immutable anchor. Preserve separate claims by source and origin. Report a resulting self-loop or require a mapping correction.
6. Check `includes` hierarchy cycles. `uses` and `leads_to` may have valid cycles.
7. Check notebook boundaries, graph revision, source revisions, and foreign keys at commit.

## Editing rights

Linking to an existing concept can add evidence, pending aliases, and content. Preserve user notes, preferred content, and user-edited translations. New extracted content can coexist in the same language until a preferred entry is chosen. Show both sides of source disagreements. Spelling changes retain accepted aliases.

Merging canonical concepts is a separate previewed mutation. Extraction links cannot silently merge them. Source, concept, and topic IDs keep their roles. A merged ID redirects through an acyclic chain to an active concept in the same notebook.

## Commit and idempotency

Merge plan states are draft, needs_review, ready, committed, and invalidated. Revise the plan when editing decisions. `ready` requires resolved ambiguity and available source inputs. Commit supplies planRevision, baseGraphRevision, and Idempotency-Key. A stale plan returns 409. A rebase can retain valid choices while leaving changed mappings for review.

Commit writes concepts, contents, aliases, claims, remapped relations, affected memberships, graph revision, audit, and outbox event in one transaction. It returns the new revision and mapping. Retrying after a lost response returns the same result with the same key and avoids a model call.

## Undo and split

The change set keeps pre-images for changed fields, new IDs, and source provenance. Automatic undo requires that no dependent mutations occurred after the change set. Conflicts return `UNDO_CONFLICT` with dependency information and support a split proposal for review. New source references may be shared by other changes and need individual checks.

Historical snapshots retain their mappings. Active diagrams are marked stale. Selecting a redirected concept still preserves the snapshot's provenance. Privacy purge removes purged text from undo pre-images.

## Topic grouping

A topic is a collection. A source or concept may be in several topics. Automatic grouping defaults to off and changes only membership. `autoCreateTopics` defaults to off and requires `autoGroup=true`. When enabled, the system can create a topic for a unique qualifying candidate using an existing label. Ambiguous candidates require review. Use candidate identity, rule, and input for idempotency and audit. **Unfiled** is a view without a fabricated topic ID.

Changing a parent checks same-notebook ownership and cycles. Deleting a topic detaches memberships by default and preserves sources and concepts. Preview descendants before deleting a topic tree. A diagram scoped to a removed topic becomes `missing_dependency` and retains its original scope.

## Acceptance

T-09 and T-30 cover C/C++/C#, .NET and NET, REST and “rest,” MQTT topics versus notebook topics, Vietnamese and English aliases, unaccepted aliases, duplicate incoming records, reversed candidate order, remapped self-loops, concurrent commits, double submits, conflict-aware undo, matching names across notebooks, and purged evidence before commit. Any known false merge blocks G-04.
