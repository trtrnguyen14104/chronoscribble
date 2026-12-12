# Milestone 08 — Per-notebook automation permissions

9 November 2026. Scope: FR-11, WP-07, T-11, and the auto-analysis path of FR-06/WP-04. Continued the rule in ADR-0003 with unchanged baseline, contracts, and dependencies. [ADR-0003](../../adr/0003-reviewed-topic-grouping.md).

## Results

- Preferences and Notebook.automation update independently through schema, ETag, and CSRF checks. Defaults apply at new notebook creation and leave existing permissions unchanged. Each checkbox has a scope description and save action in both languages. Turning off grouping also turns off topic creation. Analysis stays independent.
- Automatic grouping requires one clearly linked candidate or a non-homonymous proposal with creation permission. Accepted content and evidence and an active revision are required. Name-only and multiple candidates remain in preview. Topic creation, memberships, audit, and outbox share the triggering transaction and reuse canonical creation keys and receipts.
- Automatic analysis queues newly imported ready sources. Duplicates, finalize retries, and needs_ocr PDFs do not add work. An unready model yields a failed job without losing the source. Successful extraction remains a draft and evidence still requires review.
- Undo treats a new creation binding as a dependency and returns UNDO_CONFLICT. Snapshots without bindings retain their existing shape. The dependency response avoids an FK failure surfaced as 500.

## Executed verification

`npm run check` passed **32 Node tests**, **8 Chromium tests**, Prettier, and TypeScript/Vite build on Windows x64 and Node 24.11.1. Four HTTP and SQLite tests and one Chromium test were new. Prior suites still passed.

HTTP and SQLite checks covered off defaults, inheritance and existing notebooks, independent flags and invalid combinations, stale ETag and CSRF, persistence, association versus name-only, multiple and homonym candidates, accepted review, audit mode, rollback of permission and membership under an injected trigger, model failure DTOs, paste, Markdown and needs_ocr PDF, duplicate and finalize receipts, and simulated Ollama through draft, explicit acceptance, automatic topic, domain replay, and undo conflict. FK checks passed. The PDF reused a parser fixture.

Chromium verified that changing defaults leaves existing notebooks unchanged, a new notebook inherits them, grouping alone cannot create topics, topic creation requires its own flag, disabling grouping clears that flag, enabling only analysis leaves old sources untouched, and reload preserves permission. A paste remained readable without a model and offered a clear job error. Both languages, 390px overflow, axe A/AA, and same-origin browser traffic were checked. Simulated runtime calls were limited to Node tests.

Reviewed screenshots were English automation (`automation-en.png`) and Vietnamese mobile (`automation-vi-mobile.png`). The Canva-inspired colors were retained. Pixel fidelity was still open. Deliberate 500 logs exercised rollback.

## Limits

Large-workspace and broader gold benchmarks, screen reader and browser matrices, and real Qwen were open. Grouping ran synchronously inside the transaction, with WP-13 cache retention and redaction pending. Removing a membership while grouping is active does not permanently opt out the source. Creation bindings may block undo for dependent data. WP-06, diagrams and export, backup and restore, and G-01–G-05 remained open.
