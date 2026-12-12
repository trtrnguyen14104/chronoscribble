# Project documentation workflow

- Start with the [root README](README.md#product-specification) and read the original documents before making decisions.
- For a requirement change, inspect its owner document in `docs/spec/`, `packages/contracts/requirements.json`, the affected API/schema/SQL/prompt, fixtures in `tests/fixtures/spec/`, the work package and the acceptance test.
- Preserve the authority order in the root README. Confirmed decisions, proposed baselines and P1/P2/P3 are distinct. Record test results only for executions with evidence.
- Graphify is optional. When the user types `/graphify`, use the installed Graphify skill first. Before using the local graph, run `python tools/graphify_docs.py status`. Refresh changed semantic sources before citing graph results. The [development guide](docs/development.md#optional-local-documentation-graph) describes the rebuild.
