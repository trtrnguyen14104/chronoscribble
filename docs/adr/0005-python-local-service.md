# ADR-0005 — Serve the local application with Python and aiohttp

Status: Accepted

The Windows alpha uses a Python 3.11 service to serve React and the local API from a single loopback origin. Node 24 builds the web UI and stages renderer fonts. Python registers handlers against the runtime OpenAPI, manages the SQLite workspace and its migration ledger, and runs extraction and restore jobs.

Use the existing SQLite v2 baseline and versioned migration ledger to preserve recognized workspaces and backup compatibility. Import remains available before a provider is configured. An authorized compatible loopback model with Jev off queues a draft when a new document is imported. Remote analysis and Jev support automatic drafts only after additional explicit approval for the saved connection revision.

This decision supersedes ADRs 0001, 0003 and 0004. The reviewed topic grouping and automatic grouping from the Node prototype still have acceptance criteria in the product specification. The Windows release gates track portability, model quality and recovery evidence separately.

[Runtime specification](../runtime-v0.2.md) · [Python recovery evidence](../evidence/python-recovery.md) · [Node prototype records](../evidence/node-prototype/)
