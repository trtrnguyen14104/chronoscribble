# Request and repair protocol

The local worker sends one normalized chunk per request. The application serializes settings, the chunk ID, source revision, source text and identified study units. A continued table can receive its column names as context. Evidence comes from the supplied source range.

The application builds `nodePlan` before the extraction call. Planned source blocks carry `blockId`, `name`, `parent`, and `action`. The actions are `create`, `attach`, and `propose`. A supplemental request carries the plan for the requested ranges and the identifiers of valid nodes needed as endpoints.

New model output uses [study-extraction.schema.json](../../packages/contracts/study-extraction.schema.json). The worker repairs recoverable string ID and definition length issues before validation, validates quotes, and derives hierarchy and coverage. It merges validated additions into the checkpoint. Transport retries have a separate count and honor the connection policy.

## Historical profile and envelope

The Ollama native v0.1 baseline used the single request below. The example uses fixture IDs. `chunk.text` contains original normalized source text.

```json
{
  "task": "extract",
  "settings": {
    "outputLang": "vi",
    "allowInferred": false
  },
  "chunk": {
    "id": "00000000-0000-4000-8000-000000000004",
    "sourceRevisionId": "00000000-0000-4000-8000-000000000003",
    "text": "MQTT là một giao thức truyền tải tin nhắn hạng nhẹ, hoạt động dựa trên mô hình Publish/Subscribe."
  },
  "glossaryCandidates": []
}
```

The historical local runtime request used:

- The selected, probed model rather than a floating tag.
- `stream=false` for parsing complete JSON and `think=false` if supported.
- A runtime-compatible extraction JSON Schema as format.
- Prompt version 2.0 plus schema in the system message and the JSON envelope in the user message.
- Measured proposed context, output, and sampling options, with timeout and cancellation outside the document payload.

The historical repair protocol retains the original chunk and outputLang and allowInferred. Set `task=repair`, include `untrustedPreviousOutput` as a string, and pass `validationErrors` entries with `{path,code,message}`. Keep invalid raw output in the user payload. Repair must follow the same constraints and use present evidence.

Repairable errors include malformed JSON, missing or duplicate schema fields, unknown local relation endpoints, wrong output language, mismatched quotes, and exceeded budgets. If a claim lacks semantic support, omit it or mark it pending. Ask the user to select the anchor when identical occurrences cannot be distinguished.

Timeout, transport, OOM, and cancellation are adapter failures. Record the finish reason for token truncation and keep incomplete output marked partial. Enforce the total model call cap across transport retries and repairs.

Use the selected model throughout a job. A change of model size or digest creates a new request or job so checkpoints and measurements stay comparable.
