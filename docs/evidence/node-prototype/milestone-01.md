# Milestone 01 — Foundations and reader

Run on Windows x64, Node v24.11.1, 16 GiB RAM, and Intel i5-11400H on 8–9 November 2026, Asia/Saigon. GPU was unverified.

`npm run check` passed Prettier, 8 Node tests, the production TypeScript/Vite build, and 2 Chromium tests. The GitHub CI workflow was configured and had yet to run there.

- Real HTTP and SQLite covered one-time bootstrap, cookies, sessions, Host, Origin, CSRF, notebook boundaries, rollback, duplicate and concurrent import receipts, ETags and stale writes, Unicode, original downloads, and persistence after restart. Concurrent access to the same workspace was blocked.
- Parser coverage included text PDFs, `needs_ocr` for PDFs without text, malformed PDFs, invalid UTF-8, and MIME and signature checks. PDF parsing ran in a resource-limited process. Password-protected PDFs, decompression stress, and disk-full injection remained open.
- Baseline copies retained their hashes. AJV Draft 2020-12 resolved and compiled component schemas offline. Complete OpenAPI 3.1.1 validation was outside this run.
- A simulated Ollama server checked format, schema, `think=false`, no tools, and rejection of cloud targets and redirects. Real Ollama did not respond on the default loopback address. No Qwen weights were downloaded and no model benchmark ran.
- Production E2E covered notebook creation, text and Markdown import with an independent rejected file, inert HTML in the reader, keyboard selection, note save and reload, topic membership, accent-insensitive search, and switching Vietnamese and English. UI requests stayed on the app origin.
- Axe found no violations in the selected WCAG 2 A/AA and 2.1 AA rules on the dashboard. Manual screen reader review remained open.
- Development E2E covered UI and HMR on one loopback listener, blocked access to workspace SQLite through Vite, and no page errors in the exercised flows.
- The 1440×900, 1280×720, 768×1024, and 390×844 layouts had no horizontal overflow. Desktop and mobile screenshots were reviewed. No pixel-diff threshold was set against the Canva thumbnail.

Screenshots: Vietnamese desktop (`dashboard-vi-desktop.png`), English desktop (`dashboard-en-desktop.png`), and 390px mobile (`dashboard-en-390.png`).

G-01–G-05 remained open. The results cover foundations and the reader.
