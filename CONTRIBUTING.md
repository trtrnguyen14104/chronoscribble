# Contributing to Chronoscribble

Use [GitHub Issues](https://github.com/trtrnguyen14104/omniscribe/issues) to report a bug or propose a feature. For a bug, include the version or commit, your environment, the steps to reproduce it, and the expected and actual behavior. Follow the [security policy](SECURITY.md) for vulnerability reports.

Write public documentation and ADRs in English. Keep requirement IDs stable and preserve the original wording of source excerpts, fixture text, and other evidence where the wording matters.

## Make a change

1. Fork and clone the repository, then create a branch from `main`.
2. Follow the [development guide](docs/development.md) to set up your workspace and run the relevant checks.
3. Update the affected guide if your change alters a user workflow, configuration, or command. For a change to the product specification, follow the [specification workflow](docs/development.md#change-the-specification).

## What belongs in Git

From PR02 onward, commit documentation that helps others use, maintain, verify or distribute the project. Keep user and development guides, architecture and technical decisions, specifications, API and database contracts, reproducible benchmarks, durable acceptance evidence, licenses and third-party notices.

For benchmarks, include the inputs or their source, configuration and steps to reproduce the run. For acceptance evidence, identify the build, checks, results and limitations. Link to one canonical copy of each document.

Keep AI conversations, agent task prompts, personal checklists, temporary plans and unverified AI reviews out of Git. Omit raw logs, provider payloads, personal test data, machine-specific paths, credentials and sensitive environment details. Avoid duplicate copies under different names or formats.

## Open a pull request

Describe the change and how you verified it. Note any effects on local data or the API and link the related issue. For a visible UI change, include a screenshot with sample data. Keep API keys, workspaces, and real backups out of commits.

Contributions are licensed under the project's [MIT License](LICENSE). Submit only material you have the right to contribute.
