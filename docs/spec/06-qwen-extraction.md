# 06 — Model connections, extraction, and verification

ADR-0006 keeps the workspace local and uses a permitted connection to extract knowledge from text. CON-03 applies throughout. The model produces structured data, and application code resolves identity, commits knowledge, and renders diagrams. [ADR-0006](../adr/0006-model-providers.md).

## Connections and reference local profiles

Probes use OpenAI Responses, Anthropic Messages, Gemini generateContent, and OpenAI-compatible Chat Completions. Python queues extraction. The extraction, classification, and repair protocols below are P1 targets. Compatible presets cover Alibaba Qwen, DeepSeek, OpenRouter, Ollama, LM Studio, and custom Base URLs.

The Model ID combobox shows all available suggestions when opened, including when the field already contains a model ID. Typing filters by ID or model name. The field also accepts IDs entered by the user. Ollama and LM Studio load suggestions automatically when opening their form at the default or saved address, and their keys are optional. The Ollama preset accepts a server origin and adds `/v1` to its API calls. Explicit API paths continue to work. Provider profiles in [defaults.json](../../packages/contracts/defaults.json) define addresses, authentication, and model list paths. The service caches successful results in memory for 60 seconds by provider, endpoint, and credential. Manual refresh bypasses the cache. A missing required key, unavailable route, or failed request uses the bundled list. A successful empty list reports an empty server list. Optional model metadata comes from the bundled profile and matches exact IDs.

The official OpenRouter preset loads its public catalog without a key. Suggestions include `openrouter/free` and `:free` chat models that generate text. The service saves the last successful list for 24 hours and checks for a refresh while running once the preset has been saved or opened. On startup it checks a saved OpenRouter connection again. Manual refresh bypasses the cache. When a request fails, the last downloaded list remains available, with bundled suggestions for the first offline use. A key is required for inference.

Qwen3.5 on Ollama over loopback is **proposed pending G-02 measurements**. Keep `qwen3.5:9b`, 4b, and 35b as separate candidates. Record model tag, digest when available, runtime and version, quantization, and hardware resources. Native `/api/chat` and `think:false` belong to the historical PB-03/PB-04 design. The Ollama preset uses `/v1/chat/completions` and exposes no thinking setting.

## Adapter and probe contract

Settings store provider, model ID, output limit, Jev options, and consent. Compatible connections also store a preset, Base URL, acknowledgement for HTTP outside loopback, and timeouts. Python protects keys with Windows user-scoped DPAPI. Reads return `configured`, `jevConfigured`, and compatible `apiKeyConfigured`. [API](10-api-contract.md) · [Privacy](12-security-privacy.md).

Probes use synthetic input. Native adapters check one structured object. Compatible adapters first send a JSON Schema with a value present only in the schema. A matching result verifies the connection and schema support in one call. If schema support cannot be confirmed, ordinary chat can verify the connection while leaving support unknown. Compatible probes cap output at 512 tokens. Remote calls use up to eight seconds for the structured test and ten for ordinary chat, subject to the saved timeout. Loopback retains its configured cold-start budget. If Jev is enabled, probe it too and report its failure separately so that a verified primary model can receive document access. Verification applies to the saved revision. Distinguish network, timeout, key or permission, quota or rate limit, missing model, invalid endpoint, and 503/529 overload errors.

A native adapter projects the schema into the provider's request format. The compatible adapter requests JSON Schema when proven supported. If the provider rejects the format or support is unverified, it uses a JSON prompt and runs full application-side validation.

The model wire contract is [study-extraction.schema.json](../../packages/contracts/study-extraction.schema.json). The earlier extraction schema describes historical review results already stored in workspaces. New analysis uses one model contract.

## Extraction, coverage, and publication

### Semantic analysis alpha

Standard analysis follows D-13. The worker derives disjoint sentences, list items and table cell ranges from the complete normalized revision. Each citation has an immutable owning chunk. Heading text supplies context. Both decision engines use the same candidate builder with a local multilingual embedding index, nearby units and shared entities. The runtime reports lexical retrieval if the local model is unavailable. Live comparative evaluation requires the embedding model.

With Jev enabled, Jev decides boundaries, content, equivalence and relations. Otherwise, embedding cosine and structural rules determine boundaries and the connected LLM answers the remaining questions. A shared writer generates the title, summary and Markdown after Python checks ownership and rejects conflicting unions. Each unit is assigned to a node or marked as noise or unresolved. Group summaries expose evidence through their children. A first run publishes valid material alongside unclassified passages. Reanalysis replaces published results when coverage is complete. Retry resumes accepted decisions and written notes.

The [decision schema](../../packages/contracts/semantic-decisions.schema.json) and [writing schema](../../packages/contracts/semantic-writing.schema.json) define the two model responses. The heading-based protocol below continues to describe the explicit outline workflow and historical saved jobs.

Freeze the source and connection revision. Send one normalized chunk, source structure and output language, with the system instructions separate from source data. Extract notes for substantive subheadings, defined terms and the study axis of a comparison table. The model definition and supplementary Markdown are limited to 480 and 600 Unicode code points respectively. Source-backed entries can use the full 2,000-code-point note field. A mention without an explanation has empty text fields. The model returns short quotes, an optional `parent`, and horizontal relations. Parents and relation endpoints can use chunk-local IDs or known names from the same revision. Every chunk receives the main section names and names available from earlier chunks.

The worker sends the [source-based node plan](07-entity-resolution.md#source-based-node-planning-before-extraction) with the model request. On receipt, it repairs string IDs that violate the local pattern or collide. An overlong definition gets a shortened preview and a copy in the bounded Markdown field. The Markdown preview also uses an ellipsis when it reaches its limit. Validated quotations retain their original code-point ranges. The strict schema still applies after these repairs. Ambiguous relation endpoints are omitted with a diagnostic on the source analysis result.

The worker anchors each quote on its immutable normalized chunk. It rejects fabricated or ambiguous quotes and invalid endpoints. Backend coverage uses the source's substantive sections and table members, with a qualifying quote inside each unit. Model warnings are diagnostic. The worker builds hierarchy from source headings and labeled lists, and resolves named references across chunks when the target exists and is unambiguous. A source-backed section provides the canonical node for that section. Source hierarchy takes priority over inferred parents. Valid model edges are marked inferred and drawn with a dashed line.

Atomic publication after each chunk makes the valid notes available as drafts. Users leave draft status by saving their own summary. The per-source analysis view shows missing chunks and provides retry, reanalysis and cancellation. Graph text and edges derived from a model are untrusted data throughout.

For a new analysis, the worker publishes draft concepts from explicit headings and recognized table entries before requesting model output. Each member of a comparison table receives its criteria and exact cell values. The enclosing source heading owns the comparison group. A failed model call leaves these drafts available and the affected chunk incomplete. Source-only recovery can publish or refresh drafts for an earlier incomplete analysis. During parser replacement, an existing set of source-backed notes remains visible while the new revision awaits coverage.

## Budget and failure behavior

A chunk gets an initial content response and at most one supplemental response for missing material. Send only the requested passages and any valid endpoint identifiers needed for repair. The transport has a separate budget of two transient retries per chunk, with backoff and Retry-After. Quota exhaustion and loss of authorization stop further requests. The app shows a token estimate for remote connections. Automatic remote analysis is limited to 32 chunks per source and larger runs require confirmation.

The worker checkpoints every published chunk. Reanalysis marks previous contributions as awaiting replacement, then replaces each completed chunk atomically. Incomplete or canceled replacements keep the previously published contributions. Preserve user summaries and evidence supported by another source.

The current output budget and compatible-model timeouts are documented in [defaults.json](../../packages/contracts/defaults.json). G-02 measures actual quality, latency and resource usage against human-labeled sources.

## Draft outline recovery

The optional structure run uses the existing analysis worker and source revisions. Code retains explicit headings and table members, prepares stable source ranges, and groups ambiguous blocks into bounded windows. Jev estimates topic boundaries and chooses parents from earlier candidate headings or a root or uncertain option. Uncertain headings remain in the document outline for review. The outline is independent of notebook topic membership.

The UI uses the global Jev setting for manual Analyze and Reanalyze. The action discloses that it may send short excerpts from multiple locations to the configured classifier and includes explicit `structureOptions`. The primary model still extracts concepts for that run. Automatic import uses the regular extraction path. A retry keeps the run's options, connection revision, and versioned structure checkpoint. Reanalysis creates a new checkpoint. Classifier failures expose source-derived entries and report missing judgments. When explicit source structure supports a complete replacement, a manual analysis can publish it despite a classifier failure. Other degraded replacements preserve prior evidence.

The optional [candidate prompt](../../packages/contracts/prompts/study-candidates.txt) proposes names and quotations. Code checks exact source anchors before asking Jev whether the quote explains, mentions, or falls outside the candidate concept. The optional [summary prompt](../../packages/contracts/prompts/study-summaries.txt) receives selected concepts and their quotes. The worker keeps generated summaries distinct from original evidence. Both paths publish draft content. Outline links use chunk-relative Unicode offsets in the immutable source revision. Guessed parents are shown in the source outline.

## Topic classification and TypeSafe/Jev

The Python runtime can rank up to 32 active notebook topics before extracting a document. With Jev enabled and document access granted, it sends the title, up to 600 code points of the opening chunk, and candidate topic names. The selected topic is shown in review and used as context for interpreting terms. Every eligible chunk still goes through extraction and evidence validation. If Jev fails, the primary model tries the same choice once and the result records `classifierFallback`. If neither can classify, extraction proceeds without a suggestion. Notebook membership changes require user action.

The grouping preview uses candidate topics and extracted concepts. The target analysis flow classifies folder suggestions, equivalence, and relatedness separately. Optional Jev input includes the document title, concept summaries or a short first-chunk excerpt when a summary is unavailable, and candidate topics or concepts from the notebook with IDs, names, or summaries. Personal notes are excluded.

If Jev cannot connect or returns no answers object, use the primary model and record `classifierFallback`. Invalid or missing probabilities can trigger voting or a primary-model folder suggestion. The app bounds candidate counts, validates IDs, and owns the commit decision. Jev probe failures are shown to the user for diagnosis.

## Evaluation and gate G-02

The [semantic corpus](../../tests/fixtures/spec/semantic-gold.json) assigns eight documents to development and eight to hold-out, with both languages in each. Score ownership by the sentence's main idea and report additional ideas separately. Compare boundary precision and recall, retrieval recall, pairwise grouping, content loss, noise, typed edges and parents. Match nodes by shared units before scoring edges. Compare three-run mean precision after at least 70% grouping recall and at most 5% content loss per language. Within five percentage points, compare cost and then time. Keep both engines experimental if neither qualifies.

Fixtures cover Vietnamese, English, auto language, code symbols, mentioned-only terms, negation, reversed directions, boilerplate, duplicate quotations, truncated JSON, malicious document instructions, mixed language, and source updates. Compare outputs against sources and human gold annotations. Another model can assist review but cannot provide the only ground truth.

Measure first-pass structural success, repairs, grounded stated claims, precision and recall for explicitly defined concepts, direction errors, false merges, latency, peak memory, and cancel response. Hard requirements include rejecting fabricated quotations, separating C/C++/C#, keeping offline inference on loopback, and preserving atomicity on crashes. Agree on statistical thresholds and time SLOs after measuring.

The [Jev comparison runner](../development.md#measure-jev-topic-suggestions) reuses the Python worker on a synthetic corpus to compare classification off, suggestion only, and a suggestion included in the extraction prompt. Record direct Jev results separately from primary-model fallback and review semantic evidence separately from rubric matches.

The [evidence-review experiment](../development.md#measure-evidence-review-flags) measures whether Noul can help reviewers find unsupported relations after quotation validation. Evaluate the number of unsupported claims missed and supported claims flagged, with results by language and separate counts for unscored replies. Any application use would require evidence from G-02 and consent that covers sending the relation and its quotations. Semantic acceptance remains a user decision.

## Boundary with P3 services

P1 connections use user-owned API accounts and send data within the authorized scope. P3 services require separate consent, quotas, and billing. [Commercial services](14-open-source-commercial.md).
