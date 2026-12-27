# ADR-0005 — Serve the local application with Python and aiohttp

Status: Accepted

The Windows alpha uses a Python 3.11 service to serve React and the local API from a single loopback origin. Node 24 builds the web UI and stages renderer fonts. Python registers handlers against the runtime OpenAPI, manages the SQLite workspace and its migration ledger, and runs extraction and restore jobs.

Use the existing SQLite v2 baseline and versioned migration ledger to preserve recognized workspaces and backup compatibility. Import remains available before a provider is configured. An authorized compatible loopback model with Jev off queues a draft when a new document is imported. Remote analysis and Jev support automatic drafts only after additional explicit approval for the saved connection revision.

The product specification defines acceptance criteria for reviewed and automatic topic grouping. The Windows release gates track portability, model quality and recovery evidence separately.

[Runtime specification](../runtime-v0.2.md) · [Runtime verification](../evidence/python-recovery.md)
