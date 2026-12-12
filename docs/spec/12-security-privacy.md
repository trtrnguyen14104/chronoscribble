# 12 — Workspace security and privacy

These design controls govern personal document data. Local storage reduces data transfers. OS malware or users with access to the data directory can still reach local files.

## Assets and trust boundaries

Protect original bytes, extracted text, quotations, notes, graph, scenes, local sessions, endpoints and configuration, model and Jev API keys, backups, and future paid-service credentials. Untrusted inputs include files, document Markdown and HTML, model JSON, user or agent URLs, imported archives, cross-site requests, and future plugin code.

The launcher, backend, renderer, and parser are inside the application trust boundary. Model and classifier endpoints are user-configured recipients. Validate their output against schema and domain invariants.

## Testable controls

| ID | Threat | Required control | Test |
|---|---|---|---|
| SEC-01 | Sites calling loopback | Bind loopback, allowlist Host, check Origin and CSRF, and require one-time session bootstrap | T-37 |
| SEC-02 | Path traversal and archive slip | Server-generated names, canonical data root, archive path and symlink checks, and managed file reads | T-38 |
| SEC-03 | Prompt injection | Treat documents as data, disable tool calls, validate schemas and invariants, and keep model output non-executable | T-39 |
| SEC-04 | HTML, SVG, or script injection | Escape labels and text, sanitize Markdown, and export SVG from allowlisted primitives | T-40 |
| SEC-05 | Unintended cloud disclosure | Default to no permission per connection. Offline uses loopback with Jev off | T-32 |
| SEC-06 | Backup or export discloses secrets | Omit sessions, keys, and absolute paths. Require user export and OS file permissions | T-41 |
| SEC-07 | Malformed or oversized documents | Enforce MIME, signature, size, page, and decompression limits with parser timeout or isolation as needed | T-42 |
| SEC-08 | Quotes survive deletion in snapshots | Dependency-aware purge, clear caches, keep text-free tombstones, and redact scenes | T-22 |
| SEC-09 | Access to API keys | DPAPI CurrentUser, write-only fields, and no keys in ZIPs | T-43, T-44 |
| SEC-10 | Consent reused for a changed target | Save the connection before testing and enabling analysis. Identity or key changes require approval for the new connection | T-45 |

Normalize compatible HTTP(S) Base URLs. Reject credentials in URLs, queries, fragments, and redirects. HTTP outside loopback needs separate acknowledgement. Native providers use adapter-defined endpoints. Explain what data may leave the device before remote use or enabling Jev. Offline inference requires a loopback connection and Jev off.

The connection screen discloses where document text goes before the user selects **Test and enable analysis**. Automatic analysis for new imports is preselected and can be switched off before approval. The backend applies the user's choice only after a successful probe. Remote or Jev approval is bound to the saved connection revision and omitted from backups. Disabling automatic analysis stops queued and running jobs started by an import.

## Sessions

The baseline requires at least 256 bits of bootstrap entropy, one-time use, and the short proposed TTL in `defaults.json`. Keep the secret out of localStorage. Cookies use HttpOnly and SameSite Strict. Mutations check CSRF and Origin. Closing the workspace or resetting the owner revokes sessions. Special launcher flows without Origin need their own tested protocol.

P1 has local sessions and no public sharing or cloud accounts. P3 agent and extension tokens require notebook and action scope, expiry, revocation, and audit. Some Ollama configurations have no authentication, so keep its port local and separate from the public user API.

## Files and content

Check more than client Content-Type and file extension. Reserve archive input for the restore endpoint. Before extracting into staging, validate entry count, total uncompressed bytes, compression ratio, symlinks, and paths. Keep the active workspace out of the extraction target.

Set parser resource limits and isolate a child process where needed. Pass filenames as data. Render UI strings and labels as text and treat model-produced JSX and HTML as data. P1 source links display HTTP and HTTPS for deliberate opening. Block automatic opening of javascript:, data:, and file: and keep server-side URL fetching out of P1.

## Logs and model data

Logs and errors omit keys, bootstrap tokens, prompts, chunks, quotations, and raw responses. Provider failures use general diagnostics. Providers and local runtimes have their own retention policies. With document access granted, the primary model receives source chunks and settings. When topic classification is enabled, Jev can receive the title, an opening excerpt, and same-notebook topic names. The primary model can also receive the suggested topic name and, on Jev failure, the classification context. Probes use synthetic inputs.

Windows DPAPI CurrentUser protects model and Jev keys for the running account. ZIPs omit even encrypted keys and reset consent and verification. Workspace SQLite and ZIP contents are unencrypted as a whole.

## Purge and retention

Soft deletion has a proposed retention period and can be purged earlier. Remove source content and derived text, scene fragments, and caches. Audit keeps IDs, actions, and timestamps. Explain that independently held backups may retain data. Managed deletion stays inside the data root.

## P3 paid services and connectors

Isolate cloud connectors in an adapter or separate process. Preview selected sources and chunks before consenting and validate responses against schema and evidence. A grant has notebook scope. Keep billing secrets out of the browser and limit connector actions to the grant. A marketplace for executable plugins is outside P1.

## Release gate

G-05 requires applicable T-37–T-45 coverage, offline network capture, and restore and purge tests before release. Record missing evidence as an open risk.
