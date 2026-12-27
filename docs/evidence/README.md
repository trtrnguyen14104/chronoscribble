# Verification reports

Each report describes a specific run. Check its date, inputs and environment before comparing results. For current behavior, see the [runtime specification](../runtime-v0.2.md).

| Question | Report |
| --- | --- |
| Can users import without a model, review drafts and restore a workspace? | [Local runtime verification](python-recovery.md) covers API and browser checks, backup compatibility and failures observed with a local model. |
| Did the parser recover headings, parent relationships and citations? | [Outline recovery](structure-recovery.md) compares inferred outlines with labeled examples and checks how table entries appear in the graph. |
| Which parsing and extraction choices worked on the sample documents? | [Document quality](document-quality.md) compares Markdown table handling, PDF reading order, chunk sizes and model output with and without a source plan. |

## Archived experiments

The [prototype archive](node-prototype/README.md) preserves earlier runs for regression testing. The milestone reports cover [reading](node-prototype/milestone-01.md), [extraction and review](node-prototype/milestone-02.md), [undo](node-prototype/milestone-03.md), [overlapping chunks](node-prototype/milestone-04.md), [history and splitting](node-prototype/milestone-05.md), [source links](node-prototype/milestone-06.md), [grouping](node-prototype/milestone-07.md), [permissions](node-prototype/milestone-08.md) and [export, restore and model tests](node-prototype/milestone-09.md).

The Qwen files record the [hardware](node-prototype/qwen-local-hardware.json), [interrupted run](node-prototype/qwen-before-repair.json), [six-case preflight](node-prototype/qwen-six-case-preflight.json), [Vietnamese label repair](node-prototype/qwen-vi-label-repair.json), [follow-up](node-prototype/qwen-vi-followup.json), [automated source review pending human verification](node-prototype/qwen-source-review.json) and [replay of saved output](node-prototype/qwen-pipeline.json). The replay tested downstream processing without calling the model again.
