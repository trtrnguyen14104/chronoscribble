# Chronoscribble documentation

Start with the [Windows quick start](../README.md#quick-start) to run the alpha.

## Current guides and decisions

- [User guide](user-guide.md) covers notebooks, imports, model setup and backups.
- [Development guide](development.md) covers setup, tests and CI. See [Contributing](../CONTRIBUTING.md#what-belongs-in-git) before adding documentation or evidence.
- [Architecture](architecture.md) describes the running system. The [decision records](adr/README.md) identify accepted and superseded decisions.
- [License](../LICENSE) and [third-party notices](THIRD-PARTY.md) cover distribution.

## Specifications and contracts

- [Runtime v0.2](runtime-v0.2.md) describes the Windows alpha. The [v0.1 product specification](spec/00-control-decisions-glossary.md) distinguishes confirmed decisions from proposed baselines. Follow the [source priorities](../README.md#product-specification) when documents disagree.
- [Product requirements](spec/01-product-requirements.md), [requirement catalog](../packages/contracts/requirements.json) and [implementation status](IMPLEMENTATION.md) connect planned work to coverage.
- [OpenAPI](../packages/contracts/openapi.json), [database schema](../packages/contracts/storage-v2.sql), [other contracts](../packages/contracts/) and [shared fixtures](../tests/fixtures/spec/) define and illustrate interfaces.

## Verification reports

- [Acceptance criteria](spec/16-acceptance-testing.md) define what to check. [Verification reports](evidence/README.md) record results for specific builds and inputs.
- [Semantic analysis measurements](semantic-performance.md#17-december-2026-verification) compare writer configurations on one Markdown input.
- [Node prototype archive](evidence/node-prototype/README.md) preserves historical regression evidence.

## Architecture proposals

The [backend recovery plan](architecture-recovery-plan.md) and [architecture assessment](architecture-assessment.md) describe the November 2026 reviews. Check the decision records and runtime specification before treating a recommendation as implemented.
