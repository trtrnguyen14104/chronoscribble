# ADR-0004 — One OpenAI-compatible adapter

Status: Superseded by [0005](0005-python-local-service.md)

Chronoscribble used Chat Completions for Alibaba Qwen, DeepSeek, OpenRouter, Ollama, LM Studio, and custom endpoints. Presets specified a label, default Base URL, and whether a key was needed. OpenAI, Anthropic, and Gemini also retained their native APIs.

`/api/v1/extensions/analysis-v2/settings` exposed the new fields and operations through the existing session, Origin, and CSRF router. Notebook analysis remained on analysis-v1. A transactional SQLite migration extended the connection and usage tables. ADR-0002 governed the separate baseline contract.

The probe sent synthetic text and checked a value that appeared only in the JSON Schema. If support was unproven or the format rejected, the adapter used a JSON prompt and at most one output repair. AJV and domain validation still applied. Compatible usage recorded server-reported tokens by endpoint and model.

DPAPI protected API keys and reuse required the same Base URL. Users confirmed HTTP outside loopback before requests. Portable ZIPs kept compatible connection settings and marked the key, verification, and consent as required again. Known historical schemas supported older ZIPs.
