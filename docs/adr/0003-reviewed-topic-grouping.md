# ADR-0003 — Reviewed document grouping

Status: Superseded by [0005](0005-python-local-service.md)

FR-10, document 07, and T-10 allow multiple topic memberships with stable concept identity. FR-11/T-11 separate Analyze, Group, and CreateTopics consent. Milestone 07 added manual preview and apply. Milestone 08 added optional automation and kept all three defaults false.

## Contract and rules

Keep baseline `listTopicSuggestions` and `applyTopicSuggestions` under `/api/v1/notebooks/{notebookId}/topic-suggestions` and `/apply`. The bundle and its baseline schemas, OpenAPI, and SQL were unchanged. Retain required TopicSuggestion fields and the topicId and proposedName branches. Limit each apply to 100 selections.

`accepted_source_topics_v1` reads active canonical concepts with committed, accepted explanations. All evidence for the selected content must be accepted, match successfully, and belong to the active revision of a ready source. Prefer the Vietnamese label, then the English label, normalize to NFC, trim, and exclude names longer than 200 code points. Grouping uses no model, alias matching, or fuzzy matching.

Prefer explicit concept memberships and prior creation bindings that still share the name. Otherwise compare exact punctuation-preserving identity keys. Name candidates always require selection. If none exists, propose the canonical label as a new name. Suggest only missing source memberships. Unfiled stays a view without a synthetic topic ID.

## Persistence and concurrency

Store previews in `topic_group_suggestions` keyed by rule, notebook, graph revision, and input fingerprint. `topic_group_creations` maps notebook, canonical concept, and label to the created topic. GET may cache a preview and leaves canonical data, revisions, memberships, and jobs intact. Preview IDs remain stable for the same inputs and can be applied after restart.

Apply checks notebook, graph revision, and active source revision in the router transaction. A matching canonical key reuses its topic. Two same-named concepts can create separate topics if the user selects both proposals. Add only source memberships. A batch advances graph revision once and records audit, outbox, and a receipt keyed by sorted IDs. Replay with a changed HTTP key or order applies once. Any failure rolls back the batch.

Deleting a topic removes memberships and parent links, preserves sources, and marks scoped diagrams `missing_dependency`. A fixture verified that guard before diagram creation and export existed. Saved scenes remain frozen.

## Opt-in automation in milestone 08

Preferences only set defaults for new notebooks. Effective permission comes from Notebook.automation. Updates use the baseline schema, ETag, and CSRF. `autoCreateTopics` requires `autoGroup`. Those flags are independent of `autoAnalyze`. Enabling analysis leaves existing sources untouched.

Automatic grouping uses `accepted_source_topics_v1` with exactly one suggestion per source. An existing topic needs an explicit canonical link or creation binding. A name match is insufficient even when unique. Topic creation requires its own flag and a label unique among active canonical concepts. Add source memberships only. Other suggestions can still be applied manually.

Check grouping after successful Notebook.automation updates, merge commits, evidence or content review, topic create or edit, and concept updates. GET, undo, topic deletion, and notebook rename do not trigger it. A topic PATCH with explicit `sourceIds` retains the manual selection for that request. Subsequent grouping can restore eligible memberships. Recalculate batches of up to 100 at each new revision until no eligible suggestions remain. All groups and the triggering mutation share a rollback boundary. Grouping is deterministic and uses no inference.

Grouping records a `mode=automatic` change set. Notebook and Topic resources return the post-group revision. The extraction receipt keeps its own earlier revision. Refetch the notebook for the latest graph revision. Include bindings and memberships in undo dependency snapshots. A newer dependent binding returns `UNDO_CONFLICT` to protect foreign keys. Snapshots without bindings retain their old shape.

Automatic analysis queues newly ready sources only from paste/text and upload finalize. Deduplication and upload receipts prevent duplicate queues. Enqueue in the ingest transaction and wake the worker after commit. Admission failures such as an unprobed model, full queue, budget, or language produce a failed extraction job and retain the source. Successful results remain drafts. Disabling the flag leaves prior authorized jobs pending or running until individually canceled.

## Limits

Cache and audit contain explanation content in unencrypted SQLite. WP-13 needs to redact and purge the metadata. Candidate generation scans the notebook before paging. Synchronous grouping can hold long transactions in large notebooks, so WP-14 must benchmark SQL keysets and bounded scheduling. Preview selection is temporary and is rebuilt after reload or language changes. T-11 has repeatable fixture coverage. Full corpus quality and G-04/P1 acceptance remain open.
