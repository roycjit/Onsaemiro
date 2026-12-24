---
status: accepted
date: 2026-12-24
---

# Companion is the open-source base; a separate commercial layer may sit on top

Amends [ADR 0005](0005-open-source.md). ADR 0005 chose Apache-2.0 for the whole
project and said there was no paid tier. Companion remains fully open source,
but we now need a boundary that lets Companion be the base of a larger product
without breaking its trust promises.

## Context

Companion is the personal, local-first edition and reference implementation of
the owned-intelligence idea: Capture → Memory/Space → Review → grounded Ask →
plain-Markdown Library, local model adapters, and a deterministic synthetic eval
harness.

A larger product direction exists on top: a private, permission-aware
intelligence layer for teams and regulated organizations, with vertical
Intelligence Packs, expert curation/evals, model benchmarking, and private or
air-gapped deployment. That product needs a business model and features that do
not belong in a single-user local app.

## Decision

1. **Companion stays open source under Apache-2.0.** The core engine, prompts,
   deterministic evals and synthetic datasets, the Markdown Library format,
   adapters, CLI/MCP interfaces (when built), specs, and documentation stay
   open in the public repository. DCO sign-off, no CLA.
2. **Companion itself has no paid tier.** No paid edition inside Companion, no
   telemetry, no account requirement, no data resale. Local features, cloud
   opt-in, export, and the Library format are never gated.
3. **A separate commercial product may be built on top** under its own
   repository and license (working title: **Owned Intelligence Layer**). It
   reuses Companion's open contracts (Library format, Intelligence Pack/eval
   format, adapter and API/audit contracts) and adds team/enterprise capability:
   - multi-user identity, RBAC/SSO, entitlements, tenancy, org admin;
   - permission-aware knowledge graph at organization scale, golden IDs,
     connectors to CRM/CLM/SharePoint/M365/ERP/WMS/TMS;
   - private/on-prem/air-gapped deployment tooling, audit/compliance exports,
     support/SLA;
   - curation/eval studio UI, expert grading, model registry/benchmarking/
     certification;
   - curated vertical/customer Intelligence Packs, marketplace, royalty/take
     rate;
   - commercial connectors and vertical packs.
4. **Shared open contracts, not lock-in.** Commercial features must be additive.
   The Library format, Intelligence Pack format, adapter interfaces, and
   import/export paths remain documented and open so a user can move between
   Companion and any commercial edition.
5. **No employer IP or confidential data** enters this repository or any
   commercial product built from it.
6. **Brand.** Apache-2.0 grants copyright/patent rights, not the Companion name
   or logo. Official builds are signed by the maintainer; forks use a different
   name/icon if they could be confused with official builds.
7. **Launch messaging** must describe what Companion is honestly: a free,
   open-source personal/local-first base; the commercial team/enterprise layer
   is separate and does not gate Companion's local features, export, or Library
   format.

## Considered options

- **Keep ADR 0005 unchanged: no paid product at all.** Cleaner, but blocks the
  company/team/enterprise direction and the owned-intelligence platform.
- **Open-core inside the Companion repository with paid features gated behind a
  license.** Rejected: it would contradict the auditability/trust promise and
  create a crippleware boundary in the local app.
- **Separate commercial layer on top of open shared contracts (chosen).** Keeps
  Companion fully open and useful alone, while allowing a business to serve
  teams/enterprises and vertical packs without gating the local core.

## Consequences

- Public docs must distinguish Companion (open personal/local base) from the
  commercial layer where relevant; see `docs/product/companion-base.md`,
  `docs/product/oss-readiness.md`, and
  `docs/product/intelligence-pack-format.md`.
- Any future paid feature is built in the commercial product or as an additive
  service/pack, not by closing Companion core features. If an optional
  hosting/support service is offered for Companion users, record it in a new
  ADR and keep local use, export, and Library format ungated.
- README and public launch copy describe Companion as free/open-source and a
  separate commercial layer as optional; "no paid tier" applies to Companion
  itself, not to a separate product.
- The Intelligence Pack/eval format is an open contract; curated packs and a
  marketplace can be commercial, while the format and runner stay open.
