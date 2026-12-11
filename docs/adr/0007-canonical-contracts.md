# ADR-0007 — Store machine-readable contracts in one place

Status: Accepted

Use the JSON, SQL and prompt files in `packages/contracts/` as the source of truth. The product specification links to these files and retains target behavior and acceptance criteria. The runtime OpenAPI describes routes the Python service registers. Quiz and Study Map have their own OpenAPI documents in the same directory for their planned and draft scopes.

Python reads contracts directly from source. The frontend generates its shared Study Map types and model input constants from JSON. Builds produce the browser bundle and stage renderer fonts. The backup keeps its existing ZIP paths and references the canonical renderer template.

Update the contract, the associated requirement and acceptance documentation, and the relevant tests in the same change. Add routes to the current API when they reach implementation. Keep compatibility constraints for existing SQLite generations and portable archives.

This supersedes ADR-0002 and the prototype policy of maintaining baseline copies and routing around them with extensions.
