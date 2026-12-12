# ADR-0006 — Model providers and permission to send data

Status: Accepted

Decision recorded 26 November 2026 for the P1 target specification.

Chronoscribble keeps the application, SQLite workspace and source files on the user's device. Users choose a model through a native OpenAI Responses, Anthropic Messages or Gemini generateContent connection, or an OpenAI-compatible Chat Completions endpoint. The compatible presets cover Alibaba Qwen, DeepSeek, OpenRouter, Ollama, LM Studio and custom endpoints. Ollama and LM Studio can run on loopback, with structured output support depending on the model and server.

The P1 target includes connection setup and probes, a background extraction worker, and optional TypeSafe/Jev classification. The current release's implementation is recorded in the runtime specification. New adapter protocols require their own decision and verification. Agent, MCP and Chronoscribble-operated paid services belong to P3.

Users can select a suggested model or enter an ID. After saving a compatible connection, users verify and enable analysis in one action. New connections offer automatic analysis of new imports by default and allow users to turn it off before enabling analysis. For a remote endpoint, disclose the recipient, what data the service receives and potential charges. Reading and organizing documents work before setup. Offline inference requires a loopback endpoint and Jev disabled. The app keeps the selected provider and model when a request fails. [D-11](../spec/00-control-decisions-glossary.md#authoritative-decisions).

The main model receives source chunks. Under the target classifier flow Jev can receive titles, summaries or short excerpts and candidates from the same notebook. Python validates schema and domain invariants. Windows DPAPI CurrentUser protects keys, and portable ZIPs omit credentials.

This records the decision formerly labeled spec ADR-09. It supersedes D-06, revises D-07 to allow user-authorized remote inference, and replaces the earlier Ollama-first and Qwen-default proposals. The P3 billing proposal still applies to services run by Chronoscribble. Historical model runs apply to their recorded configuration and G-02 remains open.

[Runtime API](../../packages/contracts/openapi.json) · [Extraction target](../spec/06-qwen-extraction.md) · [Privacy](../spec/12-security-privacy.md) · [Acceptance](../spec/16-acceptance-testing.md)
