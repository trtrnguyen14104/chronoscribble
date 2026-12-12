# 11 — Background jobs, events, and consistency

Python stores jobs in SQLite and supports queueing, status reads, and cancellation. These sections describe the P1 worker, lease, checkpoint, and recovery targets. Inference runs outside write transactions.

## Job state machine

States are queued, running, cancel_requested, succeeded, failed, and canceled. Transitions are `queued → running → succeeded/failed`, `queued → canceled`, and `running → cancel_requested → canceled`. If a commit completes before cancellation, keep the job succeeded and explain that it already finished. Terminal states are final. User retry creates a new job with `retryOfJobId` and can reuse eligible checkpoints.

MVP kinds are ingest, extract, diagram_generate, diagram_update, export, runtime_test, backup, restore_validate, restore_apply, and purge. Quiz jobs start after P1. Jobs have inputHash, attemptCount, internal leaseOwner and leaseUntil, progress stage and optional completed/total, resultRef, and safe errors.

## Leases and crashes

Claim jobs through atomic updates conditional on state and lease. Perform inference outside the transaction. A heartbeat extends the lease. A new worker reclaims only expired leases after checking checkpoints. Lease and heartbeat defaults are proposed and require sleep/resume tests. Use monotonic elapsed time for process timeouts and wall-clock timestamps for persisted expiry. Treat clock jumps conservatively.

Key extraction checkpoints by chunkId, sourceRevisionId, model digest, and schema, prompt, and settings hashes. Reuse requires every input to match. Chunk output is a draft, and a merge plan mediates canonical commit. If the worker dies after a side effect and before success is recorded, finalize from the existing domain receipt.

## Cancellation

Cancel is idempotent. Queued jobs become canceled. Running jobs enter `cancel_requested` and abort the runtime request when supported. Discard any model result that arrives after cancellation takes effect. The UI shows **Stopping** while work winds down. Only the staging owner removes temporary bytes. Finalized sources remain available.

## Three levels of idempotency

1. HTTP Idempotency-Key for user retries, scoped by owner, method, path, and request hash.
2. Job inputHash avoids duplicate runs when policy allows and preserves explicit requests for a new version.
3. Domain receipts by operation ID protect side effects under at-least-once execution.

Deduplication stays inside notebook or tenant boundaries. HTTP key expiry leaves domain receipts needed for double-commit prevention intact. Receipt retention must preserve safe replay.

## Mutations, optimistic concurrency, and events

Check an entity revision or baseGraphRevision for each canonical mutation. Write the change set and outbox event in the transaction. Publish after commit through cursor polling. Per-job event sequence increases monotonically. Global cursors are opaque and do not rely on timestamp order. The UI deduplicates by event ID and refetches authoritative resources.

MVP events include job.queued, job.started, job.progress, job.cancel_requested, job.completed, job.failed, job.canceled, source.ready, source.needs_ocr, graph.committed, diagram.version_created, diagram.stale, and source.purged. Allowlist IDs, revisions, stages, and error codes. Keep chunks and quotations out of event payloads.

Retention is local configuration. An expired cursor returns `EVENT_CURSOR_EXPIRED`. Refetch the Job and acquire a new cursor. Polling is sufficient for P1. Optional SSE preserves the same semantics. Back off polling in background tabs and during runtime failures.

## Retry by failure type

Use the model document for parsing and repair. Retry transient I/O with bounded backoff and jitter. Disk-full errors require intervention. A model incompatibility is terminal until settings change. If the runtime becomes unavailable before the call, let the user retry with the configured connection. Repair font assets for export failures. Resume partial purges using the journal. [Model protocol](06-qwen-extraction.md).

Proposed priority keeps reads off the queue, prioritizes cancel over background work and small probes over new extraction, and keeps export and backup out of inference slots. Chunk checkpoints let large jobs yield to smaller work.

## Cross-module consistency

After graph commit, the canonical read API returns the new revision immediately. Search and invalidation can follow through the outbox. If the index is behind, report its revision. On opening a diagram, reconcile its dependencies even if events were missed.

Backup takes a consistent SQLite snapshot and records the blobs it references. Pin them during copy. Restore_apply requires exclusive workspace access while extraction, merge, and export writes are stopped. Close the workspace before an atomic directory switch and keep a rollback path.

## Acceptance

T-21, T-29, and T-33 cover kill before and after commit, lease expiry, sleep and resume, double submit, timeout, late output after cancellation, expired cursor, slow index updates, disk full, restore with active jobs, and backup in mid-copy. Terminal jobs report a result or error. Recover running jobs after crashes.
