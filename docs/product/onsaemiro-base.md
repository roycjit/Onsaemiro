# Onsaemiro as the open-source base of the full product

Status: product/architecture note, 2026-12-24. See
[ADR 0006](../adr/0006-onsaemiro-as-base-and-commercial-layer.md).

## Role

Onsaemiro is the **personal, local-first open-source edition and reference
implementation** of the owned-intelligence idea. It is the base on top of
which a separate commercial product — working title **Owned Intelligence
Layer** — can be built for teams and regulated organizations.

```
Onsaemiro (open source, Apache-2.0, personal/local)
  Capture -> Memory/Space -> Review -> Ask -> Library
  local adapters (LLM/STT/TTS), evals, CLI/MCP (planned)
        │  shared open contracts:
        │  Library format · Intelligence Pack/eval format
        │  adapter interfaces · API/audit/egress contracts
        ▼
Owned Intelligence Layer (separate repo/license, teams/enterprise)
  permission-aware graph & entitlements · RBAC/SSO/tenancy
  connectors (CRM/CLM/M365/ERP/WMS/TMS) · team workflows
  curation/eval studio · model registry & certification
  private/air-gapped deployment · vertical/customer packs
  marketplace/royalties · support/SLA
```

## Open vs commercial

| Area | Onsaemiro open source (base) | Commercial layer on top (separate) |
| --- | --- | --- |
| Audience | Privacy-conscious individuals, developers, self-hosters, community | Teams, firms, regulated/air-gapped organizations, vertical partners |
| Capture & Library | Voice/photo/text, local processing, Review, Ask, To-dos, Spaces, plain Markdown/JSON Library | Team capture, shared Spaces, connectors, document/meeting pipelines |
| Memory | Personal Library, Sources, Briefs, Consolidation, Assistants | Permission-aware knowledge graph, golden IDs, entitlements, tenancy, version lineage |
| Models | Local adapters (Ollama, oMLX, OpenAI-compatible, Whisper, Kokoro/Piper), eval CLI | Model registry, benchmarking/certification, adaptation, routing, private/air-gapped deployment |
| Evals/packs | Open eval harness + synthetic datasets; run/author Intelligence Packs | Curated vertical/customer packs, curation studio UI, expert marketplace, royalties |
| Security | Local token/device pairing, local-only, egress log, export/delete | RBAC/SSO, audit/compliance, org policies, air-gap packaging, support/SLA |
| Business | Free, Apache-2.0, no telemetry/account/data resale | Paid pilot, private license, pack licensing, curation marketplace, certification |

## What is never gated

- Local capture/processing/Ask/Review features in Onsaemiro.
- Export, backup, and the plain-Markdown Library.
- The Library format and open Intelligence Pack/eval format.
- Cloud opt-in choice and the egress log.

Commercial features are additive (team/scale/compliance/curation/packs/support),
not delayed or locked Onsaemiro core features.

## Shared open contracts

These are the bridge between Onsaemiro and the commercial layer, and should be
treated as public contracts (specs + tests):

1. **Library format** — the folder/file layout, front matter, events.jsonl,
   Spaces, To-dos, Sources, Briefs, captures, review, devices. Already a
   contract for Obsidian compatibility; needs a versioned public spec and
   migration policy (see `oss-readiness.md`).
2. **Intelligence Pack / eval format** — manifest, cases, gold outputs,
   rubrics, golden/dev split, grader records, run metadata, scorecard. Reuses
   the existing `prototype/evals/schema.py`; draft in
   `intelligence-pack-format.md`.
3. **Adapter interfaces** — language model, STT, TTS, vision/OCR, storage.
4. **API/security/audit contracts** — token/device pairing, local-only/cloud
   policy, egress log format, event names, offline Hand-off/outbox protocol.

## How Onsaemiro is part of the pitch

- **Personal edition:** filtered-down local-first version of the same idea.
- **Distribution and trust:** auditable code, community, adapters, curation
  candidates, alpha testers.
- **Standards:** open Library and Intelligence Pack formats make Onsaemiro the
  reference for owned intelligence rather than a black box.
- **Evidence:** synthetic golden suite + eval CLI demonstrate the measurement
  loop; Track A/B packs can use the same format (synthetic example packs may be
  open; customer/vertical curated packs stay commercial).

## Non-goals for Onsaemiro open source

- Multi-user/team auth, RBAC/SSO/tenancy, enterprise connectors, compliance/audit
  certification, SLA/support, curation marketplace, commercial vertical packs.
- A cloud workspace or general agent marketplace.
- Shipping personal/employer/confidential data or weights whose licenses do not
  allow redistribution.

## Related docs

- [ADR 0005: open source under Apache-2.0](../adr/0005-open-source.md)
- [ADR 0006: base and commercial layer](../adr/0006-onsaemiro-as-base-and-commercial-layer.md)
- [OSS readiness checklist](oss-readiness.md)
- [Intelligence Pack format (draft)](intelligence-pack-format.md)
