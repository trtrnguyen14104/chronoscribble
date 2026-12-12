# 13 — Deployment, operations, and recovery

Python/aiohttp serves the local-first workspace UI and API on one loopback origin with SQLite and a file store. Run `python -m apps.local` from the repository root to start the API. `npm run build` adds the UI and renderer fonts. The default port is 32141 and the launcher lives in `.chronoscribble-python/`. G-01 tracks packaging and supported platforms.

## Environments

Development uses fixtures and an optional model. Tests use isolated temporary workspaces. Releases pin dependencies, fonts, and templates. Automated CI uses synthetic data. Model weights need not be bundled due to size, licensing, and updates. Setup checks availability and offers download instructions after consent. Core reading, rendering, and export use local data. Offline inference requires available weights and assets, a loopback endpoint, and Jev off.

Windows is the first reference environment. Add macOS and Linux to support after their own packaging and smoke tests. Publish CPU-only and GPU profiles from measured latency and resource use.

## Configuration

`defaults.json` separates current connection and ZIP limits from proposals. Settings include provider, model ID, output limit, Jev, and analysis permission. Compatible settings also have Base URL, preset, HTTP acknowledgement, and two timeouts. The `runtime` section supplies the historical profile for the legacy table.

Keep user configuration, secrets, and derived caches distinct. A model, chunking, or prompt change creates a new input hash. Reuse checkpoints only when inputs match. Record schema compatibility in the manifest and refuse writable access to data newer than the app understands.

## Startup and health

1. Check data-root ownership and lock against a second workspace writer.
2. Open the database, enable foreign keys, read schemaVersion, and check migrations.
3. Reconcile leases, jobs, outbox, staging, and blob references.
4. Bind the selected loopback port and issue bootstrap credentials.
5. Serve the UI. An unavailable model leaves the core healthy. Report coreReady and capabilities without disclosing source metadata.

If the database is corrupt, preserve it for recovery and offer restore. Read-only diagnostics may be used when safe.

## Backup and restore

Backup contains schemaVersion and appVersion, a consistent SQLite snapshot, referenced blobs, scene and asset metadata for reproduction, checksums, and optional content-free diagnostics. Omit sessions, bootstrap secrets, runtime API keys, and model weights by default.

Clean the SQLite copy before zipping it. Remove native connections. Compatible settings keep preset, URL, model, and timeouts. Clear model and Jev keys, consent, HTTP acknowledgement, verification, and structured output status. After restore, enter any required key, probe, and grant permission again. Documents, graph, and saved scenes remain in the ZIP. [Manifest schema](../../packages/contracts/backup-manifest.schema.json).

Current ZIPs use stored entries. The archive and total entry bytes are limited to 256 MiB, with at most 20,000 entries. Reserve 2,000,000 bytes below 256 MiB when creating the payload. An expanded size of 5 GiB remains a proposal.

Use the SQLite backup API or an equivalent consistent method. Copying a standalone database file during active WAL can miss writes. Pin snapshot blobs during copying so GC cannot remove them. [SQLite backup API](https://www.sqlite.org/backup.html).

Restore receives the ZIP and checks hashes, paths, versions, required blobs, and foreign keys. Stage it, run needed offline migrations, and report notebook, source, and scene counts. Bind confirmationToken to the manifest hash. Stop the writer and jobs, switch the data root atomically with a rollback copy, reopen, and verify integrity. Restore the previous root if a later step fails.

The UI distinguishes **Export JSON data** from **Full backup**. JSON exports omit original binaries. Importing portable JSON into a new notebook remaps IDs and validates evidence and chunks. Report original source availability when bytes are missing.

## Migration and release rollback

Version and checksum migrations, preflight them, use transactions where possible, and back up before breaking schema changes. Older binaries require a compatible database snapshot or tested migrator. Downgrade support is version-specific.

Run compatibility smoke tests on old fixtures and backups. Removing fields or changing enums needs migration. New fonts and templates preserve old DiagramVersion records. Retain an eligible legacy renderer or issue a clear export warning if an asset version is unavailable.

## Local observability

Track queue depth and state, chunk throughput, schema, repair and evidence failures, false merge and undo reports, generation and export time, resident memory where available, disk usage and blob references, stale scenes, backup age, and restore outcomes. Establish SLOs from measurements. Provide sanitized diagnostics for the user to download explicitly.

Storage is approximately original blobs plus normalized chunks, canonical data, saved scenes, export cache, and backups. Inference time includes load, prefill, decode, repair, and queueing. Surface oversize limits before processing and keep rate limits focused on UI responsiveness.

## Runbooks

| Situation | Safe response | Preserve |
|---|---|---|
| Model missing or offline | Probe, check the model ID and connection, and offer the reader | Keep the selected model and provider |
| Out of memory | Stop the job, release context, and choose a tested smaller profile | Bound retries |
| Disk full | Stop writes and offer derived cache cleanup or a backup location | Preserve sources |
| Database busy | Retry within a short budget and identify the writer holding the transaction | Bound timeouts |
| Stuck job after crash | Reconcile lease, checkpoint, and idempotency receipt | Keep job history |
| Font or export failure | Check bundled assets and metrics, then render a fixture | Use the code renderer |
| Backup checksum mismatch | Reject restore and keep the active workspace | Keep extraction in staging |
| Private quotation purged | Purge dependencies and invalidate caches | Remove purged text from undo pre-images |

## Open targets

RPO/RTO, backup cadence, source and node limits, cache and undo age, and minimum performance are pending approval. Treat proposed defaults as experiment targets. G-05 records a restore rehearsal and proposes an achievable RPO/RTO rather than assuming zero data loss.
