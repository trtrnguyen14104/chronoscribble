# 14 — Open source and commercial services

The product direction calls for open source and an optional study diagram service with limits or charges. Quizzes are outside the MVP. Users may connect AI through their own API accounts under ADR-0006. An Chronoscribble-operated quota and billing service is P3. [Provider decision](../adr/0006-model-providers.md).

## Baseline boundaries

| Area | Local core | Future managed service |
|---|---|---|
| Notebooks, topics, reader, concepts, and evidence | Included | May be hosted by user choice |
| Document analysis | User-configured loopback or remote API model | Service-operated inference if implemented |
| Create, edit, and view code-rendered diagrams | Included when self-hosting | Premium templates, rendering, and managed convenience are possible |
| SVG, PNG, and JSON of existing data | Local with data portability | Keep existing data readable after subscription expiry |
| Quota and billing | Local resource limits. Remote APIs may charge the user's account | Check account and plan on the server |
| Remote connection | Analysis permission defaults off and applies to the saved connection | Scoped consent, quote, and retention policy |

The baseline proposal is an **open-source core with optional paid services**. Self-hosted learning works without a license check. A proprietary module would require a defined boundary, packaging review, and licensing approval before release. A hard limit in open-source JavaScript cannot enforce billing.

## Licensing and contributions

The project uses the MIT License. G-06 tracks distribution scope and notices for fonts, icons, parsers, and model licenses. Local model cards document their own licenses. [License](../../LICENSE) · [Source and model references](00-control-decisions-glossary.md).

Contribution policy covers issue templates, style, contract and version changes, test evidence, security reporting, and permission to use assets. DCO and CLA remain open governance decisions. Issues should use synthetic examples instead of private documents.

## P3 paid connector

A paid request includes selected scope, snapshot hash, cost estimate, consent to share data, and user confirmation. The service checks quota before enqueue. Reserve credits, execute, and settle or release them according to result policy. Client retries with the same idempotency key charge at most once. Reject changes under the same key.

Publish refund, release, and retry behavior before charging. An extraction failure, provider timeout, or export failure needs its own result policy. Local editing and exporting an existing scene leave paid inference untouched.

Entitlement responses include capability, remaining amount and limit when known, resetAt when relevant, cost unit, and denial reason. Pricing and quotas remain open pending measurements and a business decision. G-06 decides pricing metric, payment processor, region, retention, and support before billing starts. The local core can ship independently.

## External dependencies and consent

Scope transfers to the selected sources. Show which text and chunks will be sent, to whom, and the service's retention terms. Region and residency promises require official configuration. Windows DPAPI CurrentUser protects P1 model and Jev keys, and ZIPs omit credentials and grants. Any P3 credentials need a separate backend design.

## P3 acceptance

T-24 and T-26 cover effective revocation, notebook scopes, explicit cloud opt-in, atomic quota reservation, retry without duplicate charges, settlement on cancellation, continued reading of existing scenes after expiry, and offline local operation. Revenue, pricing, and service scale remain undecided.
