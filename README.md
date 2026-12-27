<div align="center">
  <img src="apps/web/src/assets/chronoscribble.svg" alt="Chronoscribble logo" width="120" height="120" />
  <h1>Chronoscribble</h1>
</div>

Chronoscribble is an open-source, local-first notebook for studying documents. Bring PDFs and text into one workspace, turn passages into concept notes, and follow citations back to the source.

> **Alpha** · Build from source on Windows. Open PDF pages in their original layout, browse extracted headings, and build a cited study graph with an authorized model.

![Chronoscribble showing a computer networks notebook with DNS, HTTP, MQTT and WebSocket branches](docs/images/chronoscribble-notebook.png)

## What you can do

- Read PDFs with selectable text, Markdown, plain text, or pasted notes.
- Organize sources into topics, look up terms in the knowledge graph, and return to the original passage.
- Explore one to three generations of a branch and choose topic symbols from Phosphor or Simple Icons.
- Export diagrams as SVG or PNG and move a workspace with a ZIP backup.

## Quick start

Install Python 3.11 with the Windows Python launcher and Node.js 24.11.1 or newer within the 24.x series. Clone this repository and run these commands in PowerShell from its root.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r apps/local/requirements.txt
npm ci
npm run build
.\.venv\Scripts\python.exe -m apps.local
```

Keep the terminal running and open the printed launcher file in your browser within two minutes. Its default location is `.chronoscribble-python/launch.html`. Choose **New notebook** in the library to create your first notebook. You can import and organize documents immediately. To analyze documents, save a compatible model connection and choose **Test and enable analysis**. [User guide](docs/user-guide.md#connect-a-model).

## Documentation

The [documentation index](docs/README.md) separates current guides, specifications, verification reports and architecture proposals.

- [User guide](docs/user-guide.md) covers importing documents, reading, workspace settings, and backups.
- [Development](docs/development.md) covers local changes, testing, and CI.
- [Architecture](docs/architecture.md) explains how the browser, service, and workspace fit together.
- [Implementation status](docs/IMPLEMENTATION.md) shows how to read the work-package coverage and evidence.
- [Runtime specification](docs/runtime-v0.2.md) describes the Windows alpha, API, and supported workspace formats.
- [Architecture decisions](docs/adr/) record accepted and superseded decisions. [Verification reports](docs/evidence/README.md) identify the builds and configurations tested.

## Product specification

The [v0.1 specification](docs/spec/) describes the provisional product target. P1 covers the local notebook and diagrams. Quiz is P2. Agents, MCP and Chronoscribble-operated paid services are P3. The [runtime specification](docs/runtime-v0.2.md) describes behavior in the Windows alpha. The [spec manifest](docs/spec/manifest.json) records the documentation version independently of API v1, data schema 2 and content revisions.

- [Confirmed decisions and baseline proposals](docs/spec/00-control-decisions-glossary.md)
- [Product requirements](docs/spec/01-product-requirements.md) and [requirement catalog](packages/contracts/requirements.json)
- [Canonical OpenAPI, schemas, SQL and prompts](packages/contracts/) and [shared verification fixtures](tests/fixtures/spec/)
- [Delivery plan](docs/spec/15-delivery-plan.md), [acceptance criteria](docs/spec/16-acceptance-testing.md), [traceability](docs/spec/17-traceability.md) and [release gates](docs/spec/18-risks-gates.md)

Read conflicting sources in this order. The latest explicit product decision takes priority, followed by confirmed requirements, machine-readable contracts and named invariants, behavior specifications, implementation proposals, and historical prototype code. Resolve a mismatch in the affected contract and specification before merging. **MUST** marks a baseline requirement, **SHOULD** marks a default that can change through an ADR, and **MAY** marks an option.

## Help and contributions

Report bugs or suggest features in [GitHub Issues](https://github.com/trtrnguyen14104/omniscribe/issues). See [Contributing](CONTRIBUTING.md) for the pull request workflow and the [security policy](SECURITY.md) for private vulnerability reporting.

## License

[MIT](LICENSE). See the [third-party notices](docs/THIRD-PARTY.md) for bundled dependencies and assets.
